"""Build daily statistics from a local checkout of financial_data."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import math
import os
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .metrics import asset_statistics, pairwise_correlations
from .charts import chart_series
from .macro import build_macro
from .history import export_history
from .evidence import export_source_evidence
from .health import health
from .comparison import load_comparison
from .quality import enrich_macro, enrich_price, failed_price_quality, apply_price_readiness, row_usability
from .publication import new_build, publish
from .sources import Reader, build_specs, derive_series, git_metadata, load_config, read_series, require

ROOT = Path(__file__).resolve().parents[1]
VN_TZ = timezone(timedelta(hours=7))
LOG = logging.getLogger("asset_stats")


def atomic_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    descriptor, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        for attempt in range(10):
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(.2 * (attempt + 1))
    finally:
        temp.unlink(missing_ok=True)


def clean(value):
    if isinstance(value, float):
        require(math.isfinite(value), "Nonfinite computed output")
        return float(format(value, ".12g"))
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean(item) for item in value]
    return value


def json_text(value):
    return json.dumps(clean(value), ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def expected_preliminary_index(item, as_of, max_age_days, generated_at):
    latest = item.get("latest_source_observation", {})
    verified = item.get("latest_usable")
    fetch = item.get("quality", {}).get("source_fetch", {})
    if (item["status"] != "latest_excluded"
            or latest.get("exclusion_reasons") != ["preliminary_source_bar"]
            or fetch.get("last_attempt_status") != "success"
            or not verified or not verified.get("eligible_for_statistics")):
        return False
    if not 0 < (as_of - date.fromisoformat(verified["date"])).days <= max_age_days:
        return False
    if latest.get("date") == as_of.isoformat():
        return True
    # A fresh evening collection may still be building after midnight. Keep
    # yesterday's provisional bar excluded while waiting for the next fetch.
    local_build = generated_at.astimezone(VN_TZ)
    previous_day = as_of - timedelta(days=1)
    if (local_build.date() != as_of or local_build.hour >= 9
            or latest.get("date") != previous_day.isoformat()):
        return False
    try:
        fetched = datetime.fromisoformat((fetch.get("last_successful_fetch_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    return fetched.tzinfo is not None and fetched.astimezone(VN_TZ).date() == previous_day


def csv_text(rows, fields):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(clean(row) for row in rows)
    return output.getvalue()


def skill_inputs(snapshot):
    if "latest" not in snapshot:
        return dict(status=snapshot["status"], error=snapshot.get("error"))
    meta, latest, technical = snapshot["asset"], snapshot.get("latest_source_observation", snapshot["latest"]), snapshot["technical"]
    calendar = snapshot["calendar_windows"]
    return dict(status=snapshot["status"], symbol=meta["symbol"], instrument_type=meta["instrument_type"],
                benchmark=meta.get("benchmark"), quality=snapshot.get("quality"), time={key: latest.get(key) for key in (
                    "session_date", "bar_start_utc", "bar_end_utc", "quote_at", "is_closed", "closure_basis", "observation_period", "released_at", "first_seen_at", "vintage_at", "revision_status", "last_successful_fetch_at")},
                currency=meta["currency"], unit=meta["unit"], price_basis=meta["price_basis"], kind=meta["kind"],
                price=latest["value"] if snapshot.get('quality',{}).get('usability',{}).get('daily_price',latest['eligible_for_statistics']) else None, raw_latest_value=latest["value"],
                latest_source_observation=latest, latest_quoted_observation=snapshot.get("latest_quoted_observation"),
                latest_usable=snapshot.get("latest_usable"), retained_previous_observation=snapshot.get("retained_previous_observation"),
                observation_date=latest["date"], as_of_date=snapshot["as_of_date"],
                source_timezone=latest["source_timezone"], eligible_for_statistics=latest["eligible_for_statistics"],
                quality_flags=latest["quality_flags"], latest_age_calendar_days=(date.fromisoformat(snapshot['as_of_date'])-date.fromisoformat(latest['date'])).days,
                latest_quoted_age_calendar_days=snapshot['latest_age_calendar_days'],
                component_values=latest.get("component_values"),
                return_from_previous_observation_pct=latest["return_from_previous_observation_pct"],
                return_gap_calendar_days=latest["return_gap_calendar_days"],
                normalized_latest=snapshot["normalized_latest"],
                ema20=technical["ema"].get("20"), ema50=technical["ema"].get("50"), ema200=technical["ema"].get("200"),
                sma200=technical["sma"].get("200"), rsi14_wilder=technical["rsi14_wilder"], atr14_wilder=technical["atr14_wilder"],
                close_52_week_low=technical["close_52_week_low"], close_52_week_high=technical["close_52_week_high"],
                momentum_3_calendar_months=snapshot["momentum"]["3_months"],
                momentum_6_calendar_months=snapshot["momentum"]["6_months"],
                momentum_12_calendar_months=snapshot["momentum"]["1_year"],
                rolling_statistics={key: calendar.get(key) for key in ("30", "60", "365")},
                historical_holding_periods=snapshot["historical_holding_periods"],
                benchmark_note="Daily source benchmark; match product, currency, unit and date before using in a valuation skill",
                valuation_status="PRICE_HISTORY_INPUTS_ONLY")


def table_rows(assets):
    latest_rows, windows = [], []
    for pid, snapshot in sorted(assets.items()):
        if "latest" not in snapshot:
            latest_rows.append(dict(asset_id=pid, status=snapshot["status"], error=snapshot.get("error")))
            continue
        meta, last, overall, tech = snapshot["asset"], snapshot.get('latest_source_observation',snapshot['latest']), snapshot["all_history"], snapshot["technical"]
        row = dict(asset_id=pid, name=meta["name"], symbol=meta["symbol"], kind=meta["kind"], currency=meta["currency"], unit=meta["unit"],
                   date=last["date"], latest_value=last["value"], latest_usable_date=snapshot["latest_usable"]["date"] if snapshot["latest_usable"] else None,
                   status=snapshot["status"], age_calendar_days=(date.fromisoformat(snapshot['as_of_date'])-date.fromisoformat(last['date'])).days,
                   latest_eligible=last["eligible_for_statistics"], latest_flags=";".join(last["quality_flags"]),
                   return_from_previous_observation_pct=last["return_from_previous_observation_pct"],
                   return_gap_calendar_days=last["return_gap_calendar_days"],
                   observations=snapshot["coverage"]["source_rows"], excluded_rows=snapshot["coverage"]["excluded_rows"],
                   all_history_mean=overall["price"]["mean"], all_history_min=overall["price"]["min"], all_history_max=overall["price"]["max"],
                   all_history_sample_std=overall["price"]["sample_std"], all_history_max_drawdown_pct=overall["drawdown"]["max_drawdown_pct"],
                   ema20=tech["ema"].get("20"), ema50=tech["ema"].get("50"), sma200=tech["sma"].get("200"),
                   rsi14_wilder=tech["rsi14_wilder"], atr14_wilder=tech["atr14_wilder"],
                   return_3_months_pct=snapshot["momentum"]["3_months"]["return_pct"],
                   return_6_months_pct=snapshot["momentum"]["6_months"]["return_pct"],
                   return_1_year_pct=snapshot["momentum"]["1_year"]["return_pct"], error=None)
        for days in (30, 60, 365):
            window = snapshot["calendar_windows"].get(str(days))
            for key in ("mean", "min", "max", "sample_std"):
                row[f"calendar_{days}_{key}"] = window["price"][key] if window else None
            row[f"calendar_{days}_annualized_log_volatility_pct"] = window["returns"]["annualized_log_volatility_pct"] if window else None
        latest_rows.append(row)
        for basis, entries in (("all_history", {"all": overall}), ("calendar_days", snapshot["calendar_windows"]),
                               ("source_observations", snapshot["observation_windows"])):
            for size, window in entries.items():
                pstats, returns, dd = window["price"], window["returns"], window["drawdown"]
                windows.append(dict(asset_id=pid, currency=meta["currency"], unit=meta["unit"], window_basis=basis,
                                    window_size=size, status=window["status"], requested_start=window["requested_start"],
                                    end_date=window["end_date"], observations=window["source_observations"],
                                    usable_observations=pstats["count"], full_history_available=window["full_history_available"],
                                    mean=pstats["mean"], median=pstats["median"], min=pstats["min"], max=pstats["max"],
                                    sample_std=pstats["sample_std"], sample_variance=pstats["sample_variance"],
                                    p05=pstats["p05"], p25=pstats["p25"], p75=pstats["p75"], p95=pstats["p95"],
                                    zscore=pstats["current_zscore"], percentile_le=pstats["current_percentile_le"],
                                    valid_return_pairs=returns["valid_pairs"], mean_return_pct=returns["simple_return_pct"]["mean"],
                                    sample_std_return_pct=returns["simple_return_pct"]["sample_std"],
                                    annualized_log_volatility_pct=returns["annualized_log_volatility_pct"],
                                    historical_var95_loss_pct=returns["historical_var95_loss_pct"],
                                    historical_es95_loss_pct=returns["historical_es95_loss_pct"],
                                    max_drawdown_pct=dd["max_drawdown_pct"], max_drawdown_absolute=dd["max_drawdown_absolute"]))
    return latest_rows, windows


def write_outputs(output, assets, correlations, metadata):
    output.mkdir(parents=True, exist_ok=True)
    for pid, snapshot in sorted(assets.items()):
        atomic_text(output / "assets" / f"{pid}.json", json_text(snapshot))
    atomic_text(output / "statistics.json", json_text(dict(**metadata, assets=assets)))
    atomic_text(output / "index.json", json_text(dict(**metadata, assets=[
        dict(id=pid, name=item.get("asset", {}).get("name", pid), status=item["status"], path=f"assets/{pid}.json",
             latest_date=item.get('latest_source_observation',item.get("latest", {})).get("date"), latest_value=item.get('latest_source_observation',item.get("latest", {})).get("value"))
        for pid, item in sorted(assets.items())])))
    atomic_text(output / "skill_inputs.json", json_text(dict(schema_version=1, as_of_date=metadata["as_of_date"],
                                                              source=metadata["upstream"], assets={pid: skill_inputs(item) for pid, item in sorted(assets.items())})))
    latest_rows, windows = table_rows(assets)
    latest_fields = ["asset_id", "name", "symbol", "kind", "currency", "unit", "date", "latest_value", "latest_usable_date", "status",
                     "age_calendar_days", "latest_eligible", "latest_flags", "return_from_previous_observation_pct", "return_gap_calendar_days",
                     "observations", "excluded_rows", "all_history_mean", "all_history_min",
                     "all_history_max", "all_history_sample_std", "all_history_max_drawdown_pct", "ema20", "ema50", "sma200", "rsi14_wilder",
                     "atr14_wilder", "return_3_months_pct", "return_6_months_pct", "return_1_year_pct"]
    for days in (30, 60, 365):
        latest_fields += [f"calendar_{days}_{key}" for key in ("mean", "min", "max", "sample_std", "annualized_log_volatility_pct")]
    latest_fields.append("error")
    atomic_text(output / "latest.csv", csv_text(latest_rows, latest_fields))
    window_fields = ["asset_id", "currency", "unit", "window_basis", "window_size", "status", "requested_start", "end_date", "observations",
                     "usable_observations", "full_history_available", "mean", "median", "min", "max", "sample_std", "sample_variance", "p05", "p25",
                     "p75", "p95", "zscore", "percentile_le", "valid_return_pairs", "mean_return_pct", "sample_std_return_pct", "annualized_log_volatility_pct",
                     "historical_var95_loss_pct", "historical_es95_loss_pct", "max_drawdown_pct", "max_drawdown_absolute"]
    atomic_text(output / "rolling.csv", csv_text(windows, window_fields))
    correlation_fields = ["left", "right", "calendar_days", "as_of_date", "pairs", "first_return_end", "last_return_end",
                          "pearson_correlation", "beta_left_on_right", "status", "alignment"]
    atomic_text(output / "correlations.csv", csv_text(correlations, correlation_fields))
    atomic_text(output / "source_manifest.json", json_text(dict(**metadata, manifest_kind="input_sources")))


def build(cfg, config_path, source_dir, output_dir, as_of):
    context = new_build(ROOT, config_path, as_of)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".statistics-build-", dir=output_dir.parent) as temp:
        stage = Path(temp)
        report = _build(cfg, config_path, source_dir, stage, as_of, context)
        context["upstream"] = report["upstream"]
        publish(stage, output_dir, context)
    return report


def _build(cfg, config_path, source_dir, output_dir, as_of, context):
    reader = Reader(source_dir)
    research=None;research_error=None
    if reader.path('research_data/catalog.json').exists():
        from .research import load_research,unavailable_research
        try:research=load_research(reader)
        except Exception as exc:
            research_error=str(exc);research=unavailable_research(reader,research_error)
    try:
        comparison=load_comparison(reader)
    except Exception as exc:
        comparison=dict(status='evidence_error',error=str(exc),checks=[])
    series, assets, errors = {}, {}, []
    if research_error:errors.append('research: '+research_error)
    specs = build_specs(cfg, reader)
    for spec in specs:
        pid = spec["id"]
        try:
            item = read_series(spec, reader, cfg["defaults"], as_of)
            snapshot = asset_statistics(item, cfg["defaults"], as_of)
            enrich_price(item, snapshot, spec, reader, as_of, cfg["defaults"]["max_age_days"])
            snapshot.update(context)
            clean(snapshot)
            series[pid], assets[pid] = item, snapshot
            LOG.info("%s: %s; latest %s = %s", pid, snapshot["status"], snapshot["latest"]["date"], snapshot["latest"]["value"])
        except Exception as exc:
            LOG.error("%s: %s", pid, exc)
            assets[pid] = dict(schema_version=1, asset=dict(id=pid, name=spec["name"]), as_of_date=as_of.isoformat(), status="error", error=str(exc))
            errors.append(f"{pid}: {exc}")
    for spec in cfg["derived_series"]:
        pid = spec["id"]
        try:
            require(spec["left"] in series and spec["right"] in series, "Missing or failed derived input")
            item = derive_series(spec, series)
            snapshot = asset_statistics(item, cfg["defaults"], as_of)
            enrich_price(item, snapshot, spec, reader, as_of, cfg["defaults"]["max_age_days"])
            snapshot.update(context)
            clean(snapshot)
            series[pid], assets[pid] = item, snapshot
            LOG.info("%s: %s; latest %s = %s", pid, snapshot["status"], snapshot["latest"]["date"], snapshot["latest"]["value"])
        except Exception as exc:
            LOG.error("%s: %s", pid, exc)
            assets[pid] = dict(schema_version=1, asset=dict(id=pid, name=spec["name"]), as_of_date=as_of.isoformat(), status="error", error=str(exc))
            errors.append(f"{pid}: {exc}")
    generated_at = datetime.fromisoformat(context["generated_at_utc"])
    for pid, item in assets.items():
        item.update(context)
        if item["status"] == "error":
            item["quality"] = failed_price_quality(item.get("error", "Asset unavailable"))
        components = item.get("asset", {}).get("components", [])
        if components and "quality" in item:
            from .readiness import normalize_fetch
            item["quality"]["source_fetch"] = normalize_fetch(dict(components={
                key: assets[key].get("quality", {}).get("source_fetch", {"status":"unknown"}) for key in components if key in assets}),as_of)
            contexts={}
            current=item['latest_source_observation']
            for key in components:
                component_day=current.get('component_observations',{}).get(key,{}).get('date') or current['date']
                record=next((row for row in reversed(series[key].rows) if row['date'].isoformat()==component_day),None) if key in series else None
                contexts[key]=dict(observation_date=component_day,eligible=bool(record and row_usability(record)['daily_price']),
                    quality_flags=record['flags'] if record else [],max_age_days=cfg['defaults']['max_age_days'])
            item['quality']['component_input_context']=contexts
            apply_price_readiness(item,as_of)
        if item["status"] not in ("ok", "error"):
            if pid == "vnindex" and expected_preliminary_index(item, as_of, cfg["defaults"]["max_age_days"], generated_at):
                LOG.info("VNINDEX %s is preliminary; using only verified observations for statistics", item["latest_source_observation"]["date"])
            else:
                errors.append(f"{pid}: {item['status']}")
    macro = None
    if cfg.get("macro_data", {}).get("enabled"):
        try:
            macro = build_macro(reader, cfg["macro_data"], as_of, research=research)
            for indicator in macro['indicators'].values():
                release=comparison.get('release_metadata',{}).get(indicator['indicator'].get('code'))
                if release:indicator['release_evidence']=release
            enrich_macro(macro)
            for indicator in macro["indicators"].values():
                indicator.update(context)
            errors.extend(macro["errors"])
        except Exception as exc:
            macro = dict(schema_version=1, as_of_date=as_of.isoformat(), status="error", indicators={},
                         errors=[str(exc)], indicator_count=0, published_count=0, computed_count=0)
            errors.append(f"macro: {exc}")
    vietnam=None
    vn_config=cfg.get('vietnam_data',{})
    if vn_config.get('enabled') and reader.path(vn_config['directory']+'/manifest.json').exists():
        from .vietnam import export_vietnam
        vietnam=export_vietnam(reader,output_dir,context,as_of,cfg['defaults'],vn_config)
    status = "incomplete" if errors else "ok"
    metadata = dict(**context, status=status, asset_count=len(assets),
                    upstream=dict(**cfg["upstream"], **git_metadata(source_dir)),
                    statistics_config_sha256=hashlib.sha256(config_path.read_bytes()).hexdigest(),
                    inputs=[reader.manifest[key] for key in sorted(reader.manifest)],
                    conventions=dict(price_std="sample standard deviation, ddof=1; native price unit",
                                     calendar_window="[last_source_date - (N-1) days, last_source_date], inclusive",
                                     observation_window="Last N source rows, with exclusion counts and no fill",
                                     returns="Adjacent original source rows only; exclude either invalid or nonpositive endpoint; never bridge exclusions",
                                     annualization="Declared 365 for crypto/SJC snapshots and 252 for market/FX; daily annualized risk requires verified eligible sampling in the selected window, otherwise null",
                                     risk="Historical price changes; Sharpe explicitly assumes zero risk-free rate; Sortino target=0",
                                     generated_precision="12 significant decimal digits; null means unavailable, never NaN"))
    correlations = pairwise_correlations(series, cfg["defaults"], as_of)
    write_outputs(output_dir, assets, correlations, metadata)
    if macro is not None:
        write_macro_outputs(output_dir, macro, metadata)
    atomic_text(output_dir / "chart_series.json", json.dumps(clean(chart_series(series, reader, specs, as_of)),
                                                            ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    export_history(series, assets, output_dir, context)
    export_source_evidence(series, output_dir, context)
    operational=health(assets,macro,context)
    if vietnam:operational['vietnam']=vietnam
    if research is not None:
        from .research import export_research
        operational['research']=export_research(research,assets,macro,output_dir,context)
    from .binance_beta import load as load_binance_beta, load_history as load_binance_beta_history
    try:
        beta, beta_csv = load_binance_beta(reader, as_of)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        beta, beta_csv = dict(schema_version=1, status="invalid_source", assets=[], error=str(exc)), None
    if beta is not None:
        if beta_csv is not None:
            try:
                beta_history = load_binance_beta_history(reader, beta)
                if beta_history is not None:
                    atomic_text(output_dir / "binance_beta/beta_history.json", json_text(beta_history))
                    beta["history_days"] = len(beta_history["cutoffs"])
            except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
                beta["history_error"] = str(exc)
        atomic_text(output_dir / "binance_beta/beta_latest.json", json_text(beta))
        operational["binance_beta"] = {key: beta.get(key) for key in ("status", "as_of_utc", "active_assets", "stale")}
    if beta_csv is not None:
        atomic_text(output_dir / "binance_beta/beta_latest.csv", beta_csv)
    if vietnam:
        from .vietnam import register_catalog
        register_catalog(output_dir,context)
    operational['independent_comparison']=dict(status=comparison['status'],checked_at=comparison.get('checked_at'),path='source_comparison.json')
    atomic_text(output_dir/'health.json',json_text(operational))
    atomic_text(output_dir/'source_comparison.json',json_text(comparison))
    return dict(generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), **metadata,
                vietnam=vietnam,
                macro_status=macro["status"] if macro is not None else "disabled",
                macro_indicator_count=macro["indicator_count"] if macro is not None else 0,
                macro_warnings=macro.get("warnings", []) if macro is not None else [],
                errors=errors, assets={pid: dict(status=item["status"], latest_date=item.get("latest_source_observation", {}).get("date"),
                                               latest_value=item.get("latest_source_observation", {}).get("value"),
                                               latest_quoted_date=(item.get('latest_quoted_observation') or {}).get('date')) for pid, item in sorted(assets.items())})


def write_macro_outputs(output, macro, metadata):
    observation_log=macro.get('_observation_log',{})
    macro = dict({key:value for key,value in macro.items() if not key.startswith('_')}, upstream=metadata["upstream"])
    atomic_text(output/'macro_observation_log.json',json_text(dict(schema_version=1,as_of_date=macro['as_of_date'],indicators=observation_log)))
    atomic_text(output / "macro.json", json.dumps(clean(macro), ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    inputs, latest_rows, rolling_rows = {}, [], []
    for pid, item in macro["indicators"].items():
        meta = item["indicator"]
        inputs[meta.get("code", pid)] = {key: value for key, value in item.items() if key not in ("points", "all_history", "observation_windows")}
        last = item.get("latest", {})
        latest_rows.append(dict(id=pid, code=meta.get("code"), name=meta["name"], source_type=meta.get("source_type"),
                                frequency=meta["frequency"], unit=meta["unit"], date=last.get("date"), value=last.get("value"),
                                target_period=item.get('target_period') or item.get('coverage',{}).get('last_source_period'),
                                target_value=item.get('target_value') if meta.get('source_type')=='computed' else item.get('coverage',{}).get('latest_source_period_value'),
                                ready_for_use=item.get('quality',{}).get('readiness',{}).get('ready_for_use',False),
                                age_calendar_days=last.get("age_calendar_days"), status=item["status"], issues=";".join(item["issues"]),
                                change_from_previous_observation=last.get("change_from_previous_observation"),
                                change_basis_points=last.get("change_basis_points"),
                                last_successful_fetch_at=item.get("provenance", {}).get("last_successful_fetch_at")))
        for days, stats in item.get("calendar_windows", {}).items():
            rolling_rows.append(dict(id=pid, unit=meta["unit"], calendar_days=days,
                                     **{key: stats[key] for key in ("count", "start_date", "end_date", "mean", "median", "min", "max", "sample_std", "current_zscore", "current_percentile_le")}))
    atomic_text(output / "macro_skill_inputs.json", json_text(dict(schema_version=1, as_of_date=macro["as_of_date"],
                source=metadata["upstream"], status=macro["status"], conventions=macro.get("conventions", {}), coverage_notes=macro.get("coverage_notes", []), indicators=inputs)))
    atomic_text(output / "macro_latest.csv", csv_text(latest_rows, ["id", "code", "name", "source_type", "frequency", "unit", "date", "value",
                "target_period", "target_value", "ready_for_use", "age_calendar_days", "status", "issues", "change_from_previous_observation", "change_basis_points", "last_successful_fetch_at"]))
    atomic_text(output / "macro_rolling.csv", csv_text(rolling_rows, ["id", "unit", "calendar_days", "count", "start_date", "end_date", "mean", "median",
                "min", "max", "sample_std", "current_zscore", "current_percentile_le"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "statistics_config.json")
    parser.add_argument("--source-dir", type=Path, default=ROOT.parent / "financial_data")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(VN_TZ).date())
    parser.add_argument("--validate", action="store_true", help="Validate statistics config without reading price files")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.as_of > datetime.now(VN_TZ).date():
        parser.error("as-of cannot be after today in Asia/Ho_Chi_Minh")
    try:
        cfg = load_config(args.config)
        if args.validate:
            print("Statistics config valid")
            return 0
        report = build(cfg, args.config, args.source_dir, args.output_dir, args.as_of)
        atomic_text(args.output_dir.parent / "reports/build_report.json", json_text(report))
        LOG.info("Statistics: %s; %s series; output %s", report["status"], report["asset_count"], args.output_dir)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            lines = ["## Daily asset statistics", f"Status: **{report['status']}**", "", "| Asset | Latest date | Latest value | Status |", "|---|---|---:|---|"]
            lines += [f"| {pid} | {item['latest_date']} | {item['latest_value']} | {item['status']} |" for pid, item in report["assets"].items()]
            lines += ["", f"Macro: **{report['macro_status']}**, {report['macro_indicator_count']} indicators."]
            lines += [f"- {message}" for message in report["macro_warnings"]]
            with open(summary, "a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
        return 0 if report["status"] == "ok" else 1
    except Exception as exc:
        LOG.exception("Statistics build failed")
        report = dict(schema_version=1, status="error", as_of_date=args.as_of.isoformat(),
                      generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), errors=[str(exc)])
        atomic_text(args.output_dir.parent / "reports/build_report.json", json_text(report))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
