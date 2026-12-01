"""Chart inputs from the same validated observations used for statistics."""
from __future__ import annotations

from .sources import numeric


def chart_series(series_by_id, reader, specs, as_of):
    output = {}
    for pid, item in sorted(series_by_id.items()):
        output[pid] = dict(points=[[row["date"].isoformat(), row["value"] if row["eligible"] else None] for row in item.rows],
                           flagged_dates=[row["date"].isoformat() for row in item.rows if row["flags"]],
                           currency=item.metadata["currency"], unit=item.metadata["unit"])
    comparison = []
    premium = next((spec for spec in specs if spec["id"] == "sjc_premium_mid_pct"), None)
    columns = ("sjc_buy_vnd_per_luong", "sjc_mid_vnd_per_luong", "sjc_sell_vnd_per_luong", "world_vnd_per_luong", "premium_mid_pct")
    if premium and premium["id"] in series_by_id:
        headers, rows = reader.csv(premium["path"])
        if set(columns) | {"comparison_status"} <= set(headers):
            for row in rows:
                if row["date"] > as_of.isoformat():
                    continue
                good = row["comparison_status"] == "ok"
                try:
                    values = [numeric(row[column]) if good else None for column in columns]
                except (ValueError, TypeError):
                    values = [None] * len(columns)
                comparison.append([row["date"], *values])
    return dict(schema_version=1, as_of_date=as_of.isoformat(), series=output,
                gold_comparison=dict(columns=["date", "buy", "mid", "sell", "world_converted", "premium_mid_pct"],
                                     points=sorted(comparison, key=lambda row: row[0]),
                                     alignment="available: international gold and FX completed before the SJC quote cutoff"))
