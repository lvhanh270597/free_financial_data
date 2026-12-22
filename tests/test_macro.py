import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from asset_stats.macro import build_macro, combine, lag_transform, snapshot
from asset_stats.sources import Reader


class MacroMathTests(unittest.TestCase):
    def test_calendar_lags_do_not_bridge_a_missing_month(self):
        points = [(date(2024, 1, 1), 100), (date(2024, 3, 1), 110), (date(2025, 1, 1), 120)]
        self.assertTrue(all(v is None for _, v in lag_transform(points, 1)))
        self.assertAlmostEqual(lag_transform(points, 12)[-1][1], 20)

    def test_growth_annualization_and_payroll_difference(self):
        points = [(date(2025, 1, 1), 100), (date(2025, 4, 1), 102)]
        self.assertAlmostEqual(lag_transform(points, 3, exponent=4)[-1][1], (1.02 ** 4 - 1) * 100)
        self.assertEqual(lag_transform([(date(2025, 1, 1), 0), (date(2025, 2, 1), -2)], 1, 'difference')[-1][1], -2)
        self.assertIsNone(lag_transform([(date(2025, 1, 1), 0), (date(2025, 2, 1), 2)], 1)[-1][1])

    def test_liquidity_exact_wednesday_alignment_and_unit_conversion(self):
        wed, thu = date(2025, 1, 1), date(2025, 1, 2)
        fed, tga, rrp = [(wed, 7000000)], [(wed, 800000)], [(wed, 200), (thu, 190)]
        result = combine([fed, tga, rrp], lambda a, b, c: a / 1000 - b / 1000 - c, dates={wed})
        self.assertEqual(result, [(wed, 6000)])
        self.assertEqual(combine([fed, tga, [(thu, 190)]], lambda a, b, c: a - b - c, dates={wed}), [(wed, None)])

    def test_negative_yields_basis_points_and_native_monthly_sample_counts(self):
        meta = dict(id='rate', frequency='monthly', unit='percent', max_age_days=90)
        result = snapshot(meta, [(date(2025, 1, 1), -1), (date(2025, 2, 1), -.75), (date(2025, 3, 1), 0)], date(2025, 3, 10), {})
        self.assertEqual(result['latest']['change_basis_points'], 75)
        self.assertEqual(result['calendar_windows']['30']['count'], 2)
        self.assertIsNone(result['technical']['ema']['20'])
        self.assertNotIn('returns', result)
        self.assertEqual(result['status'], 'ok')
        stale = snapshot(meta, [(date(2025, 1, 1), -1)], date(2025, 5, 1), {})
        self.assertIn('stale_observation_period', stale['issues'])

    def test_calendar_windows_end_at_latest_observation_not_build_day(self):
        result = snapshot(dict(frequency='daily', unit='index', max_age_days=14),
                          [(date(2025, 1, 1), 1), (date(2025, 1, 2), 3)], date(2025, 1, 10), {})
        self.assertEqual(result['calendar_windows']['30']['end_date'], '2025-01-02')
        self.assertAlmostEqual(result['all_history']['sample_std'], 2 ** .5)


class MacroIntegrationTests(unittest.TestCase):
    def fixture(self, root, specs):
        folder = root / 'macro_data/data'
        folder.mkdir(parents=True)
        catalog, manifest = [], {}
        for pid, code, unit, frequency, values in specs:
            catalog.append(dict(id=pid, code=code, name=pid, unit=unit, frequency=frequency, max_age_days=90,
                                group='test', seasonal_adjustment='NSA', publisher='Test'))
            content = 'date,value\n' + ''.join(f'{day},{"" if value is None else value}\n' for day, value in values)
            (folder / f'{pid}.csv').write_text(content, encoding='utf-8', newline='')
            manifest[pid] = dict(status='ok', sha256=hashlib.sha256(content.encode()).hexdigest(),
                                 last_successful_fetch_at='2025-02-02T00:00:00+00:00', source_url=f'https://fred.stlouisfed.org/series/{code}')
        (root / 'macro_data/series.json').write_text(json.dumps(dict(version=1, series=catalog)), encoding='utf-8')
        (folder / 'fetch_manifest.json').write_text(json.dumps(dict(schema_version=1, series=manifest)), encoding='utf-8')
        return dict(config='macro_data/series.json', directory='macro_data/data')

    def test_build_routes_by_fred_code_propagates_error_and_verifies_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = self.fixture(root, [('nominal', 'DGS10', 'percent', 'daily', [('2025-02-01', 4.5)]),
                                      ('real', 'DFII10', 'percent', 'daily', [('2025-02-01', 2)])])
            result = build_macro(Reader(root), cfg, date(2025, 2, 2))
            self.assertEqual(result['indicators']['inflation_compensation_10y']['latest']['value'], 2.5)
            # Other requested slopes lack inputs and remain explicit errors, never invented values.
            self.assertEqual(result['indicators']['yield_curve_10y_2y']['status'], 'error')
            (root / 'macro_data/data/real.csv').write_text('date,value\n2025-02-01,999\n', encoding='utf-8')
            result = build_macro(Reader(root), cfg, date(2025, 2, 2))
            self.assertEqual(result['indicators']['real']['status'], 'error')
            self.assertEqual(result['indicators']['inflation_compensation_10y']['status'], 'error')

    def test_synthetic_dxy_formula_and_label_are_not_official_close(self):
        pairs = [('eu','DEXUSEU','USD_per_EUR',1.1), ('jp','DEXJPUS','JPY_per_USD',150),
                 ('gb','DEXUSUK','USD_per_GBP',1.3), ('ca','DEXCAUS','CAD_per_USD',1.4),
                 ('se','DEXSDUS','SEK_per_USD',10.5), ('ch','DEXSZUS','CHF_per_USD',.9)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = self.fixture(root, [(pid, code, unit, 'daily', [('2025-02-01', value)]) for pid, code, unit, value in pairs])
            result = build_macro(Reader(root), cfg, date(2025, 2, 2))['indicators']['synthetic_dxy']
            expected = 50.14348112 * 1.1 ** -.576 * 150 ** .136 * 1.3 ** -.119 * 1.4 ** .091 * 10.5 ** .042 * .9 ** .036
            self.assertAlmostEqual(result['latest']['value'], expected)
            self.assertIn('not official ICE', result['indicator']['formula'])

    def test_old_fetch_is_not_fresh_just_because_observation_period_is_recent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = self.fixture(root, [('test','TEST','index','daily',[('2025-02-06',1)])])
            result = build_macro(Reader(root), cfg, date(2025, 2, 7))['indicators']['test']
            self.assertEqual(result['latest']['age_calendar_days'], 1)
            self.assertIn('source_not_refreshed_in_3_days', result['issues'])

    def test_missing_yoy_baseline_is_a_warning_with_an_explicit_newer_null_period(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = self.fixture(root, [('cpi','CPIAUCSL','index','monthly',
                                      [('2024-01-01',100), ('2024-02-01',None), ('2024-11-01',108), ('2025-01-01',110), ('2025-02-01',111)])])
            result = build_macro(Reader(root), cfg, date(2025, 2, 2))
            yoy = result['indicators']['cpi_yoy_pct']
            self.assertEqual(result['errors'], [])
            self.assertTrue(result['warnings'])
            self.assertEqual(yoy['latest']['date'], '2025-01-01')
            self.assertEqual(yoy['coverage']['last_source_period'], '2025-02-01')
            self.assertIsNone(yoy['coverage']['latest_source_period_value'])
            self.assertIn('latest_input_period_not_computable', yoy['issues'])
            self.assertEqual(yoy['target_period'], '2025-02-01')
            self.assertEqual({key:value for key,value in yoy['missing_dependencies'][0].items() if key not in ('missing_reason','explanation_source_url')},
                             dict(series='CPIAUCSL', series_id='cpi', period='2024-02-01', role='year_ago_denominator', reason='missing_observation'))
            from asset_stats.quality import enrich_macro
            enrich_macro(result)
            self.assertTrue(result['indicators']['cpi']['quality']['usability']['level'])
            self.assertFalse(yoy['quality']['usability']['latest_input_period'])
            self.assertTrue(yoy['quality']['usability']['historical_last_computable'])

    def test_wrong_input_units_fail_derived_calculation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = self.fixture(root, [('nominal','DGS10','basis_points','daily',[('2025-02-01',450)]),
                                      ('real','DFII10','percent','daily',[('2025-02-01',2)])])
            result = build_macro(Reader(root), cfg, date(2025, 2, 2))
            item = result['indicators']['inflation_compensation_10y']
            self.assertEqual(item['status'], 'error')
            self.assertIn('Wrong source unit', item['issues'][0])

    def test_source_failure_keeps_values_but_propagates_error_status(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = self.fixture(root, [('test','TEST','index','daily',[('2025-02-01',1)])])
            path = root / 'macro_data/data/fetch_manifest.json'
            manifest = json.loads(path.read_text())
            manifest['series']['test']['status'] = 'error'
            path.write_text(json.dumps(manifest), encoding='utf-8')
            result = build_macro(Reader(root), cfg, date(2025, 2, 2))
            self.assertTrue(result['errors'])
            self.assertEqual(result['indicators']['test']['latest']['value'], 1)
            self.assertIn('latest_source_fetch_failed', result['indicators']['test']['issues'])
            manifest['series']['test']['status'] = 'retained'
            path.write_text(json.dumps(manifest), encoding='utf-8')
            retained = build_macro(Reader(root), cfg, date(2025, 2, 2))
            self.assertEqual(retained['errors'], [])
            self.assertTrue(retained['warnings'])
            self.assertIn('latest_source_fetch_failed_using_retained', retained['indicators']['test']['issues'])
            expired = build_macro(Reader(root), cfg, date(2025, 2, 6))
            self.assertIn('source_not_refreshed_in_3_days', expired['errors'][0])

    def test_future_fetch_does_not_claim_historical_vintage_availability(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = self.fixture(root, [('test','TEST','index','daily',[('2025-02-01',1)])])
            result = build_macro(Reader(root), cfg, date(2025, 2, 1))
            self.assertEqual(result['indicators']['test']['status'], 'error')
            self.assertIn('historical vintages unavailable', result['indicators']['test']['issues'][0])


if __name__ == '__main__':
    unittest.main()
