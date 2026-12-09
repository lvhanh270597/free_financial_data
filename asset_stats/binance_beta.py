"""Validate Binance Spot betas from the pinned upstream collector snapshot."""
import csv
import io
import math
from collections import Counter
from datetime import date, datetime

from .sources import load_json, require

WINDOWS = {"1d": 288, "30d": 30, "90d": 90, "180d": 180, "365d": 365}
STATUS = {"ok", "by_definition", "insufficient_history", "no_price_route",
          "insufficient_coverage", "zero_benchmark_variance"}


def validate_estimate(ticker, status, beta, pairs, expected):
    require(status in STATUS and type(pairs) is int and 0 <= pairs <= expected,
            "Invalid Binance beta window coverage")
    if status == "ok":
        require(type(beta) in (float, int) and math.isfinite(beta) and pairs >= math.ceil(0.9 * expected),
                "Invalid Binance beta estimate")
    elif status == "by_definition":
        require(ticker == "USDT" and beta == 0, "Invalid beta numeraire")
    else:
        require(beta is None, "Unavailable beta must be null")
    if ticker == "BTC" and status == "ok":
        require(abs(beta - 1) <= math.ulp(1.0), "BTC benchmark beta must equal one within floating-point precision")


def load_history(reader, latest):
    path = reader.path("binance_beta/data/beta_history.json")
    if not path.is_file():
        return None
    data = load_json(path)
    require(data.get("schema_version") == 1 and data.get("benchmark") == "BTCUSDT"
            and data.get("cadence") == "1d" and data.get("windows") == list(WINDOWS)
            and data.get("as_of_utc") == latest["as_of_utc"], "Binance beta history and latest cutoff differ")
    days, statuses = data["cutoffs"], data["statuses"]
    require(0 < len(days) <= 365 and days == sorted(set(days)) and days[-1] == latest["as_of_utc"][:10],
            "Invalid Binance beta history cutoffs")
    dates = [date.fromisoformat(day) for day in days]
    require([day.isoformat() for day in dates] == days and (dates[-1] - dates[0]).days < 365,
            "Invalid Binance beta history day or retention")
    require(len(statuses) == len(STATUS) and set(statuses) == STATUS, "Invalid Binance beta history statuses")
    latest_assets = {asset["asset_id"]: asset for asset in latest["assets"]}
    matched = set()
    for asset_id, asset in data["assets"].items():
        for window, points in asset["series"].items():
            require(window in WINDOWS and points, "Invalid Binance beta history window")
            last_index = -1
            for index, beta, pairs, status_id in points:
                require(type(index) is int and last_index < index < len(days)
                        and type(status_id) is int and 0 <= status_id < len(statuses),
                        "Invalid or duplicate Binance beta point")
                last_index = index
                status = statuses[status_id]
                validate_estimate(asset["ticker"], status, beta, pairs, WINDOWS[window])
                if index == len(days) - 1:
                    require(asset_id in latest_assets, "Unexpected asset at latest Binance beta cutoff")
                    current = latest_assets[asset_id]
                    require(current["ticker"] == asset["ticker"] and (beta, pairs, status) == (
                        current[f"beta_{window}"], current[f"valid_pairs_{window}"], current[f"status_{window}"]),
                        "Binance beta history final point differs from latest")
                    matched.add((asset_id, window))
    require(len(matched) == len(latest_assets) * len(WINDOWS), "Missing latest Binance beta history points")
    return data


def load(reader, as_of):
    root = reader.path("binance_beta/data")
    path = root / "beta_latest.json"
    if not path.is_file():
        return None, None
    data = load_json(path)
    require(data.get("schema_version") == 1 and data.get("benchmark") == "BTCUSDT", "Invalid Binance beta schema")
    cutoff = datetime.strptime(data["as_of_utc"], "%Y-%m-%dT00:00:00Z").date()
    require(cutoff <= as_of, "Binance beta cutoff after statistics date")
    assets = data["assets"]
    require(len(assets) == data["active_assets"] and len({a["asset_id"] for a in assets}) == len(assets),
            "Binance beta registry count mismatch")
    counts = {window: Counter() for window in WINDOWS}
    for asset in assets:
        require(asset["as_of_utc"] == data["as_of_utc"], "Mixed Binance beta cutoffs")
        for key, expected in WINDOWS.items():
            status = asset[f"status_{key}"]
            beta = asset[f"beta_{key}"]
            pairs = asset[f"valid_pairs_{key}"]
            require(asset[f"expected_pairs_{key}"] == expected, "Invalid Binance beta window length")
            validate_estimate(asset["ticker"], status, beta, pairs, expected)
            counts[key][status] += 1
    require(counts == data["counts_by_window"], "Binance beta status counts differ")
    table = (root / "beta_latest.csv").read_text(encoding="utf-8")
    csv_rows = list(csv.DictReader(io.StringIO(table)))
    require(len(csv_rows) == len(assets), "Binance beta CSV count differs")
    for row, asset in zip(csv_rows, assets):
        require(all(row[key] == asset[key] for key in ("asset_id", "ticker", "as_of_utc")),
                "Binance beta CSV identity differs")
        for window in WINDOWS:
            for metric in ("beta", "status", "valid_pairs", "expected_pairs"):
                key = f"{metric}_{window}"
                require(row[key] == (str(asset[key]) if asset[key] is not None else ""), "Binance beta CSV value differs")
    data["age_calendar_days"] = (as_of - cutoff).days
    data["stale"] = data["age_calendar_days"] > 1
    return data, table
