import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from asset_stats.build import ROOT
from asset_stats.charts import chart_series
from asset_stats.site import build_site, diagonal_data
from asset_stats.sources import Series


class ChartExportTests(unittest.TestCase):
    def test_negative_prices_remain_and_exclusions_are_explicit_gaps(self):
        item = Series(dict(id="wti", currency="USD", unit="barrel"), [
            dict(date=date(2025, 1, 1), value=-37.63, eligible=True, flags=["nonpositive_price"]),
            dict(date=date(2025, 1, 2), value=25, eligible=False, flags=["suspect"]),
            dict(date=date(2025, 1, 3), value=26, eligible=True, flags=[]),
        ], [])
        result = chart_series(dict(wti=item), None, [], date(2025, 1, 3))
        self.assertEqual(result["series"]["wti"]["points"], [["2025-01-01", -37.63], ["2025-01-02", None], ["2025-01-03", 26]])
        self.assertEqual(result["series"]["wti"]["flagged_dates"], ["2025-01-01", "2025-01-02"])

    def test_missing_premium_does_not_break_partial_statistics(self):
        result = chart_series({}, None, [dict(id="sjc_premium_mid_pct", path="missing.csv")], date(2025, 1, 3))
        self.assertEqual(result["gold_comparison"]["points"], [])

    def test_constant_and_insufficient_series_do_not_get_fake_diagonal_correlations(self):
        start = date(2025, 1, 1)
        points = lambda values: [[(start + timedelta(days=i)).isoformat(), v] for i, v in enumerate(values)]
        chart = dict(series=dict(constant=dict(points=points([100] * 35)), variable=dict(points=points(range(100, 135)))))
        corr = [dict(left="constant", right="variable", calendar_days=90)]
        result = {row["id"]: row for row in diagonal_data(chart, corr, date(2025, 2, 5), 30)}
        self.assertIsNone(result["constant"]["value"])
        self.assertEqual(result["variable"]["value"], 1)
        self.assertEqual(result["variable"]["pairs"], 34)
        self.assertTrue(all(row["value"] is None for row in diagonal_data(chart, corr, date(2025, 2, 5), 40)))


class SiteBuildTests(unittest.TestCase):
    def fixture(self, root):
        data = root / "data"
        (data / "assets").mkdir(parents=True)
        snapshot = dict(schema_version=1, as_of_date="2025-01-03", status="ok", asset_count=1,
                        assets=dict(example=dict(asset=dict(id="example", name="</script><img src=x onerror=alert(1)>"), status="ok")))
        (data / "statistics.json").write_text(json.dumps(snapshot), encoding="utf-8")
        (data / "chart_series.json").write_text(json.dumps(dict(schema_version=1, as_of_date="2025-01-03", series={}, gold_comparison=dict(points=[]))), encoding="utf-8")
        (data / "correlations.csv").write_text("left,right,calendar_days,pairs,pearson_correlation,beta_left_on_right\n", encoding="utf-8")
        for filename in ("index.json", "skill_inputs.json"):
            (data / filename).write_text("{}", encoding="utf-8")
        for filename in ("latest.csv", "rolling.csv"):
            (data / filename).write_text("asset_id,value\nexample,10\n", encoding="utf-8")
        (data / "assets/example.json").write_text("{}", encoding="utf-8")
        (data / "private-notes.txt").write_text("not part of the public artifact", encoding="utf-8")
        return data, root / "site"

    def build(self, data, output):
        return build_site(data, output, ROOT / "web", ROOT / "statistics_config.json")

    def test_portable_pages_escape_payload_and_publish_only_selected_downloads(self):
        with tempfile.TemporaryDirectory() as temp:
            data, output = self.fixture(Path(temp))
            result = self.build(data, output)
            self.assertEqual(result["pages"], 13)
            for page in ("index", "gold", "statistics", "correlations", "macro", "binance-beta"):
                text = (output / f"{page}.html").read_text(encoding="utf-8")
                self.assertIn('<html lang="vi">', text)
                self.assertIn('src="assets/routes.js?v=', text)
                self.assertIn('src="assets/loader.js?v=', text)
                self.assertIn('aria-current="page"', text)
                self.assertNotIn("{{", text)
            self.assertTrue((output / ".nojekyll").exists())
            payload = (output / "assets/payloads/index.js").read_text(encoding="utf-8")
            self.assertNotIn("</script>", payload)
            self.assertIn("\\u003c/script\\u003e", payload)
            self.assertFalse((output / "data/private-notes.txt").exists())
            self.assertFalse((output / "reports").exists())
            self.assertTrue((output / "data/assets/example.json").exists())
            routes=json.loads((output / "assets/routes.js").read_text(encoding="utf-8").removeprefix('window.ATLAS_ROUTES=').removesuffix(';\n'))
            self.assertEqual(len(routes['pages']),13)
            self.assertEqual(routes['pages']['binance-beta']['scripts'],['binance-beta.js'])
            self.assertEqual(len(routes['pages']['index']['payloads']),1)
            self.assertEqual(len(routes['assets']['example']['payloads']),2)
            self.assertTrue(routes['assets']['example']['payloads'][1].startswith('assets/payloads/series-example.js?v='))
            self.assertFalse((output/'assets/data.js').exists())
            self.assertNotIn('"macro":',payload)

    def test_determinism_and_failure_status_without_report_timestamps(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data, output = self.fixture(root)
            report = root / "reports/build_report.json"
            report.parent.mkdir()
            report.write_text(json.dumps(dict(status="ok", generated_at="first")), encoding="utf-8")
            self.build(data, output)
            before = {str(path.relative_to(output)): path.read_bytes() for path in output.rglob("*") if path.is_file()}
            report.write_text(json.dumps(dict(status="ok", generated_at="second")), encoding="utf-8")
            self.build(data, output)
            self.assertEqual(before, {str(path.relative_to(output)): path.read_bytes() for path in output.rglob("*") if path.is_file()})
            report.write_text(json.dumps(dict(status="error", generated_at="third")), encoding="utf-8")
            self.build(data, output)
            self.assertIn('"pipeline_status":"error"', (output / "assets/payloads/index.js").read_text(encoding="utf-8"))

    def test_mismatched_chart_date_is_rejected_before_any_site_output(self):
        with tempfile.TemporaryDirectory() as temp:
            data, output = self.fixture(Path(temp))
            chart = json.loads((data / "chart_series.json").read_text(encoding="utf-8"))
            chart["as_of_date"] = "2025-01-02"
            (data / "chart_series.json").write_text(json.dumps(chart), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different as-of"):
                self.build(data, output)
            self.assertFalse(output.exists())

    def test_failed_source_workflow_can_mark_the_published_snapshot_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            data, output = self.fixture(Path(temp))
            build_site(data, output, ROOT / "web", ROOT / "statistics_config.json", "incomplete")
            self.assertIn('"pipeline_status":"incomplete"', (output / "assets/payloads/index.js").read_text(encoding="utf-8"))

    def test_source_and_output_directories_must_not_overlap(self):
        with tempfile.TemporaryDirectory() as temp:
            data, _ = self.fixture(Path(temp))
            with self.assertRaisesRegex(ValueError, "separate"):
                self.build(data, data / "site")
            with self.assertRaisesRegex(ValueError, "separate"):
                build_site(data, ROOT / "web/generated", ROOT / "web", ROOT / "statistics_config.json")

    def test_macro_is_bundled_and_date_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            data, output = self.fixture(Path(temp))
            macro = dict(schema_version=1, as_of_date="2025-01-03", indicators={}, status="ok")
            path = data / "macro.json"
            path.write_text(json.dumps(macro), encoding="utf-8")
            self.build(data, output)
            self.assertTrue((output / "data/macro.json").exists())
            self.assertIn('"macro":', (output / "assets/payloads/macro.js").read_text(encoding="utf-8"))
            macro["as_of_date"] = "2025-01-02"
            path.write_text(json.dumps(macro), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different as-of"):
                self.build(data, output)


if __name__ == "__main__":
    unittest.main()
