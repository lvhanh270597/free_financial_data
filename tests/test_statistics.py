import copy
import csv
import hashlib
import json
import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from asset_stats import metrics as m
from asset_stats.build import ROOT, clean, main
from asset_stats.sources import Reader, Series, build_specs, derive_series, load_config, read_series

BASE = load_config(ROOT / "statistics_config.json")
DEFAULTS = BASE["defaults"]


def rows(values, start=date(2025, 1, 1)):
    return [dict(date=start + timedelta(days=i), value=float(value), eligible=True, flags=[], exclusion_reasons=[],
                 ohlc_eligible=True, open=float(value), high=float(value) + 2, low=float(value) - 2,
                 source_timezone="UTC", source_url="https://example.invalid/prices", quote_at=None)
            for i, value in enumerate(values)]


def series(values, pid="test", start=date(2025, 1, 1), kind="price"):
    metadata = dict(id=pid, name=pid, symbol=pid.upper(), instrument_type="test_price", kind=kind,
                    currency="USD", unit="troy_ounce", annualization_periods=252, price_basis="source_field")
    return Series(metadata, rows(values, start), [])


def spec(pid="test", path="quotes.csv"):
    return dict(id=pid, name=pid, path=path, symbol=pid.upper(), instrument_type="test_price", kind="price",
                currency="USD", unit="item", annualization_periods=252, source_timezone="UTC", fields=dict(price="close"))


def write_csv(path, observations):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("date,close,quality_flags\n" + "".join(f"{day},{value},{flag}\n" for day, value, flag in observations), encoding="utf-8")


class DescriptiveTests(unittest.TestCase):
    def test_sample_std_quantiles_rank_and_population_std(self):
        stats = m.describe([1, 2, 3], current=2)
        self.assertEqual(stats["mean"], 2)
        self.assertEqual(stats["median"], 2)
        self.assertEqual(stats["sample_std"], 1)
        self.assertAlmostEqual(stats["population_std"], math.sqrt(2 / 3))
        self.assertAlmostEqual(stats["p05"], 1.1)
        self.assertEqual(stats["current_zscore"], 0)
        self.assertAlmostEqual(stats["current_percentile_le"], 200 / 3)

    def test_constant_and_small_samples_remain_json_safe(self):
        for values in ([], [10], [10, 10, 10]):
            stats = m.describe(values, current=10)
            json.dumps(clean(stats), allow_nan=False)
            self.assertIsNone(stats["current_zscore"])
            self.assertIsNone(stats["excess_kurtosis"])
        self.assertEqual(m.describe([10, 10])["sample_std"], 0)

    def test_large_currency_values_do_not_lose_small_variance(self):
        self.assertEqual(m.describe([100_000_001, 100_000_002, 100_000_003])["sample_std"], 1)

    def test_exact_five_percent_tail_uses_fractional_mass(self):
        sample = [-10, -5] + [1] * 28
        self.assertAlmostEqual(m.lower_tail_mean(sample), (-10 - 2.5) / 1.5)
        self.assertEqual(m.lower_tail_mean([2] * 30), 2)


class ReturnRiskTests(unittest.TestCase):
    def test_adjacent_returns_and_annualization_are_in_percent(self):
        data = rows([100, 110, 99])
        verified=dict(id='explicit_sessions',verification='verified',coverage_start='2025-01-01',coverage_end='2025-01-03',
            sessions=[row['date'].isoformat() for row in data])
        risk = m.return_risk(data, 252, dict(DEFAULTS,return_calendar=verified), "price")
        self.assertAlmostEqual(risk["simple_return_pct"]["mean"], 0)
        self.assertAlmostEqual(risk["simple_return_pct"]["sample_std"], math.sqrt(200))
        self.assertAlmostEqual(risk["annualized_simple_volatility_pct"], math.sqrt(200 * 252))
        self.assertEqual(risk["valid_pairs"], 2)
        self.assertEqual(risk["positive_return_frequency_pct"], 50)
        self.assertIsNone(risk["historical_var95_loss_pct"])

    def test_exclusions_are_never_bridged(self):
        data = rows([100, 120, 80, 88])
        data[1]["eligible"] = False
        pairs, rejected = m.return_pairs(data)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["previous_date"], date(2025, 1, 3))
        self.assertAlmostEqual(pairs[0]["simple"], .1)
        self.assertEqual(rejected["excluded_or_missing_endpoint"], 2)

    def test_wti_negative_price_does_not_create_percentage_returns(self):
        data = rows([17.73, -37.63, 10, 11])
        pairs, rejected = m.return_pairs(data)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(rejected["nonpositive_endpoint"], 2)
        self.assertAlmostEqual(pairs[0]["simple"], .1)
        dd = m.drawdowns(data, "price")
        self.assertIsNone(dd["max_drawdown_pct"])
        self.assertAlmostEqual(dd["max_drawdown_absolute"], 55.36)
        self.assertEqual(m.describe([row["value"] for row in data])["min"], -37.63)

    def test_signed_spreads_have_level_statistics_and_absolute_risk(self):
        data = rows([2, -1, 3])
        risk = m.return_risk(data, 252, DEFAULTS, "signed_metric")
        self.assertEqual(risk["status"], "not_applicable_signed_metric")
        self.assertEqual(risk["valid_pairs"], 0)
        self.assertIsNone(m.drawdowns(data, "signed_metric")["max_drawdown_pct"])
        self.assertEqual(m.drawdowns(data, "signed_metric")["max_drawdown_absolute"], 3)

    def test_drawdown_peak_trough_recovery_and_duration(self):
        dd = m.drawdowns(rows([100, 120, 90, 110, 121]), "price")
        self.assertEqual(dd["max_drawdown_pct"], -25)
        self.assertEqual(dd["peak_date"], "2025-01-02")
        self.assertEqual(dd["trough_date"], "2025-01-03")
        self.assertEqual(dd["recovery_date"], "2025-01-05")
        self.assertEqual(dd["longest_underwater_calendar_days"], 3)
        self.assertEqual(dd["current_drawdown_pct"], 0)
        self.assertEqual(m.drawdowns(rows([1, 2, 3, 4]), "price")["longest_underwater_calendar_days"], 0)

    def test_tail_risk_is_loss_clamped_and_deterministic(self):
        data = rows([100 * 1.01 ** i for i in range(40)])
        risk = m.return_risk(data, 365, DEFAULTS, "price")
        self.assertEqual(risk["historical_var95_loss_pct"], 0)
        self.assertEqual(risk["historical_es95_loss_pct"], 0)
        self.assertEqual(risk["tail_effective_observations"], 39 * .05)


class IndicatorTests(unittest.TestCase):
    def test_ema_seed_wilder_smoothing_and_reset(self):
        self.assertEqual(m.ema_sequence([1, 2, 3, 4], 3), [None, None, 2, 3])
        self.assertAlmostEqual(m.ema_sequence([1, 2, 3, 4], 3, wilder=True)[-1], 8 / 3)
        self.assertEqual(m.ema_sequence([1, 2, 3, None, 4, 5, 6], 3)[-1], 5)

    def test_rsi_up_down_and_flat(self):
        for values, expected in ((list(range(1, 41)), 100), (list(range(40, 0, -1)), 0), ([20] * 40, 50)):
            with self.subTest(expected=expected):
                self.assertEqual(m.technicals(rows(values), DEFAULTS, "price")["rsi14_wilder"], expected)

    def test_atr_true_range_and_wilder_recurrence(self):
        data = rows([10] * 30)
        self.assertEqual(m.technicals(data, DEFAULTS, "price")["atr14_wilder"], 4)
        data[-1]["high"], data[-1]["low"] = 20, 9
        self.assertEqual(m.technicals(data, DEFAULTS, "price")["atr14_wilder"], 4.5)
        data[-1]["ohlc_eligible"] = False
        self.assertIsNone(m.technicals(data, DEFAULTS, "price")["atr14_wilder"])

    def test_bollinger_population_std_and_sma200_warmup(self):
        data = rows(list(range(1, 21)))
        tech = m.technicals(data, DEFAULTS, "price")
        self.assertEqual(tech["bollinger20"]["middle"], 10.5)
        self.assertAlmostEqual(tech["bollinger20"]["population_std"], math.sqrt(33.25))
        self.assertIsNone(tech["sma"]["200"])
        self.assertIsNone(tech["ema"]["50"])

    def test_excluded_latest_value_is_not_backfilled_into_indicators(self):
        data = rows(list(range(1, 250)))
        data[-1]["eligible"] = False
        tech = m.technicals(data, DEFAULTS, "price")
        self.assertEqual(tech["status"], "latest_value_excluded")
        self.assertTrue(all(value is None for value in tech["ema"].values()))
        self.assertTrue(all(value is None for value in tech["sma"].values()))
        self.assertIsNone(tech["rsi14_wilder"])


class WindowAndHorizonTests(unittest.TestCase):
    def test_thirty_calendar_days_and_thirty_observations_differ(self):
        item = series(range(100, 169))
        item.rows = [row for row in item.rows if row["date"].weekday() < 5]
        stats = m.asset_statistics(item, DEFAULTS, date(2025, 3, 10))
        calendar_window = stats["calendar_windows"]["30"]
        observation_window = stats["observation_windows"]["30"]
        self.assertEqual(calendar_window["requested_start"], "2025-02-09")
        self.assertEqual(calendar_window["source_observations"], 21)
        self.assertEqual(observation_window["source_observations"], 30)
        self.assertFalse(stats["calendar_windows"]["365"]["full_history_available"])

    def test_calendar_month_shift_handles_leap_year_and_month_end(self):
        self.assertEqual(m.month_offset(date(2024, 3, 31), 1), date(2024, 2, 29))
        self.assertEqual(m.month_offset(date(2025, 3, 31), 1), date(2025, 2, 28))
        self.assertEqual(m.month_offset(date(2024, 2, 29), 12), date(2023, 2, 28))

    def test_momentum_rejects_an_invalid_value_inside_holding_path(self):
        data = rows([100, 101, 90, 105])
        data[1]["eligible"] = False
        result = m.point_return(data, date(2025, 1, 1), "price")
        self.assertEqual(result["status"], "excluded_value_in_path")
        self.assertIsNone(result["return_pct"])

    def test_holding_period_distribution_is_realized_not_daily_annualized(self):
        data = rows([100 * 1.001 ** i for i in range(500)])
        risk = m.holding_period_risk(data, "price", DEFAULTS)
        self.assertEqual(set(risk), {"3", "6", "12"})
        self.assertGreater(risk["3"]["observations"], risk["12"]["observations"])
        self.assertEqual(risk["12"]["historical_loss_frequency_pct"], 0)
        self.assertGreater(risk["12"]["return_pct"]["mean"], 40)
        data[300]["value"] = -1
        changed = m.holding_period_risk(data, "price", DEFAULTS)
        self.assertGreater(changed["12"]["excluded_paths"], 0)

    def test_seasonality_uses_only_complete_calendar_months(self):
        data = rows([100 + i for i in range(100)], start=date(2025, 1, 15))
        result = m.historical_periods(data, "price", date(2025, 4, 25))
        self.assertFalse(result["monthly"][0]["complete_calendar_period"])
        self.assertFalse(result["monthly"][-1]["complete_calendar_period"])
        self.assertEqual(result["monthly_seasonality"][1]["completed_months"], 1)
        self.assertEqual(result["monthly_seasonality"][0]["completed_months"], 0)


class SourceTests(unittest.TestCase):
    def test_config_rejects_typos_duplicate_ids_and_unsafe_repository(self):
        for mutate in (
            lambda cfg: cfg["defaults"].update(rolling_dayz=[30]),
            lambda cfg: cfg["series"].append(copy.deepcopy(cfg["series"][0])),
            lambda cfg: cfg["upstream"].update(repository="owner/repo\ninjected=value"),
            lambda cfg: cfg["series"][0].update(id="../outside"),
            lambda cfg: cfg["defaults"].update(calendar_windows=[30, 30]),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                cfg = copy.deepcopy(BASE)
                mutate(cfg)
                path = Path(tmp) / "config.json"
                path.write_text(json.dumps(cfg), encoding="utf-8")
                with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                    load_config(path)

    def test_future_rows_are_filtered_and_duplicate_dates_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_csv(root / "quotes.csv", [("2025-01-01", 100, ""), ("2025-01-03", 999999, "")])
            item = read_series(spec(), Reader(root), DEFAULTS, date(2025, 1, 2))
            self.assertEqual(len(item.rows), 1)
            self.assertEqual(item.rows[-1]["value"], 100)
            write_csv(root / "quotes.csv", [("2025-01-01", 100, ""), ("2025-01-01", 101, "")])
            with self.assertRaisesRegex(ValueError, "duplicate date"):
                read_series(spec(), Reader(root), DEFAULTS, date(2025, 1, 2))

    def test_suspect_latest_fx_is_retained_but_not_used_for_statistics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_csv(root / "quotes.csv", [("2025-01-01", 25000, ""), ("2025-01-02", 25, "suspect_close_scale_or_jump_over_20pct")])
            item = read_series(spec(), Reader(root), DEFAULTS, date(2025, 1, 2))
            stats = m.asset_statistics(item, DEFAULTS, date(2025, 1, 2))
            self.assertEqual(stats["latest"]["value"], 25)
            self.assertFalse(stats["latest"]["eligible_for_statistics"])
            self.assertEqual(stats["latest_usable"]["value"], 25000)
            self.assertEqual(stats["all_history"]["price"]["mean"], 25000)
            self.assertEqual(stats["status"], "latest_excluded")

    def test_input_manifest_hash_and_path_containment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_csv(root / "quotes.csv", [("2025-01-01", 100, "")])
            reader = Reader(root)
            reader.csv("quotes.csv")
            self.assertEqual(reader.manifest["quotes.csv"]["sha256"], hashlib.sha256((root / "quotes.csv").read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "leaves input"):
                reader.path("../outside.csv")

    def test_source_timezone_must_match_configured_benchmark(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'quotes.csv').write_text('date,close,source_timezone\n2025-01-01,100,Asia/Ho_Chi_Minh\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'timezone differs'):
                read_series(spec(), Reader(root), DEFAULTS, date(2025, 1, 2))

    def test_inverted_brent_ohlc_excludes_atr_not_valid_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "quotes.csv").write_text("date,close,high,low,quality_flags\n2025-01-01,80.12,79.82,80.12,low_above_high\n", encoding="utf-8")
            item_spec = spec()
            item_spec["fields"].update(high="high", low="low")
            item = read_series(item_spec, Reader(root), DEFAULTS, date(2025, 1, 1))
            self.assertTrue(item.rows[0]["eligible"])
            self.assertFalse(item.rows[0]["ohlc_eligible"])
            self.assertEqual(item.rows[0]["value"], 80.12)

    def test_required_premium_comparison_status_is_respected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "quotes.csv").write_text("date,close,comparison_status\n2025-01-01,10,ok\n2025-01-02,20,suspect_fx\n", encoding="utf-8")
            item_spec = spec()
            item_spec["required_values"] = dict(comparison_status="ok")
            item = read_series(item_spec, Reader(root), DEFAULTS, date(2025, 1, 2))
            self.assertTrue(item.rows[0]["eligible"])
            self.assertFalse(item.rows[1]["eligible"])

    def test_new_upstream_product_is_discovered_and_identity_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            product = dict(id="new_coin", name="New coin", symbol="NEW-USD", instrument_type="custom_crypto_label",
                           currency="USD", unit="NEW", source=dict(provider="yahoo", instrument_type="CRYPTOCURRENCY"))
            path = root / "market_data/products.json"
            path.parent.mkdir()
            path.write_text(json.dumps(dict(version=1, products=[product])), encoding="utf-8")
            cfg = copy.deepcopy(BASE)
            cfg["series"], cfg["derived_series"] = [], []
            reader = Reader(root)
            specs = build_specs(cfg, reader)
            self.assertEqual(specs[0]["id"], "new_coin")
            self.assertEqual(specs[0]["annualization_periods"], 365)
            data = root / "market_data/data/new_coin_daily.csv"
            data.parent.mkdir()
            data.write_text("date,product_id,symbol,instrument_type,currency,unit,provider,open,high,low,close,volume,buy,sell\n"
                            "2025-01-01,new_coin,WRONG,custom_crypto_label,USD,NEW,yahoo,1,2,1,2,1,,\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "symbol differs"):
                read_series(specs[0], reader, DEFAULTS, date(2025, 1, 1))


class CrossAssetTests(unittest.TestCase):
    def test_ratios_intersect_dates_without_forward_fill_and_validate_units(self):
        left, right = series([100, 110, 120], "gold"), series([10, 12], "silver", date(2025, 1, 2))
        descriptor = dict(id="gold_silver_ratio", name="GSR", left="gold", right="silver", operation="ratio", kind="price",
                          currency="ratio", unit="ounces", annualization_periods=252)
        result = derive_series(descriptor, dict(gold=left, silver=right))
        self.assertEqual([row["date"] for row in result.rows], [date(2025, 1, 2), date(2025, 1, 3)])
        self.assertEqual([row["value"] for row in result.rows], [11, 10])
        right.metadata["unit"] = "gram"
        with self.assertRaisesRegex(ValueError, "troy ounce"):
            derive_series(descriptor, dict(gold=left, silver=right))

    def test_correlation_matches_return_intervals_not_only_end_dates(self):
        left, right = series([100, 110, 99, 109, 103], "left"), series([100, 110, 99, 109, 103], "right")
        right.rows.pop(1)
        cfg = DEFAULTS | dict(min_correlation_pairs=2, correlation_calendar_windows=[30])
        result = m.pairwise_correlations(dict(left=left, right=right), cfg, date(2025, 1, 5))[0]
        self.assertEqual(result["pairs"], 2)
        self.assertAlmostEqual(result["pearson_correlation"], 1)
        self.assertAlmostEqual(result["beta_left_on_right"], 1)
        self.assertEqual(result["first_return_end"], "2025-01-04")

    def test_insufficient_overlap_and_constant_returns_produce_null_correlation(self):
        left, right = series([100] * 5, "left"), series([100] * 5, "right")
        result = m.pairwise_correlations(dict(left=left, right=right), DEFAULTS, date(2025, 1, 5))[0]
        self.assertIsNone(result["pearson_correlation"])
        self.assertEqual(result["status"], "insufficient_pairs")
        cfg = DEFAULTS | dict(min_correlation_pairs=2)
        result = m.pairwise_correlations(dict(left=left, right=right), cfg, date(2025, 1, 5))[0]
        self.assertEqual(result["status"], "zero_variance")


class BuildTests(unittest.TestCase):
    def test_missing_specialist_manifest_preserves_independent_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            args,source,output=self.fixture(Path(tmp))
            (source/'research_data').mkdir()
            (source/'research_data/catalog.json').write_text(json.dumps({'version':1,'datasets':[]}),encoding='utf-8')
            self.assertEqual(main(args),1)
            stats=json.loads((output/'statistics.json').read_text(encoding='utf-8'))
            self.assertEqual(stats['assets']['good']['latest_source_observation']['value'],110)
            health=json.loads((output/'health.json').read_text(encoding='utf-8'))
            self.assertEqual(health['research']['verification_failures'][0]['id'],'research_manifest')

    def fixture(self, root, include_bad=False):
        cfg = copy.deepcopy(BASE)
        cfg["series"] = [spec("good", "good.csv")]
        cfg["derived_series"] = []
        cfg["market_data"]["enabled"] = False
        cfg["macro_data"]["enabled"] = False
        if include_bad:
            cfg["series"].append(spec("bad", "missing.csv"))
        config_path = root / "config.json"
        config_path.write_text(json.dumps(cfg), encoding="utf-8")
        source = root / "source"
        source.mkdir()
        write_csv(source / "good.csv", [("2025-01-08", 100, ""), ("2025-01-09", 110, "")])
        output = root / "data"
        args = ["--config", str(config_path), "--source-dir", str(source), "--output-dir", str(output), "--as-of", "2025-01-10"]
        return args, source, output

    def test_build_repeatability_and_source_correction_changes_hash_and_statistics(self):
        with tempfile.TemporaryDirectory() as tmp:
            args, source, output = self.fixture(Path(tmp))
            self.assertEqual(main(args), 0)
            before = json.loads((output / "statistics.json").read_text(encoding="utf-8"))
            self.assertEqual(main(args), 0)
            after = json.loads((output / "statistics.json").read_text(encoding="utf-8"))
            def comparable(value):
                if isinstance(value, dict):
                    return {key: comparable(item) for key, item in value.items() if key not in ("build_id", "generated_at_utc")}
                if isinstance(value, list):
                    return [comparable(item) for item in value]
                return value
            self.assertNotEqual(before["build_id"], after["build_id"])
            self.assertEqual(comparable(before), comparable(after))
            write_csv(source / "good.csv", [("2025-01-08", 100, ""), ("2025-01-09", 120, "")])
            self.assertEqual(main(args), 0)
            stats = json.loads((output / "assets/good.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["latest"]["value"], 120)
            self.assertEqual(stats["all_history"]["price"]["mean"], 110)
            corrected = json.loads((output / "source_manifest.json").read_text(encoding="utf-8"))
            self.assertNotEqual(before["inputs"][0]["sha256"], corrected["inputs"][0]["sha256"])

    def test_missing_asset_does_not_block_good_asset_or_hide_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            args, _, output = self.fixture(Path(tmp), include_bad=True)
            self.assertEqual(main(args), 1)
            index = json.loads((output / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["status"], "incomplete")
            self.assertEqual({item["id"]: item["status"] for item in index["assets"]}, dict(good="ok", bad="error"))
            stats = json.loads((output / "assets/good.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["latest"]["value"], 110)
            bad = json.loads((output / "assets/bad.json").read_text(encoding="utf-8"))
            self.assertFalse(bad["quality"]["usability"]["daily_price"])
            self.assertEqual(bad["quality"]["observation"]["issues"][0]["code"], "asset_build_failed")
            with (output / "latest.csv").open(encoding="utf-8", newline="") as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 2)

    def test_stale_source_is_visible_and_returns_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            args, source, output = self.fixture(Path(tmp))
            write_csv(source / "good.csv", [("2025-01-01", 100, "")])
            self.assertEqual(main(args), 1)
            stats = json.loads((output / "assets/good.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["status"], "stale")
            self.assertEqual(stats["latest_age_calendar_days"], 9)

    def test_validation_reads_no_source_and_writes_no_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "data"
            self.assertEqual(main(["--validate", "--source-dir", str(Path(tmp) / "missing"), "--output-dir", str(output)]), 0)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
