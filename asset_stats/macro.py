"""Native-frequency macro levels and transparent derived indicators; no price returns."""
from __future__ import annotations

import hashlib
import math
import re
from datetime import date, datetime, timedelta, timezone
from statistics import fmean

from .metrics import describe, ema_sequence
from .sources import require
from .availability import available

CALENDAR_WINDOWS = (30, 60, 90, 180, 365, 1095, 1825)
OBSERVATION_WINDOWS = {"daily": (20, 60, 252), "weekly": (4, 13, 52), "monthly": (3, 6, 12, 36, 60), "quarterly": (4, 8, 20)}
VN = timezone(timedelta(hours=7))


def shift_month(day, months):
    value = day.year * 12 + day.month - 1 + months
    return date(value // 12, value % 12 + 1, 1)


def lag_transform(points, months, operation="growth", exponent=1):
    """Exact calendar-period lag. Missing months stay missing, never positional shift."""
    values = dict(points)
    output = []
    for day, current in points:
        previous = values.get(shift_month(day, -months))
        value = None
        if current is not None and previous is not None:
            if operation == "difference":
                value = current - previous
            elif current > 0 and previous > 0:
                value = ((current / previous) ** exponent - 1) * 100
        output.append((day, value))
    return output


def combine(inputs, function, dates=None):
    """Exact same-date intersections; retain explicit gaps instead of carrying values."""
    maps = [dict(points) for points in inputs]
    days = sorted(set().union(*(set(item) for item in maps))) if dates is None else sorted(dates)
    result = []
    for day in days:
        values = [item.get(day) for item in maps]
        value = function(*values) if all(value is not None for value in values) else None
        require(value is None or math.isfinite(value), "Nonfinite derived macro observation")
        result.append((day, value))
    return result


def snapshot(meta, points, as_of, provenance, inherited_issues=()):
    points = sorted((day, value) for day, value in points if day <= as_of)
    usable = [(day, value) for day, value in points if value is not None]
    require(points, "No observation periods")
    last_day, last_value = usable[-1] if usable else (points[-1][0],None)
    issues = list(inherited_issues)
    if not usable:
        issues.append('no_computable_observations')
    if points[-1][1] is None:
        issues.append('latest_source_period_missing')
    age = (as_of - last_day).days
    if age > meta["max_age_days"]:
        issues.append("stale_observation_period")
    previous = usable[-2] if len(usable) > 1 else None
    difference = last_value - previous[1] if previous else None
    windows = {}
    for size in CALENDAR_WINDOWS:
        start = last_day - timedelta(days=size - 1)
        window = [(day, value) for day, value in points if start <= day <= last_day]
        stats = describe([value for _, value in window if value is not None], last_value)
        stats.update(start_date=start.isoformat(), end_date=last_day.isoformat(),
                     source_rows=len(window), missing_observations=sum(value is None for _, value in window),
                     full_history_available=bool(usable and usable[0][0] <= start))
        windows[str(size)] = stats
    observation_windows = {}
    for size in OBSERVATION_WINDOWS[meta["frequency"]]:
        window = usable[-size:]
        observation_windows[str(size)] = dict(**describe([v for _, v in window], last_value),
                                             start_date=window[0][0].isoformat() if window else None, end_date=last_day.isoformat(),
                                             full_history_available=len(window) == size)
    values = [value for _, value in usable]
    ema = {str(n): ema_sequence(values, n)[-1] if values else None for n in (20, 50, 200)}
    sma = {str(n): fmean(values[-n:]) if len(values) >= n else None for n in (20, 50, 200)}
    return dict(indicator=meta, status="incomplete" if issues else "ok", issues=sorted(set(issues)),
                as_of_date=as_of.isoformat(), latest=dict(date=last_day.isoformat() if usable else None, value=last_value,
                age_calendar_days=age if usable else None, previous_date=previous[0].isoformat() if previous else None,
                change_from_previous_observation=difference,
                change_basis_points=difference * 100 if difference is not None and meta["unit"] in ("percent", "percentage_points") else None,
                gap_calendar_days=(last_day - previous[0]).days if previous else None),
                coverage=dict(first_date=points[0][0].isoformat(), last_source_period=points[-1][0].isoformat(),
                              latest_source_period_value=points[-1][1],
                              source_rows=len(points), observations=len(usable), missing_observations=len(points) - len(usable)),
                all_history=describe(values, last_value), calendar_windows=windows, observation_windows=observation_windows,
                technical=dict(ema=ema, sma=sma, basis="Last N nonmissing native-frequency observations; no fill",
                    observation_date=last_day.isoformat() if usable else None,scope='last_computable_native_observation',
                    availability=dict(ema={str(n):dict(available(ema[str(n)],n,len(values),last_day.isoformat()),scope='last_computable_native_observation') for n in (20,50,200)},
                                      sma={str(n):dict(available(sma[str(n)],n,len(values),last_day.isoformat()),scope='last_computable_native_observation') for n in (20,50,200)})),
                provenance=provenance, points=[[day.isoformat(), value] for day, value in points])


def build_macro(reader, config, as_of, research=None):
    catalog = reader.json(config["config"])
    require(catalog.get("version") == 1 and isinstance(catalog.get("series"), list), "Unsupported macro catalog")
    directory = config["directory"].rstrip("/")
    manifest = reader.json(f"{directory}/fetch_manifest.json")
    require(manifest.get("schema_version") == 1 and isinstance(manifest.get("series"), dict), "Unsupported macro manifest")
    raw, output, errors, by_code, observation_log = {}, {}, [], {}, {}
    for spec in catalog["series"]:
        pid = spec["id"]
        require(isinstance(pid, str) and re.fullmatch(r"[a-z][a-z0-9_]*", pid) and pid not in output, "Invalid/duplicate macro id")
        require(spec["code"] not in by_code, "Duplicate FRED macro code")
        by_code[spec["code"]] = pid
        try:
            require(spec["frequency"] in OBSERVATION_WINDOWS, "Invalid macro frequency")
            require(type(spec["max_age_days"]) is int and spec["max_age_days"] > 0, "Invalid macro freshness limit")
            provenance = manifest["series"][pid]
            payload = reader.payload(f"{directory}/{pid}.csv")
            # The upstream content hash uses canonical LF newlines, independently of Git checkout settings.
            require(hashlib.sha256(payload.replace(b"\r\n", b"\n")).hexdigest() == provenance["sha256"], "Macro CSV/provenance hash mismatch")
            fields, rows = reader.csv(f"{directory}/{pid}.csv")
            require(fields == ["date", "value"], "Invalid native macro columns")
            points, seen = [], set()
            for row in rows:
                day = date.fromisoformat(row["date"])
                require(day.isoformat() == row["date"] and day not in seen, "Invalid/duplicate observation date")
                seen.add(day)
                value = None if row["value"] == "" else float(row["value"])
                require(value is None or math.isfinite(value), "Invalid macro number")
                require(spec["frequency"] not in ("monthly", "quarterly") or day.day == 1, "Invalid monthly/quarterly period")
                require(spec["frequency"] != "quarterly" or day.month in (1, 4, 7, 10), "Invalid quarter")
                if day <= as_of:
                    points.append((day, value))
            source_status = provenance.get("status")
            issues = []
            if source_status == "retained":
                issues.append("latest_source_fetch_failed_using_retained")
            elif source_status != "ok":
                issues.append("latest_source_fetch_failed")
            fetched = datetime.fromisoformat(provenance["last_successful_fetch_at"])
            require(fetched.tzinfo is not None, "Fetch time must include timezone")
            fetch_age = (as_of - fetched.astimezone(VN).date()).days
            if fetch_age > 3:
                issues.append("source_not_refreshed_in_3_days")
            require(fetch_age >= 0, "Source was fetched after requested as-of date; historical vintages unavailable")
            meta = dict(spec, source_type="published", source_url=provenance["source_url"])
            output[pid] = snapshot(meta, points, as_of, dict(**provenance, fetch_age_calendar_days=fetch_age), issues)
            if provenance.get('tracking'):
                tracking=provenance['tracking']
                track_path=f"{directory}/{tracking['path']}"
                require(hashlib.sha256(reader.payload(track_path).replace(b'\r\n',b'\n')).hexdigest()==tracking['sha256'],'Observation tracking hash mismatch')
                tracked=reader.json(track_path)
                require(tracked.get('schema_version')==1 and tracked.get('record_fields')==['value','first_seen_at','value_first_seen_at'],'Unsupported observation tracking schema')
                payload=reader.payload(f"{directory}/{provenance['payload_path']}")
                require(hashlib.sha256(payload).hexdigest()==provenance['payload_sha256'],'Original macro publisher payload hash mismatch')
                observation_log[spec['code']]=dict(tracked,latest_original_utf8_text=payload.decode('utf-8'),latest_payload_sha256=provenance['payload_sha256'])
                last=output[pid]['latest']
                record=tracked['records'].get(last['date'])
                if record:
                    require(record[0]==last['value'],'Tracked value differs from latest observation')
                    output[pid]['tracked_time']=dict(first_seen_at=record[1],value_first_seen_at=record[2],
                        initial_import_at=tracked['initial_import_at'],tracking_started_at=tracked['tracking_started_at'],
                        revision_status='forward_tracking_available_since_tracking_started_at; historical_release_vintage_unknown')
            if research and spec['code'] in ('VIXCLS','GVZCLS','OVXCLS'):
                from .research import cboe_fallback
                try:
                    points,replacement=cboe_fallback(points,output[pid],research,spec,as_of)
                    if replacement:output[pid]=replacement
                except Exception as fallback_error:
                    output[pid]['fallback_rejected']=dict(reason=str(fallback_error),retained_source='original verified FRED distribution')
            raw[pid] = points
        except Exception as exc:
            output[pid] = dict(indicator=spec, status="error", issues=[str(exc)])
            errors.append(f"{pid}: {exc}")

    def derived(pid, name, codes, frequency, unit, formula, function, lag_months=None, operation="growth", anchor_policy="same_frequency_latest_source_period"):
        parents = [by_code.get(code) for code in codes]
        meta = dict(id=pid, name=name, group="derived", frequency=frequency, unit=unit, source_type="computed",
                    formula=formula, component_ids=parents, anchor_policy=anchor_policy,
                    max_age_days=max((output[p]["indicator"]["max_age_days"] for p in parents if p in output), default=14))
        missing, valid_parent_period = [], None
        try:
            require(all(p in raw for p in parents), f"Missing inputs: {codes}")
            expected_units = {"DGS10":"percent", "DGS2":"percent", "DGS3MO":"percent", "DFII10":"percent",
                              "WALCL":"million_USD", "WDTGAL":"million_USD", "RRPONTSYD":"billion_USD",
                              "DEXUSEU":"USD_per_EUR", "DEXJPUS":"JPY_per_USD", "DEXUSUK":"USD_per_GBP",
                              "DEXCAUS":"CAD_per_USD", "DEXSDUS":"SEK_per_USD", "DEXSZUS":"CHF_per_USD"}
            for code, parent in zip(codes, parents):
                if code in expected_units:
                    require(output[parent]["indicator"]["unit"] == expected_units[code], f"Wrong source unit for {code}")
            issues = [f"component_incomplete:{p}" for p in parents if output[p]["status"] != "ok"]
            points = function(*[raw[p] for p in parents])
            # Missing native inputs can make a latest derived period unavailable while the job is healthy.
            # Keep the last computable value/date, and surface the unavailable newer period explicitly.
            anchors = [by_code[code] for code in ("WALCL", "WDTGAL")] if anchor_policy == "weekly_balance_sheet_period" else parents
            require(all(output[p]["indicator"]["frequency"] == frequency for p in anchors), "Anchor frequency mismatch")
            valid_parent_period = max(day for p in anchors for day, _ in raw[p])
            if dict(points).get(valid_parent_period) is None:
                issues.append("latest_input_period_not_computable")
            for code, parent in zip(codes, parents):
                requirements = [(valid_parent_period, "current_period_numerator" if lag_months else "same_period_input")]
                if lag_months:
                    role = "year_ago_denominator" if lag_months == 12 else "previous_month_denominator" if lag_months == 1 else "prior_period_denominator"
                    if operation == "difference":
                        role = "prior_period_subtrahend"
                    requirements.append((shift_month(valid_parent_period, -lag_months), role))
                for period, role in requirements:
                    value = dict(raw[parent]).get(period)
                    nonpositive = value is not None and lag_months and operation != "difference" and value <= 0
                    if value is None or nonpositive:
                        missing.append(dict(series=code, series_id=parent, period=period.isoformat(), role=role,
                                            reason="missing_observation" if value is None else "nonpositive_input"))
                        if code in ('CPIAUCSL','CPILFESL') and period==date(2025,10,1):
                            missing[-1].update(missing_reason='publisher_data_unavailable_shutdown_2025',
                                explanation_source_url='https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm')
                        else:
                            missing[-1].update(missing_reason='nonpositive_input' if nonpositive else 'source_returned_null' if period in dict(raw[parent]) else 'insufficient_imported_history' if period<min(day for day,_ in raw[parent]) else 'source_period_absent_cause_unverified',explanation_source_url=None)
                        if period.isoformat() in output[parent]['provenance'].get('source_omitted_periods',[]):
                            missing[-1]['missing_reason']='previously_observed_period_omitted_from_latest_source_response'
            output[pid] = snapshot(meta, points, as_of,
                                   dict(components={p: output[p]["provenance"] for p in parents}, alignment="Exact observation dates; no carry/forward fill"), issues)
            output[pid].update(target_period=valid_parent_period.isoformat(), target_value=dict(points).get(valid_parent_period),
                               last_computable=dict(output[pid]["latest"]) if output[pid]['latest']['value'] is not None else None, missing_dependencies=missing,
                               component_periods={code:valid_parent_period.isoformat() for code in codes})
        except Exception as exc:
            output[pid] = dict(indicator=meta, status="error", issues=[str(exc)], target_period=valid_parent_period.isoformat() if valid_parent_period else None,
                               missing_dependencies=missing or [dict(series=code, series_id=parent, period=None, role="input_series", reason="unavailable_source")
                                                                for code, parent in zip(codes, parents) if parent not in raw])
            errors.append(f"{pid}: {exc}")

    for code in ("CPIAUCSL", "CPILFESL", "PCEPI", "PCEPILFE", "M2SL", "CES0500000003", "INDPRO"):
        if code not in by_code:
            continue
        parent = output[by_code[code]]["indicator"]
        for suffix, label, lag, exponent in (("mom", "MoM", 1, 1), ("yoy", "YoY", 12, 1), ("3m_annualized", "3 tháng năm hóa", 3, 4)):
            derived(f"{parent['id']}_{suffix}_pct", f"{parent['name']} · {label}", [code], "monthly", "percent",
                    f"((level[t] / level[t-{lag} calendar months])^{exponent} - 1) * 100",
                    lambda points, n=lag, e=exponent: lag_transform(points, n, exponent=e), lag_months=lag)
    if "PAYEMS" in by_code:
        derived("us_payrolls_monthly_change", "Thay đổi việc làm phi nông nghiệp", ["PAYEMS"], "monthly", "thousand_persons",
                "PAYEMS[t] - PAYEMS[t-1 calendar month]", lambda p: lag_transform(p, 1, "difference"), lag_months=1, operation="difference")
    if "GDPC1" in by_code:
        for suffix, months, exponent in (("qoq_annualized", 3, 4), ("yoy", 12, 1)):
            derived(f"us_real_gdp_{suffix}_pct", f"GDP thực Mỹ · {suffix}", ["GDPC1"], "quarterly", "percent",
                    f"((GDPC1[t] / GDPC1[t-{months} months])^{exponent} - 1) * 100",
                    lambda p, n=months, e=exponent: lag_transform(p, n, exponent=e), lag_months=months)
    for pid, name, codes in (("yield_curve_10y_2y", "Đường cong lợi suất 10Y − 2Y", ["DGS10", "DGS2"]),
                             ("yield_curve_10y_3m", "Đường cong lợi suất 10Y − 3M", ["DGS10", "DGS3MO"]),
                             ("inflation_compensation_10y", "Bù đắp lạm phát 10 năm", ["DGS10", "DFII10"])):
        if any(code in by_code for code in codes):
            derived(pid, name, codes, "daily", "percentage_points", " - ".join(codes) + "; same-date yields; includes risk/liquidity premia",
                    lambda a, b: combine([a, b], lambda x, y: x - y))
    liquidity_codes = ["WALCL", "WDTGAL", "RRPONTSYD"]
    if any(code in by_code for code in liquidity_codes):
        derived("us_net_liquidity_proxy", "Proxy thanh khoản ròng Mỹ", liquidity_codes, "weekly", "billion_USD",
                "WALCL/1000 - WDTGAL/1000 - RRPONTSYD; exact common Wednesday; heuristic, not official liquidity aggregate",
                lambda a, b, c: combine([a, b, c], lambda x, y, z: x / 1000 - y / 1000 - z, dates=set(dict(a)) | set(dict(b))),
                anchor_policy="weekly_balance_sheet_period")
    fx_codes = ["DEXUSEU", "DEXJPUS", "DEXUSUK", "DEXCAUS", "DEXSDUS", "DEXSZUS"]
    if any(code in by_code for code in fx_codes):
        derived("synthetic_dxy", "USD 6 đồng tiền · công thức DXY", fx_codes, "daily", "index",
                "50.14348112 * EURUSD^-0.576 * USDJPY^0.136 * GBPUSD^-0.119 * USDCAD^0.091 * USDSEK^0.042 * USDCHF^0.036; Fed H.10 noon quotes, not official ICE DXY close",
                lambda *inputs: combine(inputs, lambda *v: 50.14348112 * math.prod(x ** p for x, p in zip(v, (-.576, .136, -.119, .091, .042, .036))) if all(x > 0 for x in v) else None))
    warnings = []
    for pid, item in output.items():
        if item["status"] == "incomplete":
            message = f"{pid}: {', '.join(item['issues'])}"
            if item["indicator"]["source_type"] == "published" and any(code in item['issues'] for code in ('latest_source_fetch_failed','source_not_refreshed_in_3_days','stale_observation_period')):
                errors.append(message)
            else:
                warnings.append(message)
    return dict(schema_version=1, as_of_date=as_of.isoformat(), status="incomplete" if errors or warnings else "ok",
                indicator_count=len(output), published_count=len(catalog["series"]), computed_count=len(output)-len(catalog["series"]),
                conventions=dict(observation_date="Native observation period, not release/publication date; monthly/quarterly dates are period starts",
                                 vintage="Latest available revised vintage. No historical release timestamps; unsuitable for point-in-time backtests",
                                 missing="null; never forward fill or convert missing data to zero",
                                 statistics="Level statistics in native units; sample std ddof=1; calendar windows end at latest usable observation",
                                 technical="SMA/EMA use valid native observations, not calendar days; holidays/missing entries are skipped",
                                 correlations="Macro levels are excluded from asset price-return correlations",
                                 dollar_indices="Fed broad USD and computed six-currency index have different baskets; neither is an official ICE DXY close"),
                coverage_notes=["US-centric coverage plus ECB deposit rate and six Fed FX pairs.",
                                "BoE/BoJ/PBoC policy decisions, non-US CPI, PMI, MOVE, COT, ETF flows, physical inventories and event calendars are not covered."],
                indicators=output, errors=errors, warnings=warnings,_observation_log=observation_log)
