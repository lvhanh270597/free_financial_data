"""Additive field/use-case contracts. Legacy flags remain intact for existing readers."""
from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo


DEFINITIONS = {
    "community_daily_no_quote_time": ("warning", ["quote_at"], "Daily community archive has no quote time; daily context remains conditional on source acceptance"),
    "sjc_time_unknown_start_of_day_cutoff": ("warning", ["quote_at", "comparison_cutoff"], "Premium alignment uses a conservative cutoff because quote time is unknown"),
    "webgia_daily_branch_unspecified": ("warning", ["venue"], "Daily quote does not identify the SJC branch"),
    "carried_quote": ("warning", ["session_date", "quote_at", "daily_price"], "Quote was carried from an earlier observation; not a fresh quote for the session label"),
    "sjc_carried_quote": ("warning", ["session_date", "quote_at", "daily_price"], "SJC quote was carried from an earlier date"),
    "low_above_high": ("error", ["high", "low", "ohlc", "atr"], "Source low is greater than high; close requires separate eligibility checks"),
    "open_outside_daily_range": ("error", ["open", "ohlc", "atr"], "Source open is outside its reported high/low range"),
    "close_outside_daily_range": ("warning", ["high", "low", "ohlc", "atr"], "Source close is outside high/low; preserve close separately without claiming settlement semantics"),
    "suspect_close_scale_or_jump_over_20pct": ("error", ["close", "daily_price", "returns", "ohlc", "atr"], "Source close scale/jump failed the configured quality guard"),
    "nonpositive_price": ("warning", ["returns", "log_returns"], "Nonpositive price can be a valid level; percentage/log returns using this endpoint are unavailable"),
    "same_day_not_time_synchronized": ("warning", ["intraday_quote", "synchronized_comparison"], "Same calendar labels do not establish synchronized quote times"),
    "world_source_quality_flagged": ("warning", ["component_provenance"], "Inspect the underlying gold component's field-specific issues"),
    "fx_source_quality_flagged": ("warning", ["component_provenance"], "Inspect the underlying FX component's field-specific issues"),
}


def issue(code, fields=None, severity=None, reason=None, **extra):
    base = code.split(":")[-1]
    level, affected, explanation = DEFINITIONS.get(base, ("warning", ["unclassified"], "Unclassified source issue; consumer review required"))
    return dict(code=code, severity=severity or level, affected_fields=fields or affected,
                reason=reason or explanation, **extra)


def schedule(frequency, provider=None):
    return dict(observation_frequency=frequency,
                provider_publication_frequency="weekly" if provider in ("DTWEXBGS", "DEXUSEU", "DEXJPUS", "DEXUSUK", "DEXCAUS", "DEXSDUS", "DEXSZUS") else None,
                provider_publication_frequency_basis="Fed H.10 weekly release; native daily observations" if provider in ("DTWEXBGS", "DEXUSEU", "DEXJPUS", "DEXUSUK", "DEXCAUS", "DEXSDUS", "DEXSZUS") else None,
                pipeline_schedule_timezone="Asia/Saigon", typical_publication_lag_days=None,
                session_calendar=None, holiday_calendar=None, release_timezone=None,
                next_expected_update_at=None, next_expected_update_source_url=None,
                publication_schedule_status="unverified", overdue=None,
                overdue_reason="No verified release/session calendar; use independent age guards")


def timing(period, frequency, fetch_at=None):
    return dict(observation_period=period, observation_frequency=frequency,
                observation_period_convention="period_start" if frequency in ("monthly", "quarterly") else "source_observation_date",
                released_at=None, first_seen_at=None, vintage_at=None,
                revision_status="latest_available_may_be_revised; historical_release_vintages_unavailable",
                last_successful_fetch_at=fetch_at)


def benchmark(meta):
    symbol, instrument = meta.get("symbol", ""), meta.get("instrument_type", "")
    futures = "futures" in instrument or symbol.endswith("=F")
    price_type = ("bid" if instrument == "domestic_gold_bid" else "ask" if instrument == "domestic_gold_ask"
                  else "midpoint" if instrument == "domestic_gold_midpoint" or meta.get("price_basis") == "bid_ask_midpoint"
                  else "derived" if instrument.startswith("derived_") or meta.get("kind") == "signed_metric" else "close")
    return dict(symbol=symbol, instrument_type=instrument, currency=meta.get("currency"), unit=meta.get("unit"),
                price_type=price_type, venue=None, venue_status="not_retained_in_source", source_type="computed" if price_type in ("derived", "midpoint") else "published",
                futures=dict(is_futures=futures, contract_symbol=None, delivery_month=None, expiry_at=None,
                             continuous_alias=futures and symbol.endswith("=F"),
                             roll_method="provider_defined_unverified" if futures else None,
                             adjustment_method="provider_defined_unverified" if futures else None,
                             settlement_semantics="unverified" if futures else None))


def bar_timing(row, fetch_at=None):
    # Source timestamps/closing calendars were not retained. Never invent midnight or a venue close.
    return dict(session_date=row["date"].isoformat(), source_timezone=row.get("source_timezone"),
                bar_start_utc=None, bar_end_utc=None, quote_at=row.get("quote_at") or None,
                is_closed=None, closure_basis="exact_bar_boundaries_and_official_session_close_not_retained",
                **timing(row["date"].isoformat(), "daily", fetch_at))


def row_usability(row):
    unknown = [flag for flag in row["flags"] if flag.split(":")[-1] not in DEFINITIONS]
    carried = any(flag.split(":")[-1] in ("carried_quote", "sjc_carried_quote") for flag in row["flags"])
    quote = row.get("quote_at")
    quote_valid = False
    if quote:
        try:
            quote_valid = datetime.fromisoformat(quote.replace("Z", "+00:00")).tzinfo is not None
        except (ValueError, TypeError):
            pass
    valid = bool(row["eligible"] and not unknown)
    return dict(daily_context=valid, daily_price=valid and not carried,
                ohlc=bool(valid and row.get("ohlc_eligible")), atr=bool(valid and row.get("ohlc_eligible")),
                intraday_quote=False, quote_timestamp_available=quote_valid,
                reason="Intraday eligibility requires a current timestamp, source benchmark and consumer freshness check; daily feed does not certify it")


def source_fetch(reader, spec, as_of):
    report_path, state, fetched, scope = None, "unknown", None, None
    if spec.get("auto_price"):
        report_path, scope = "market_data/data/fetch_report.json", spec["id"]
    elif spec.get("path", "").startswith("gold/"):
        report_path, scope = "gold/fetch_report.json", ("sjc" if spec["id"].startswith("sjc") else "fx" if spec["id"] == "usdvnd" else "world")
    if report_path:
        try:
            report = reader.json(report_path)
            if "products" in report:
                product = report["products"].get(spec["id"], {})
                state = product.get("status", "unknown")
                if state == "ok":
                    fetched = report.get("fetched_at")
            elif report.get("requested_source") in ("all", scope):
                # An aggregate error cannot certify a particular component's successful fetch.
                state = "ok" if not report.get("errors") else "unverified_partial_fetch"
                if state == "ok":
                    fetched = report.get("fetched_at")
        except (OSError, ValueError, KeyError):
            pass
    age = None
    if fetched:
        try:
            instant = datetime.fromisoformat(fetched.replace("Z", "+00:00"))
            if instant.tzinfo is None:
                raise ValueError("Timezone missing")
            age = (as_of - instant.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()).days
            if age < 0:
                state = "future_fetch_relative_to_as_of"
        except (ValueError, TypeError):
            fetched, state = None, "invalid_fetch_timestamp"
    return dict(status=state, last_successful_fetch_at=fetched, age_calendar_days=age,
                evidence_path=report_path, scope=scope, evidence_kind="dataset_fetch_report; not observation release time")


def enrich_price(item, snapshot, spec, reader, as_of, max_age):
    latest = next(row for row in reversed(item.rows) if row["value"] is not None)
    fetch = source_fetch(reader, spec, as_of)
    issues = [issue(flag) for flag in latest["flags"]]
    issues += [issue(reason, severity="error", fields=["daily_price"], reason="Configured exclusion or missing/invalid price") for reason in latest["exclusion_reasons"] if reason not in latest["flags"]]
    usability = row_usability(latest)
    age = (as_of - latest["date"]).days
    quality = dict(contract_version="1.1", source_fetch=fetch,
                   observation=dict(status="invalid" if not latest["eligible"] else "warning" if issues else "valid", issues=issues),
                   derivation=dict(status="not_applicable" if not item.metadata.get("components") and "premium" not in item.id else "computable" if latest["eligible"] else "not_computable", missing_dependencies=[]),
                   freshness=dict(status="stale" if age > max_age else "within_age_limit", observation_age_calendar_days=age,
                                  max_age_days=max_age, source_fetch_age_calendar_days=fetch["age_calendar_days"],
                                  source_fetch_status="unknown" if fetch["age_calendar_days"] is None else "future" if fetch["age_calendar_days"] < 0 else "stale" if fetch["age_calendar_days"] > 3 else "within_age_limit",
                                  schedule=schedule("daily")), usability=usability)
    item.metadata["benchmark"] = benchmark(item.metadata)
    snapshot["asset"]["benchmark"] = item.metadata["benchmark"]
    snapshot["quality"] = quality
    snapshot["latest"].update(bar_timing(latest, fetch["last_successful_fetch_at"]))
    return quality


def enrich_macro(output):
    for item in output["indicators"].values():
        meta, last = item["indicator"], item.get("latest")
        provenance = item.get("provenance", {})
        computed = meta.get("source_type") == "computed"
        source_failed = any("fetch" in value or "component_incomplete" in value for value in item.get("issues", []))
        details = []
        stable_codes = {"stale_observation_period", "source_not_refreshed_in_3_days", "latest_source_fetch_failed", "latest_input_period_not_computable"}
        for legacy in item.get("issues", []):
            code = legacy if legacy in stable_codes else "component_incomplete" if legacy.startswith("component_incomplete:") else "derivation_error" if computed else "source_data_error"
            details.append(issue(code, severity="warning" if computed and code != "derivation_error" else "error", fields=["derived_value" if computed else "value"],
                                 reason=legacy.replace("_", " "), component_id=legacy.split(":", 1)[1] if code == "component_incomplete" else None))
        missing = item.get("missing_dependencies", [])
        item["quality"] = dict(contract_version="1.1",
            source_fetch=dict(status="component_error" if source_failed else "see_components" if computed else provenance.get("status", "unknown"),
                              last_successful_fetch_at=provenance.get("last_successful_fetch_at"), components=provenance.get("components")),
            observation=dict(status="valid" if last else "unavailable", issues=[] if computed else details),
            derivation=dict(status="not_computable_for_latest_input_period" if missing else "computable" if last else "unavailable",
                            target_period=item.get("target_period"), missing_dependencies=missing, issues=details if computed else []),
            freshness=dict(status="stale" if last and last["age_calendar_days"] > meta["max_age_days"] else "within_age_limit" if last else "unknown",
                           observation_age_calendar_days=last.get("age_calendar_days") if last else None,
                           max_age_days=meta["max_age_days"], source_fetch_age_calendar_days=provenance.get("fetch_age_calendar_days"), schedule=schedule(meta["frequency"], meta.get("code"))),
            usability=dict(level=bool(last and not computed and not source_failed),
                           latest_input_period=bool(last and not missing and item["status"] == "ok"),
                           historical_last_computable=bool(last), point_in_time_backtest=False))
        if last:
            last["time"] = timing(last["date"], meta["frequency"], provenance.get("last_successful_fetch_at"))


def failed_price_quality(error):
    return dict(contract_version="1.1", source_fetch=dict(status="unknown", last_successful_fetch_at=None),
                observation=dict(status="unavailable", issues=[issue("asset_build_failed", fields=["daily_price", "ohlc", "atr"], severity="error", reason=error)]),
                derivation=dict(status="unavailable", missing_dependencies=[]), freshness=dict(status="unknown"),
                usability=dict(daily_context=False, daily_price=False, ohlc=False, atr=False, intraday_quote=False))
