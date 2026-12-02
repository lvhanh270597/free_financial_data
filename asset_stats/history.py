"""Per-asset native daily history, including invalid values and explicit eligibility."""
from .quality import bar_timing, issue
from .metrics import return_pairs
from .sampling import calendar_for


def export_history(series, snapshots, output, context):
    from .build import atomic_text, clean
    from .publication import encode
    entries = []
    for pid, item in sorted(series.items()):
        snapshot = snapshots[pid]
        rows = []
        pairs,_ = return_pairs(item.rows,item.metadata['kind'],calendar_for(item.metadata['annualization_periods'],item.metadata.get('observation_calendar')))
        pairs_by_date = {p['date']:dict(previous_date=p['previous_date'].isoformat(), simple_return_pct=p['simple']*100, **p['sampling']) for p in pairs}
        for index,row in enumerate(item.rows):
            times = bar_timing(row)
            rows.append(dict(date=row["date"].isoformat(), **{key: times[key] for key in (
                             "session_date", "source_timezone", "bar_start_utc", "bar_end_utc", "quote_at", "is_closed")},
                             close=row["value"], **{key: row.get(key) for key in ("open", "high", "low", "volume", "buy", "sell")},
                             source_url=row.get("source_url"), quality_flags=row["flags"],
                             eligible_for_statistics=row["eligible"], ohlc_eligible=row.get("ohlc_eligible", False),
                             exclusion_reasons=row["exclusion_reasons"],
                             component_values=row.get("component_values")))
            rows[-1]['return_pair'] = pairs_by_date.get(row['date'])
            if index and rows[-1]['return_pair'] is None:
                previous=item.rows[index-1]
                reason='not_applicable_signed_metric' if item.metadata['kind']!='price' else 'excluded_or_missing_endpoint' if not row['eligible'] or not previous['eligible'] else 'nonpositive_endpoint'
                rows[-1]['return_pair']=dict(previous_date=previous['date'].isoformat(),simple_return_pct=None,
                    eligible_for_daily_annualization=False,reason=reason,gap_calendar_days=(row['date']-previous['date']).days)
            if row.get('source_time_evidence'):
                rows[-1]['source_time_evidence']=row['source_time_evidence']
            if "component_observations" in row:
                rows[-1].update(component_observations=row["component_observations"], comparison_cutoff=row.get("comparison_cutoff"))
        flags = sorted({flag for row in item.rows for flag in row["flags"]})
        relative = f"history/{pid}.json"
        document = dict(**context, asset=item.metadata, status=snapshot["status"], sources=item.sources,
                        source_fetch=snapshot.get("quality", {}).get("source_fetch"),
                        time_defaults={key: value for key, value in bar_timing(item.rows[-1]).items()
                                       if key not in ("session_date", "source_timezone", "bar_start_utc", "bar_end_utc", "quote_at", "is_closed", "observation_period", "last_successful_fetch_at")},
                        time_defaults_scope="Applies to every observation unless explicitly overridden; dataset fetch evidence is separate from observation/release time",
                        quote_time_policy="Source timestamps only; unknown bar boundaries, first-seen and release times are null",
                        row_eligibility_policy="Daily eligibility is independent of OHLC; field impacts are in issue_catalog. Carried quotes are daily context only, never a fresh intraday quote.",
                        issue_catalog={flag: issue(flag) for flag in flags}, observations=rows)
        atomic_text(output / relative, encode(clean(document)))
        entries.append(dict(id=pid, path=relative, observations=len(rows), benchmark=item.metadata.get("benchmark"), status=snapshot["status"]))
    entries += [dict(id=pid, path=None, status=item["status"], error=item.get("error")) for pid, item in sorted(snapshots.items()) if pid not in series]
    atomic_text(output / "history/index.json", encode(dict(**context, assets=entries)))
