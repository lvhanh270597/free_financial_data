import json
import tempfile
import unittest
from pathlib import Path

from asset_stats.binance_beta import WINDOWS, load_history
from asset_stats.sources import Reader


class BinanceBetaHistory(unittest.TestCase):
    def test_history_preserves_null_and_rejects_a_conflicting_latest_point(self):
        latest_day = "2026-12-09T00:00:00Z"
        asset = dict(asset_id="ETH", ticker="ETH")
        series = {}
        for window, pairs in WINDOWS.items():
            asset[f"beta_{window}"] = 1.2
            asset[f"status_{window}"] = "ok"
            asset[f"valid_pairs_{window}"] = pairs
            series[window] = [[2, 1.2, pairs, 0]]
        series["30d"] = [[0, 1.4, 30, 0], [1, None, 19, 4], *series["30d"]]
        latest = dict(as_of_utc=latest_day, assets=[asset])
        history = dict(schema_version=1, benchmark="BTCUSDT", as_of_utc=latest_day, cadence="1d",
                       windows=list(WINDOWS), cutoffs=["2026-12-06", "2026-12-07", "2026-12-09"],
                       statuses=["ok", "by_definition", "insufficient_history", "no_price_route",
                                 "insufficient_coverage", "zero_benchmark_variance"],
                       assets={"ETH": {"ticker": "ETH", "series": series}})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "binance_beta/data/beta_history.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(history), encoding="utf-8")
            data = load_history(Reader(root), latest)
            self.assertEqual([v for _, v, _, _ in data["assets"]["ETH"]["series"]["30d"]], [1.4, None, 1.2])
            history["assets"]["ETH"]["series"]["30d"][-1][1] = 1.3
            path.write_text(json.dumps(history), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "final point differs"):
                load_history(Reader(root), latest)
