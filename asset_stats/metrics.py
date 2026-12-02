"""Descriptive price statistics, observed return risk and daily indicators."""
from __future__ import annotations

import calendar
import math
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import fmean, median, pstdev, stdev, variance
from .sampling import calendar_for, pair_sampling
from .availability import available, trailing_count


def quantile(values, probability):
    """Linear interpolation at (n-1)*p, equivalent to sample quantile type 7."""
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * probability
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def describe(values, current=None):
    n = len(values)
    if not n:
        return dict(count=0, mean=None, median=None, min=None, max=None, sample_std=None,
                    population_std=None, sample_variance=None, p01=None, p05=None, p25=None,
                    p50=None, p75=None, p95=None, p99=None, interquartile_range=None,
                    median_absolute_deviation=None, coefficient_of_variation_pct=None,
                    current_zscore=None, current_percentile_le=None, skewness=None, excess_kurtosis=None)
    avg = fmean(values)
    med = median(values)
    sd = stdev(values) if n > 1 else None
    quantiles = {f"p{int(p * 100):02d}": quantile(values, p) for p in (.01, .05, .25, .50, .75, .95, .99)}
    skew = kurt = None
    if sd and n >= 3:
        skew = n / ((n - 1) * (n - 2)) * math.fsum(((v - avg) / sd) ** 3 for v in values)
    if sd and n >= 4:
        kurt = (n * (n + 1) / ((n - 1) * (n - 2) * (n - 3)) * math.fsum(((v - avg) / sd) ** 4 for v in values)
                - 3 * (n - 1) ** 2 / ((n - 2) * (n - 3)))
    return dict(count=n, mean=avg, median=med, min=min(values), max=max(values), sample_std=sd,
                population_std=pstdev(values), sample_variance=variance(values) if n > 1 else None,
                **quantiles, interquartile_range=quantiles["p75"] - quantiles["p25"],
                median_absolute_deviation=median(abs(v - med) for v in values),
                coefficient_of_variation_pct=sd / abs(avg) * 100 if sd is not None and avg else None,
                current_zscore=(current - avg) / sd if current is not None and sd else None,
                current_percentile_le=sum(v <= current for v in values) / n * 100 if current is not None else None,
                skewness=skew, excess_kurtosis=kurt)


def return_pairs(rows, kind="price", calendar=None):
    pairs = []
    rejected = Counter()
    if kind != "price":
        return [], dict(not_applicable_signed_metric=max(0, len(rows) - 1))
    for previous, current in zip(rows, rows[1:]):
        if not previous["eligible"] or not current["eligible"]:
            rejected["excluded_or_missing_endpoint"] += 1
        elif previous["value"] <= 0 or current["value"] <= 0:
            rejected["nonpositive_endpoint"] += 1
        else:
            ratio = current["value"] / previous["value"]
            pairs.append(dict(previous_date=previous["date"], date=current["date"], simple=ratio - 1,
                              log=math.log(ratio), gap_calendar_days=(current["date"] - previous["date"]).days,
                              sampling=pair_sampling(previous["date"],current["date"],calendar)))
    return pairs, dict(rejected)


def lower_tail_mean(values, probability=.05):
    """Exactly p of equally weighted observations, including a fractional boundary."""
    if not values:
        return None
    ordered = sorted(values)
    mass = len(ordered) * probability
    whole = int(mass)
    fractional = mass - whole
    total = math.fsum(ordered[:whole])
    if fractional:
        total += ordered[whole] * fractional
    return total / mass


def return_risk(rows, annualization, defaults, kind):
    calendar = calendar_for(annualization, defaults.get('return_calendar'))
    pairs, rejected = return_pairs(rows, kind, calendar)
    values = [pair["simple"] * 100 for pair in pairs]
    logs = [pair["log"] for pair in pairs]
    stats = describe(values)
    n = len(values)
    sd = stats["sample_std"]
    down = math.sqrt(fmean(min(value, 0) ** 2 for value in values)) if values else None
    tail_ready = n >= defaults["min_tail_returns"]
    mean = stats["mean"]
    daily = [pair for pair in pairs if pair['sampling']['eligible_for_daily_annualization']]
    annual_ready = n >= 2 and len(daily) == n and not rejected
    unavailable = Counter(pair['sampling']['reason'] for pair in pairs if not pair['sampling']['eligible_for_daily_annualization'])
    interval_checks=[pair_sampling(a['date'],b['date'],calendar) for a,b in zip(rows,rows[1:])]
    status = ("not_applicable_signed_metric" if kind != "price" else "insufficient_returns" if n < 2
              else "sampling_not_eligible_for_daily_annualization" if unavailable else "partial_returns" if rejected else "ok")
    return dict(status=status,
                simple_return_pct=stats, valid_pairs=n, excluded_pairs=rejected,
                max_gap_calendar_days=max((pair["gap_calendar_days"] for pair in pairs), default=None),
                annualization_periods=annualization,
                sampling=dict(calendar=calendar, daily_eligible_pairs=len(daily), ineligible_reasons=dict(unavailable),
                              observed_adjacent_intervals=n, expected_pair_slots=max(0,len(rows)-1),
                              eligible_pair_coverage_pct=len(daily)/max(1,len(rows)-1)*100,
                              missing_expected_sessions=None if any(p['missing_expected_sessions'] is None for p in interval_checks) else sum(p['missing_expected_sessions'] for p in interval_checks),
                              unknown_calendar_intervals=sum(p['missing_expected_sessions'] is None for p in interval_checks),
                              full_calendar_coverage_verified=calendar.get('verification') != 'unverified' and not unavailable and not rejected,
                              annualization_status='eligible' if annual_ready else 'not_eligible',
                              per_pair_details='history/<asset_id>.json: observations[].return_pair'),
                annualized_simple_volatility_pct=sd * math.sqrt(annualization) if annual_ready else None,
                annualized_log_volatility_pct=stdev(logs) * math.sqrt(annualization) * 100 if annual_ready else None,
                historical_arithmetic_mean_annualized_pct=mean * annualization if annual_ready else None,
                historical_sharpe_zero_risk_free=mean / sd * math.sqrt(annualization) if annual_ready and sd else None,
                downside_deviation_zero_target_annualized_pct=down * math.sqrt(annualization) if annual_ready else None,
                historical_sortino_zero_target=mean / down * math.sqrt(annualization) if annual_ready and down else None,
                positive_return_frequency_pct=sum(v > 0 for v in values) / n * 100 if n else None,
                negative_return_frequency_pct=sum(v < 0 for v in values) / n * 100 if n else None,
                unchanged_return_frequency_pct=sum(v == 0 for v in values) / n * 100 if n else None,
                historical_var95_loss_pct=max(0, -quantile(values, .05)) if tail_ready else None,
                historical_es95_loss_pct=max(0, -lower_tail_mean(values)) if tail_ready else None,
                tail_effective_observations=n * .05 if tail_ready else None,
                tail_status="mixed_interval_returns" if tail_ready and unavailable else "partial_returns" if tail_ready and rejected else "ok" if tail_ready else "insufficient_returns",
                availability=dict(annualized_daily_risk=dict(status='available' if annual_ready else 'unavailable',
                    reason=None if annual_ready else 'insufficient_returns' if n<2 else 'sampling_or_coverage_ineligible',
                    samples_required=2,samples_available=len(daily),scope='observed_window_intervals',end_date=rows[-1]['date'].isoformat() if rows else None),
                    tail95=dict(status='available_for_observed_intervals' if tail_ready else 'insufficient_observed_intervals',
                    samples_required=defaults['min_tail_returns'],samples_available=n,sampling='mixed_intervals' if unavailable else 'daily_eligible_intervals')),
                risk_basis="Observed adjacent interval changes; annualized daily metrics require all pairs to pass sampling/coverage; no interpolation or multi-day return splitting")


def drawdowns(rows, kind):
    points = [row for row in rows if row["eligible"]]
    result = dict(max_drawdown_pct=None, current_drawdown_pct=None, max_drawdown_absolute=None,
                  peak_date=None, trough_date=None, recovery_date=None, longest_underwater_calendar_days=None,
                  status="insufficient_data")
    if not points:
        return result
    peak = points[0]["value"]
    absolute = 0.0
    for row in points:
        peak = max(peak, row["value"])
        absolute = max(absolute, peak - row["value"])
    result["max_drawdown_absolute"] = absolute
    if kind != "price" or any(row["value"] <= 0 for row in points):
        result["status"] = "percentage_not_applicable_signed_or_nonpositive_path"
        return result
    peak, peak_date = points[0]["value"], points[0]["date"]
    worst, longest, worst_index, worst_peak, underwater = 0.0, 0, None, peak, False
    for index, row in enumerate(points):
        value, day = row["value"], row["date"]
        if value >= peak:
            if underwater:
                longest = max(longest, (day - peak_date).days)
            peak, peak_date = value, day
            underwater = False
        else:
            underwater = True
            longest = max(longest, (day - peak_date).days)
        dd = (value / peak - 1) * 100
        if dd < worst:
            worst, worst_index, worst_peak = dd, index, peak
            result.update(peak_date=peak_date.isoformat(), trough_date=day.isoformat())
    if worst_index is not None:
        result["recovery_date"] = next((row["date"].isoformat() for row in points[worst_index + 1:] if row["value"] >= worst_peak), None)
    result.update(max_drawdown_pct=worst,
                  current_drawdown_pct=(points[-1]["value"] / peak - 1) * 100 if rows[-1]["eligible"] else None,
                  longest_underwater_calendar_days=longest,
                  status="observed_path_with_exclusions" if len(points) != len(rows) else "ok")
    return result


def ema_sequence(values, period, *, wilder=False, reset_before=()):
    result, seed, previous = [], [], None
    alpha = 1 / period if wilder else 2 / (period + 1)
    for index,value in enumerate(values):
        if index in reset_before:
            seed,previous=[],None
        if value is None:
            seed, previous = [], None
        elif previous is None:
            seed.append(value)
            if len(seed) == period:
                previous = fmean(seed)
        else:
            previous += alpha * (value - previous)
        result.append(previous)
    return result


def technicals(rows, defaults, kind):
    prices = [row["value"] if row["eligible"] else None for row in rows]
    calendar=defaults.get('return_calendar')
    resets={i for i in range(1,len(rows)) if pair_sampling(rows[i-1]['date'],rows[i]['date'],calendar)['reason'] in ('missing_expected_calendar_days','missing_expected_sessions')}
    current = prices[-1]
    segment = []
    for index in range(len(prices)-1,-1,-1):
        value=prices[index]
        if value is None:
            break
        segment.append(value)
        if index in resets:break
    segment.reverse()
    smas = {str(n): fmean(segment[-n:]) if len(segment) >= n else None for n in defaults["sma_periods"]}
    emas = {str(n): ema_sequence(prices, n,reset_before=resets)[-1] for n in defaults["ema_periods"]}
    changes = [None] + [None if a is None or b is None or i in resets else b - a for i,(a,b) in enumerate(zip(prices,prices[1:]),1)]
    gains = ema_sequence([max(v, 0) if v is not None else None for v in changes], 14, wilder=True)
    losses = ema_sequence([max(-v, 0) if v is not None else None for v in changes], 14, wilder=True)
    gain, loss = gains[-1], losses[-1]
    rsi = None
    if gain is not None and loss is not None:
        rsi = 50.0 if gain == loss == 0 else 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
    true_ranges = []
    for index, row in enumerate(rows):
        if not row["ohlc_eligible"] or not row['eligible']:
            true_ranges.append(None)
            continue
        high, low = row["high"], row["low"]
        previous = prices[index - 1] if index and index not in resets else None
        true_ranges.append(max(high - low, abs(high - previous), abs(low - previous)) if previous is not None else high - low)
    atr = ema_sequence(true_ranges, 14, wilder=True,reset_before=resets)[-1]
    fast, slow = ema_sequence(prices, 12,reset_before=resets), ema_sequence(prices, 26,reset_before=resets)
    macd = [a - b if a is not None and b is not None else None for a, b in zip(fast, slow)]
    signal = ema_sequence(macd, 9)[-1]
    band_mid = fmean(segment[-20:]) if len(segment) >= 20 else None
    band_sd = pstdev(segment[-20:]) if len(segment) >= 20 else None
    lower = band_mid - 2 * band_sd if band_sd is not None else None
    upper = band_mid + 2 * band_sd if band_sd is not None else None
    last_year = [row["value"] for row in rows if row["eligible"] and row["date"] >= rows[-1]["date"] - timedelta(days=364)]
    low52, high52 = (min(last_year), max(last_year)) if last_year else (None, None)
    volumes = [row.get("volume") for row in rows[-20:] if row["eligible"] and row.get("volume") is not None]
    latest_volume = rows[-1].get("volume") if rows[-1]["eligible"] else None
    volume_mean = fmean(volumes) if volumes else None
    day = rows[-1]['date'].isoformat()
    count = len(segment)
    reset = any(value is None for value in prices) or bool(resets)
    availability = dict(
        sma={str(n):available(smas[str(n)],n,count,day,latest_valid=current is not None,reset=reset) for n in defaults['sma_periods']},
        ema={str(n):available(emas[str(n)],n,count,day,latest_valid=current is not None,reset=reset) for n in defaults['ema_periods']},
        rsi14_wilder=available(rsi,14,max(0,count-1),day,latest_valid=current is not None,reset=reset,sample_unit='price_changes'),
        atr14_wilder=available(atr,14,min(trailing_count(true_ranges),len(rows)-max(resets) if resets else len(rows)),day,latest_valid=rows[-1]['ohlc_eligible'] and rows[-1]['eligible'],
                               reset=any(v is None for v in true_ranges) or bool(resets),sample_unit='valid_true_ranges'),
        macd_12_26=available(macd[-1],26,count,day,latest_valid=current is not None,reset=reset),
        macd_signal9=available(signal,9,trailing_count(macd),day,latest_valid=current is not None,reset=reset,sample_unit='MACD_observations'),
        bollinger20=available(band_mid,20,count,day,latest_valid=current is not None,reset=reset))
    availability['macd_signal9']['source_observations_required']=34
    def sampling_state(state):
        needed=state.get('source_observations_required',state['samples_required']+1)
        subset=rows[-needed:]
        checks=[pair_sampling(a['date'],b['date'],calendar) for a,b in zip(subset,subset[1:])]
        state['daily_sampling_eligible']=bool(checks) and all(check['eligible_for_daily_annualization'] for check in checks)
        state['sampling_issues']=sorted({check['reason'] for check in checks if not check['eligible_for_daily_annualization']})
    for state in availability.values():
        if 'status' in state:sampling_state(state)
        else:
            for nested in state.values():sampling_state(nested)
    distance = lambda ma: (current / ma - 1) * 100 if current is not None and current > 0 and ma is not None and ma > 0 and kind == "price" else None
    return dict(status="ok" if current is not None else "latest_value_excluded",
                observation_basis="Source daily rows; excluded values reset EMA/RSI; no forward fill",
                observation_date=day, availability=availability,
                sma=smas, ema=emas,
                distance_to_sma_pct={key: distance(value) for key, value in smas.items()},
                distance_to_ema_pct={key: distance(value) for key, value in emas.items()},
                rsi14_wilder=rsi, atr14_wilder=atr, atr14_pct=atr / current * 100 if atr is not None and current and current > 0 else None,
                macd_12_26=macd[-1], macd_signal9=signal,
                macd_histogram=macd[-1] - signal if macd[-1] is not None and signal is not None else None,
                bollinger20=dict(middle=band_mid, lower=lower, upper=upper, population_std=band_sd,
                                 bandwidth_pct=(upper - lower) / band_mid * 100 if band_mid and band_mid > 0 else None,
                                 percent_b=(current - lower) / (upper - lower) * 100 if current is not None and upper is not None and upper > lower else None),
                close_52_week_low=low52, close_52_week_high=high52,
                close_52_week_range_position_pct=(current - low52) / (high52 - low52) * 100 if current is not None and high52 is not None and high52 > low52 else None,
                volume=dict(latest=latest_volume, mean_last20_observations=volume_mean, available_observations=len(volumes),
                            unit='provider_reported_units_unverified',
                            latest_to_mean_ratio=latest_volume / volume_mean if latest_volume is not None and volume_mean else None))


def month_offset(day, months):
    year, month0 = divmod(day.year * 12 + day.month - 1 - months, 12)
    month = month0 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def point_return(rows, target, kind):
    current = rows[-1]
    choices = [i for i, row in enumerate(rows) if row["date"] <= target]
    result = dict(target_date=target.isoformat(), baseline_date=None, baseline_value=None, absolute_change=None, return_pct=None, status="insufficient_history")
    if not choices:
        return result
    index = choices[-1]
    base = rows[index]
    result.update(baseline_date=base["date"].isoformat(), baseline_value=base["value"])
    if (target - base["date"]).days > 7:
        result["status"] = "baseline_more_than_7_days_old"
    elif any(not row["eligible"] for row in rows[index:]):
        result["status"] = "excluded_value_in_path"
    else:
        result["absolute_change"] = current["value"] - base["value"]
        if kind != "price" or any(row["value"] <= 0 for row in rows[index:]):
            result["status"] = "percentage_not_applicable_signed_or_nonpositive_path"
        else:
            result.update(return_pct=(current["value"] / base["value"] - 1) * 100, status="ok")
    return result


def historical_periods(rows, kind, as_of):
    monthly, yearly = [], []
    for mode, result in (("month", monthly), ("year", yearly)):
        groups = defaultdict(list)
        for index, row in enumerate(rows):
            key = row["date"].isoformat()[:7 if mode == "month" else 4]
            groups[key].append(index)
        for label, indices in groups.items():
            first, last = indices[0], indices[-1]
            start_day = date.fromisoformat(label + "-01" if mode == "month" else label + "-01-01")
            end_day = (date(start_day.year, start_day.month, calendar.monthrange(start_day.year, start_day.month)[1])
                       if mode == "month" else date(start_day.year, 12, 31))
            baseline = rows[first - 1] if first else None
            path = rows[first - 1:last + 1] if first else rows[first:last + 1]
            complete = (baseline is not None and (start_day - baseline["date"]).days <= 7 and end_day < as_of
                        and (end_day - rows[last]["date"]).days <= 7)
            value = None
            if baseline and kind == "price" and all(row["eligible"] and row["value"] > 0 for row in path):
                value = (rows[last]["value"] / baseline["value"] - 1) * 100
            result.append(dict(period=label, first_observation=rows[first]["date"].isoformat(), last_observation=rows[last]["date"].isoformat(),
                               baseline_date=baseline["date"].isoformat() if baseline else None,
                               return_pct=value, complete_calendar_period=complete,
                               absolute_change=rows[last]["value"] - baseline["value"] if baseline and rows[last]["eligible"] and baseline["eligible"] else None))
    seasonality = []
    for month in range(1, 13):
        sample = [item["return_pct"] for item in monthly if int(item["period"][5:7]) == month and item["complete_calendar_period"] and item["return_pct"] is not None]
        seasonality.append(dict(month=month, completed_months=len(sample), mean_return_pct=fmean(sample) if sample else None,
                                median_return_pct=median(sample) if sample else None,
                                positive_frequency_pct=sum(v > 0 for v in sample) / len(sample) * 100 if sample else None))
    return dict(monthly=monthly, yearly=yearly, monthly_seasonality=seasonality)


def holding_period_risk(rows, kind, defaults):
    days = [row["date"] for row in rows]
    invalid = [0]
    for row in rows:
        invalid.append(invalid[-1] + (not row["eligible"] or row["value"] <= 0))
    result = {}
    for months in (3, 6, 12):
        sample, skipped = [], 0
        if kind == "price":
            for end, row in enumerate(rows):
                target = month_offset(row["date"], months)
                start = bisect_right(days, target) - 1
                if start < 0:
                    continue
                if (target - days[start]).days > 7 or invalid[end + 1] != invalid[start]:
                    skipped += 1
                    continue
                sample.append((row["value"] / rows[start]["value"] - 1) * 100)
        stats = describe(sample)
        ready = len(sample) >= defaults["min_tail_returns"]
        result[str(months)] = dict(horizon_calendar_months=months, observations=len(sample), excluded_paths=skipped,
                                   status="not_applicable_signed_metric" if kind != "price" else "ok" if ready else "insufficient_history",
                                   return_pct=stats,
                                   historical_loss_frequency_pct=sum(value < 0 for value in sample) / len(sample) * 100 if sample else None,
                                   historical_var95_loss_pct=max(0, -quantile(sample, .05)) if ready else None,
                                   historical_es95_loss_pct=max(0, -lower_tail_mean(sample)) if ready else None,
                                   basis="Overlapping realized holding periods, baseline on/before target within 7 days; not independent samples or future probabilities")
    return result


def window_statistics(rows, annualization, defaults, kind, current, *, label, start, requested_count=None):
    included = [row for row in rows if row["date"] >= start]
    values = [row["value"] for row in included if row["eligible"]]
    complete = len(included) >= requested_count if requested_count is not None else bool(rows and rows[0]["date"] <= start)
    return dict(label=label, requested_start=start.isoformat(), end_date=rows[-1]["date"].isoformat(),
                first_observation=included[0]["date"].isoformat() if included else None,
                last_observation=included[-1]["date"].isoformat() if included else None,
                full_history_available=complete, source_observations=len(included), excluded_observations=len(included) - len(values),
                status=("partial_exclusions" if len(included) != len(values) else "ok") if len(values) >= 2 and complete
                else "partial_history" if values else "no_usable_values",
                price=describe(values, current), returns=return_risk(included, annualization, defaults, kind),
                drawdown=drawdowns(included, kind))


def latest_quote(row):
    result = dict(date=row["date"].isoformat(), value=row["value"], eligible_for_statistics=row["eligible"],
                  status='missing_value' if row['value'] is None else 'eligible' if row['eligible'] else 'excluded',
                  quality_flags=row["flags"], exclusion_reasons=row["exclusion_reasons"],
                  source_timezone=row.get("source_timezone"), source_url=row.get("source_url"), quote_at=row.get("quote_at"))
    for field in ("open", "high", "low", "buy", "sell", "volume"):
        if field in row:
            result[field] = row[field]
    if "component_values" in row:
        result["component_values"] = row["component_values"]
    if "component_observations" in row:
        result["component_observations"] = row["component_observations"]
        result["comparison_cutoff"] = row.get("comparison_cutoff")
    if row.get("buy") is not None and row.get("sell") is not None:
        result["spread"] = row["sell"] - row["buy"]
        result["spread_pct_of_buy"] = result["spread"] / row["buy"] * 100 if row["buy"] > 0 else None
    return result


def asset_statistics(series, defaults, as_of):
    defaults = dict(defaults,return_calendar=calendar_for(series.metadata['annualization_periods'],series.metadata.get('observation_calendar')))
    series.metadata['observation_calendar'] = defaults['return_calendar']
    rows = series.rows
    quoted = [row for row in rows if row["value"] is not None]
    newest = quoted[-1] if quoted else rows[-1]
    # A missing/excluded newest source row remains visible; indicators never backfill it.
    anchor = rows[-1]["date"]
    current = rows[-1]["value"] if rows[-1]["eligible"] else None
    kind, annual = series.metadata["kind"], series.metadata["annualization_periods"]
    valid = [row for row in rows if row["eligible"] and row["value"] is not None]
    latest_valid = valid[-1] if valid else None
    age = (as_of - newest["date"]).days
    flags = Counter(flag for row in rows for flag in row["flags"])
    status = "stale" if age > defaults["max_age_days"] else "latest_excluded" if not rows[-1]["eligible"] else "ok"
    if not valid:
        status = "no_usable_values"
    calendars = {str(n): window_statistics(rows, annual, defaults, kind, current, label=f"{n}_calendar_days",
                                           start=anchor - timedelta(days=n - 1)) for n in defaults["calendar_windows"]}
    observations = {}
    for n in defaults["observation_windows"]:
        subset = rows[-n:]
        observations[str(n)] = window_statistics(subset, annual, defaults, kind, current, label=f"{n}_source_observations",
                                                  start=subset[0]["date"], requested_count=n)
    overall = window_statistics(rows, annual, defaults, kind, current, label="all_history", start=rows[0]["date"])
    years = (rows[-1]["date"] - rows[0]["date"]).days / 365.25
    overall["cagr_pct"] = ((rows[-1]["value"] / rows[0]["value"]) ** (1 / years) - 1) * 100 if (
        kind == "price" and years > 0 and all(row["eligible"] and row["value"] > 0 for row in rows)) else None
    momentum_targets = {"1_week": anchor - timedelta(days=7), "1_month": month_offset(anchor, 1),
                        "3_months": month_offset(anchor, 3), "6_months": month_offset(anchor, 6),
                        "1_year": month_offset(anchor, 12), "3_years": month_offset(anchor, 36),
                        "5_years": month_offset(anchor, 60), "year_to_date": date(anchor.year, 1, 1) - timedelta(days=1)}
    momentum = {key: point_return(rows, target, kind) for key, target in momentum_targets.items()}
    normalized = {}
    if newest is rows[-1] and newest["eligible"]:
        unit = series.metadata["unit"]
        if unit == "pound":
            normalized["price_per_metric_tonne"] = newest["value"] * 1000 / .45359237
            normalized["conversion"] = "1 international avoirdupois pound = 0.45359237 kg"
        if unit in ("troy_ounce", "luong"):
            normalized["price_per_gram"] = newest["value"] / (31.1034768 if unit == "troy_ounce" else 37.5)
        normalized["currency"] = series.metadata["currency"]
    quote = latest_quote(newest)
    latest_index = next(i for i in range(len(rows) - 1, -1, -1) if rows[i] is newest)
    previous = rows[latest_index - 1] if latest_index else None
    comparable = previous is not None and previous["eligible"] and newest["eligible"]
    quote.update(previous_observation_date=previous["date"].isoformat() if previous else None,
                 change_from_previous_observation=newest["value"] - previous["value"] if comparable else None,
                 return_from_previous_observation_pct=(newest["value"] / previous["value"] - 1) * 100
                 if comparable and kind == "price" and newest["value"] > 0 and previous["value"] > 0 else None,
                 return_gap_calendar_days=(newest["date"] - previous["date"]).days if previous else None)
    source_quote = latest_quote(rows[-1])
    source_quote.update(previous_observation_date=rows[-2]["date"].isoformat() if len(rows) > 1 else None,
                        return_from_previous_observation_pct=quote["return_from_previous_observation_pct"] if newest is rows[-1] else None,
                        return_gap_calendar_days=quote["return_gap_calendar_days"] if newest is rows[-1] else None)
    return dict(schema_version=1, asset=series.metadata, as_of_date=as_of.isoformat(), calculated_through=anchor.isoformat(),
                status=status, latest=quote, latest_usable=latest_quote(latest_valid) if latest_valid else None,
                latest_source_observation=source_quote, latest_quoted_observation=dict(quote) if quoted else None,
                retained_previous_observation=dict(reason="latest_source_observation_missing_or_excluded", observation=latest_quote(latest_valid))
                    if latest_valid is not None and latest_valid is not rows[-1] else None,
                latest_scope="legacy_last_nonnull_quote; latest_source_observation is authoritative for current-period use",
                last_source_observation_date=anchor.isoformat(), latest_age_calendar_days=age,
                coverage=dict(first_date=rows[0]["date"].isoformat(), last_date=anchor.isoformat(), source_rows=len(rows),
                              usable_price_rows=len(valid), excluded_rows=len(rows) - len(valid),
                              flagged_rows=sum(bool(row["flags"]) for row in rows), flag_counts=dict(sorted(flags.items())),
                              invalid_ohlc_rows=sum(not row["ohlc_eligible"] for row in rows if row.get("high") is not None or row.get("low") is not None)),
                sources=series.sources, normalized_latest=normalized, all_history=overall,
                calendar_windows=calendars, observation_windows=observations,
                technical=technicals(rows, defaults, kind), momentum=momentum,
                historical_holding_periods=holding_period_risk(rows, kind, defaults),
                historical_periods=historical_periods(rows, kind, as_of))


def pairwise_correlations(series_by_id, defaults, as_of):
    result = []
    ids = sorted(pid for pid, series in series_by_id.items() if series.metadata["kind"] == "price"
                 and not series.metadata["instrument_type"].startswith("derived_"))
    returns = {pid: {(p["previous_date"], p["date"]): p["simple"] for p in return_pairs(series_by_id[pid].rows)[0]} for pid in ids}
    for index, left in enumerate(ids):
        for right in ids[index + 1:]:
            common = returns[left].keys() & returns[right].keys()
            for days in defaults["correlation_calendar_windows"]:
                start = as_of - timedelta(days=days - 1)
                chosen = sorted(key for key in common if start <= key[0] and key[1] <= as_of)
                xs, ys = [returns[left][key] for key in chosen], [returns[right][key] for key in chosen]
                corr = beta = None
                status = "insufficient_pairs"
                if len(xs) >= defaults["min_correlation_pairs"]:
                    xm, ym = fmean(xs), fmean(ys)
                    xx = math.fsum((x - xm) ** 2 for x in xs)
                    yy = math.fsum((y - ym) ** 2 for y in ys)
                    xy = math.fsum((x - xm) * (y - ym) for x, y in zip(xs, ys))
                    if xx > 0 and yy > 0:
                        corr = max(-1.0, min(1.0, xy / math.sqrt(xx * yy)))
                        beta = xy / yy
                        status = "ok"
                    else:
                        status = "zero_variance"
                result.append(dict(left=left, right=right, calendar_days=days, as_of_date=as_of.isoformat(),
                                   pairs=len(chosen), first_return_end=chosen[0][1].isoformat() if chosen else None,
                                   last_return_end=chosen[-1][1].isoformat() if chosen else None,
                                   pearson_correlation=corr, beta_left_on_right=beta, status=status,
                                   alignment="Identical previous_date and date; same date labels, source clocks may differ"))
    return result
