"""Additive field/use-case contracts. Legacy flags remain intact for existing readers."""
from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from .readiness import normalize_fetch, evaluate


DEFINITIONS = {
    "community_daily_no_quote_time": ("warning", ["quote_at"], "Daily community archive has no quote time; daily context remains conditional on source acceptance"),
    "sjc_time_unknown_start_of_day_cutoff": ("warning", ["quote_at", "comparison_cutoff"], "Premium alignment uses a conservative cutoff because quote time is unknown"),
    "webgia_daily_branch_unspecified": ("warning", ["venue"], "Daily quote does not identify the SJC branch"),
    "carried_quote": ("warning", ["session_date", "quote_at", "daily_price"], "Quote was carried from an earlier observation; not a fresh quote for the session label"),
    "sjc_carried_quote": ("warning", ["session_date", "quote_at", "daily_price"], "SJC quote was carried from an earlier date"),
    "low_above_high": ("error", ["high", "low", "ohlc", "atr"], "Source low is greater than high; close requires separate eligibility checks"),
    "incomplete_ohlc": ("error", ["open", "high", "low", "ohlc", "atr"], "Partially populated OHLC input; close eligibility is evaluated independently"),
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
    evidence=meta.get('provider_benchmark_evidence',{})
    return dict(symbol=symbol, instrument_type=instrument, currency=meta.get("currency"), unit=meta.get("unit"),
                price_type=price_type, venue=evidence.get('exchangeName'), venue_status="provider_reported_code; not normalized execution venue" if evidence else "not_retained_in_source",
                evidence_path=meta.get('source_evidence_path'),source_type="computed" if price_type in ("derived", "midpoint") else "published",
                futures=dict(is_futures=futures, contract_symbol=None, delivery_month=None, expiry_at=None,
                             continuous_alias=futures and symbol.endswith("=F"),
                             roll_method="provider_defined_unverified" if futures else None,
                             adjustment_method="provider_defined_unverified" if futures else None,
                             settlement_semantics="unverified" if futures else None))


def bar_timing(row, fetch_at=None):
    # Source timestamps/closing calendars were not retained. Never invent midnight or a venue close.
    result=dict(session_date=row["date"].isoformat(), source_timezone=row.get("source_timezone"),
                bar_start_utc=None, bar_end_utc=None, quote_at=row.get("quote_at") or None,
                is_closed=None, closure_basis="exact_bar_boundaries_and_official_session_close_not_retained",
                **timing(row["date"].isoformat(), "daily", fetch_at))
    if row.get('source_time_evidence'):
        result.update(row['source_time_evidence'])
    return result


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
                ohlc=bool(valid and row.get("ohlc_eligible")), ohlc_input_eligible=bool(valid and row.get("ohlc_eligible")),
                atr=False, atr14_available=False,
                intraday_quote=False, quote_timestamp_available=quote_valid,
                reason="Intraday eligibility requires a current timestamp, source benchmark and consumer freshness check; daily feed does not certify it")


def source_fetch(reader, spec, as_of):
    if spec.get('vietnam_index'):
        source=spec['vietnam_source']
        return normalize_fetch(dict(status=source.get('status','unknown'),last_attempt_status=source.get('last_attempt_status'),
            last_attempt_at=source.get('last_attempt_at'),last_successful_fetch_at=source.get('last_successful_fetch_at'),
            evidence_path='vietnam_data/data/manifest.json',scope='VNINDEX'),as_of)
    report_path, state, fetched, scope = None, "unknown", None, None
    attempts = {}
    if spec.get("auto_price"):
        report_path, scope = "market_data/data/fetch_report.json", spec["id"]
    elif spec.get("path", "").startswith("gold/"):
        report_path, scope = "gold/fetch_report.json", ("sjc" if spec["id"].startswith("sjc") else "fx" if spec["id"] == "usdvnd" else "world")
    if report_path:
        try:
            report = reader.json(report_path)
            if "products" in report:
                product = report["products"].get(spec["id"], {})
                attempts = {key:product.get(key) for key in ('last_attempt_at','last_attempt_status')}
                state = product.get("status", "unknown")
                fetched = product.get('last_successful_fetch_at')
                if state == "ok":
                    fetched = fetched or report.get("fetched_at")
            elif report.get("requested_source") in ("all", scope):
                # An aggregate error cannot certify a particular component's successful fetch.
                state = "ok" if not report.get("errors") else "unverified_partial_fetch"
                if state == "ok":
                    fetched = report.get("fetched_at")
            if scope and report_path == 'gold/fetch_report.json':
                try:
                    precise=reader.json('gold/source_status.json')['sources'][scope]
                    attempts = {key:precise.get(key) for key in ('last_attempt_at','last_attempt_status')}
                    state=precise.get('last_attempt_status','unknown')
                    fetched=precise.get('last_successful_fetch_at')
                except (OSError,ValueError,KeyError):
                    pass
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
    return normalize_fetch(dict(status=state, last_successful_fetch_at=fetched, age_calendar_days=age,**attempts,
                evidence_path=report_path, scope=scope, evidence_kind="dataset_fetch_report; not observation release time"),as_of)


def enrich_price(item, snapshot, spec, reader, as_of, max_age):
    latest = item.rows[-1]
    fetch = source_fetch(reader, spec, as_of)
    issues = [issue(flag) for flag in latest["flags"]]
    issues += [issue(reason, severity="error", fields=["daily_price"], reason="Configured exclusion or missing/invalid price") for reason in latest["exclusion_reasons"] if reason not in latest["flags"]]
    usability = row_usability(latest)
    atr_available = snapshot.get('technical',{}).get('availability',{}).get('atr14_wilder',{}).get('status') == 'available'
    usability.update(atr=atr_available,atr14_available=atr_available)
    age = (as_of - latest["date"]).days
    quality = dict(contract_version="1.2", scope="latest_source_observation", observation_date=latest["date"].isoformat(), source_fetch=fetch,
                   observation=dict(status="invalid" if not latest["eligible"] else "warning" if issues else "valid", issues=issues),
                   derivation=dict(status="not_applicable" if not item.metadata.get("components") and "premium" not in item.id else "computable" if latest["eligible"] else "not_computable", missing_dependencies=[]),
                   freshness=dict(status="stale" if age > max_age else "within_age_limit", observation_age_calendar_days=age,
                                  max_age_days=max_age, source_fetch_age_calendar_days=fetch["age_calendar_days"],
                                  source_fetch_status="unknown" if fetch["age_calendar_days"] is None else "future" if fetch["age_calendar_days"] < 0 else "stale" if fetch["age_calendar_days"] > 3 else "within_age_limit",
                                  schedule=schedule("daily")), usability=usability)
    item.metadata["benchmark"] = benchmark(item.metadata)
    snapshot["asset"]["benchmark"] = item.metadata["benchmark"]
    snapshot["quality"] = quality
    quality['indicator_availability'] = snapshot.get('technical',{}).get('availability',{})
    quality['input_eligibility'] = dict(usability)
    for key in ("latest", "latest_source_observation", "latest_quoted_observation", "latest_usable"):
        value = snapshot.get(key)
        if value:
            original = next(row for row in reversed(item.rows) if row["date"].isoformat() == value["date"])
            value.update(bar_timing(original, fetch["last_successful_fetch_at"]))
    quality["usability"]["historical_last_usable"] = snapshot.get("latest_usable") is not None
    if snapshot.get("retained_previous_observation"):
        issues.append(issue("retained_previous_observation", fields=["retained_previous_observation"],
                            reason="Previous usable observation is historical context, not a price for the latest source date",
                            retained_date=snapshot["retained_previous_observation"]["observation"]["date"]))
    apply_price_readiness(snapshot,as_of)
    return quality


def enrich_macro(output):
    for item in output["indicators"].values():
        item.setdefault('as_of_date',output['as_of_date'])
        meta, last = item["indicator"], item.get("latest")
        if last and last.get('value') is None:
            last=None
        provenance = item.get("provenance", {})
        computed = meta.get("source_type") == "computed"
        source_failed = any("fetch" in value or "component_incomplete" in value for value in item.get("issues", []))
        details = []
        warning_codes = {"latest_source_fetch_failed_using_retained", "latest_source_period_missing", "no_computable_observations"}
        stable_codes = warning_codes | {"stale_observation_period", "source_not_refreshed_in_3_days", "latest_source_fetch_failed", "latest_input_period_not_computable"}
        for legacy in item.get("issues", []):
            code = legacy if legacy in stable_codes else "component_incomplete" if legacy.startswith("component_incomplete:") else "derivation_error" if computed else "source_data_error"
            details.append(issue(code, severity="warning" if code in warning_codes or computed and code != "derivation_error" else "error", fields=["derived_value" if computed else "value"],
                                 reason=legacy.replace("_", " "), component_id=legacy.split(":", 1)[1] if code == "component_incomplete" else None))
        missing = item.get("missing_dependencies", [])
        fetch = normalize_fetch(dict(provenance),date.fromisoformat(item['as_of_date']))
        item["quality"] = dict(contract_version="1.2",scope='current_target_period',observation_date=item.get('target_period') or item.get('coverage',{}).get('last_source_period'),
            source_fetch=fetch,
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
            last['time'].update(item.get('tracked_time',{}))
            release=item.get('release_evidence',{})
            if release.get('observation_period')==last['date']:
                last['time'].update(released_at=release['released_at'],release_time_basis=release['release_time_basis'],release_source_url=release['source_url'])
        q=item['quality']
        if item.get('release_evidence'):
            release=item['release_evidence']
            q['freshness']['schedule'].update(next_expected_update_at=release.get('next_expected_update_at'),
                next_expected_update_source_url=release['source_url'],release_timezone='America/New_York',
                publication_schedule_status='publisher_stated_next_event; actual_future_release_unconfirmed',
                next_event_status=release['next_event_status'])
        target=item.get('target_period') or item.get('coverage',{}).get('last_source_period')
        current_value=item.get('target_value') if computed else item.get('coverage',{}).get('latest_source_period_value')
        q['observation']['status']='not_applicable_derived_value' if computed else 'valid' if current_value is not None else 'unavailable_current_period'
        if target:
            target_age=(date.fromisoformat(item['as_of_date'])-date.fromisoformat(target)).days
            q['freshness'].update(last_computable_observation_age_calendar_days=last['age_calendar_days'] if last else None,
                observation_age_calendar_days=target_age,status='within_age_limit' if 0<=target_age<=meta['max_age_days'] else 'stale_or_future')
        q['usability']['raw_level_valid'] = bool(last and not computed)
        q['usability_scope']='Historical validity is separate; level/latest_input_period below apply daily_context/1 current-use policy'
        q['freshness'].update(observation_status=q['freshness']['status'],source_fetch_status=fetch.get('freshness_status'),
                               components=fetch.get('components'))
        if computed:
            q['freshness']['component_observations']={}
            for parent in meta.get('component_ids',[]):
                if parent not in output['indicators']:continue
                original=output['indicators'][parent]
                period=original.get('coverage',{}).get('last_source_period')
                parent_age=(date.fromisoformat(item['as_of_date'])-date.fromisoformat(period)).days if period else None
                q['freshness']['component_observations'][parent]=dict(observation_period=period,age_calendar_days=parent_age,
                    max_age_days=original['indicator']['max_age_days'],status='within_age_limit' if parent_age is not None and 0<=parent_age<=original['indicator']['max_age_days'] else 'stale_or_unavailable',
                    target_component_period=item.get('component_periods',{}).get(original['indicator'].get('code')))
        result=evaluate(item,date.fromisoformat(item['as_of_date']),macro=True,purpose='macro_level')
        q['readiness']=result
        q['freshness']['combined_status']='ready' if result['ready_for_use'] else 'not_ready'
        q['usability']['level']=not computed and result['ready_for_use']
        q['usability']['latest_input_period']=result['ready_for_use']


def apply_price_readiness(snapshot,as_of):
    q=snapshot['quality']
    fetch=q['source_fetch']
    q['freshness'].update(observation_status=q['freshness']['status'],source_fetch_status=fetch.get('freshness_status'),
                          components=fetch.get('components'))
    q['usability_scope']='Current-use readiness under daily_context/1; input_eligibility preserves raw/history eligibility'
    q['readiness']={purpose:evaluate(snapshot,as_of,purpose=purpose) for purpose in ('daily_price','atr14','intraday_quote')}
    q['usability'].update(daily_price=q['readiness']['daily_price']['ready_for_use'],daily_context=q['readiness']['daily_price']['ready_for_use'],
                          ohlc=q.get('input_eligibility',{}).get('ohlc_input_eligible',False) and q['readiness']['daily_price']['ready_for_use'],
                          atr=q['readiness']['atr14']['ready_for_use'],atr14_available=snapshot['technical']['atr14_wilder'] is not None)
    q['freshness']['combined_status']='ready' if q['readiness']['daily_price']['ready_for_use'] else 'not_ready'


def failed_price_quality(error):
    return dict(contract_version="1.2", source_fetch=dict(status="unknown", last_successful_fetch_at=None),
                observation=dict(status="unavailable", issues=[issue("asset_build_failed", fields=["daily_price", "ohlc", "atr"], severity="error", reason=error)]),
                derivation=dict(status="unavailable", missing_dependencies=[]), freshness=dict(status="unknown"),
                usability=dict(daily_context=False, daily_price=False, ohlc=False, atr=False, intraday_quote=False))
