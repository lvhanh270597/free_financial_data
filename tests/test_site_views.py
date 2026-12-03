"""UI projections must preserve reader refusals and native price units."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

from asset_stats.build import ROOT
from asset_stats.site_views import SiteViews, load_markets


NOW = datetime(2026, 12, 3, 13, tzinfo=timezone.utc)


class MarketViews(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        (self.data / 'datasets').mkdir()
        self.cfg = load_markets(ROOT / 'web/markets.json')
        self.stats = dict(build_id='fixture', assets={})

    def save(self, pid, document):
        (self.data / 'datasets' / (pid+'.json')).write_text(json.dumps(document), encoding='utf-8')

    def document(self, pid='vietnam_hpg_prices', field='close_vnd', unit='VND_per_share'):
        return dict(build_id='fixture', dataset=dict(id=pid, fields={field:dict(unit=unit)},
            data_kind='published_level', source_timezone='Asia/Ho_Chi_Minh',
            max_observation_age_days=7, max_fetch_age_days=3, urls=['https://example.com/data']),
            implementation_status='implemented', field_coverage={field:dict(unit=unit)},
            source_fetch=dict(status='ok', last_attempt_status='success', last_successful_fetch_at='2026-12-03T03:00:00+00:00'),
            observations=[dict(period='2026-12-01', fields={field:19800}),
                          dict(period='2026-12-02', fields={field:20050}),
                          dict(period='2026-12-03', fields={field:20250}, is_preliminary=True)])

    def view(self, now=NOW, macro=None):
        return SiteViews(self.data, self.stats, dict(series={}), macro, self.cfg, now=now)

    def test_hpg_uses_previous_native_session_and_vnd_with_provisional_chart_gap(self):
        self.save('vietnam_hpg_prices', self.document())
        v=self.view().hpg(full=True)
        self.assertTrue(v['quote']['ready'])
        self.assertEqual((v['quote']['period'], v['quote']['value']), ('2026-12-02', 20050))
        self.assertEqual(v['points'][-1], ['2026-12-03', None])
        self.assertEqual(v['stats_rows'][0]['mean'], 19925)
        self.assertEqual(v['stats_rows'][0]['count'], 2)

    def test_missing_latest_closed_price_does_not_fall_back_to_old_nonnull(self):
        doc=self.document();doc['observations'][1]['fields']['close_vnd']=None
        self.save('vietnam_hpg_prices', doc)
        q=self.view().hpg()['quote']
        self.assertEqual(q['period'], '2026-12-02')
        self.assertFalse(q['ready']);self.assertIsNone(q['value'])

    def test_wrong_native_unit_refuses_quote_and_chart_instead_of_rescaling_raw_prices(self):
        self.save('vietnam_hpg_prices', self.document(unit='thousand_VND_per_share'))
        v=self.view().hpg(full=True)
        self.assertFalse(v['quote']['ready']);self.assertIsNone(v['quote']['value'])
        self.assertIn('unit_mismatch',v['quote']['reasons'])
        self.assertTrue(all(value is None for _,value in v['points']))

    def test_absent_completed_session_does_not_use_current_day_quote(self):
        doc=self.document();doc['observations']=doc['observations'][-1:]
        doc['observations'][0]['is_preliminary']=False
        self.save('vietnam_hpg_prices',doc)
        self.assertFalse(self.view().hpg()['quote']['ready'])

    def test_source_attempt_failure_and_age_never_become_current_use(self):
        doc=self.document();doc['source_fetch']['last_attempt_status']='error'
        self.save('vietnam_hpg_prices', doc)
        self.assertFalse(self.view().hpg()['quote']['ready'])
        doc['source_fetch']['last_attempt_status']='success';self.save('vietnam_hpg_prices',doc)
        self.assertFalse(self.view(now=NOW+timedelta(days=5)).hpg()['quote']['ready'])

    def test_mixed_build_is_rejected(self):
        doc=self.document();doc['build_id']='other'
        self.save('vietnam_hpg_prices',doc)
        with self.assertRaisesRegex(ValueError,'another build'):
            self.view().hpg()

    def test_driver_display_scaling_preserves_native_values(self):
        pid='vietnam_hpg_issuer_reviewed_quarter';field='net_revenue_ytd_vnd'
        doc=self.document(pid,field,'VND');doc['observations']=[dict(period='2026-09-30',fields={field:1_500_000_000_000})]
        doc['dataset']['max_observation_age_days']=180
        self.save(pid,doc)
        market=next(m for m in self.cfg['markets'] if m['id']=='vietnam')
        card=next(c for c in self.view().drivers(market) if c['label']=='Doanh thu thuần HPG')
        self.assertTrue(card['ready']);self.assertEqual(card['value'],1_500_000_000_000)
        self.assertEqual(card['value']*card['display_multiplier'],1500)
        self.assertEqual(card['display_unit'],'tỷ VND')

    def test_macro_native_code_lookup_and_compound_fetch_age_are_preserved(self):
        item=dict(indicator=dict(unit='percent',max_age_days=14),quality=dict(source_fetch=dict(components={
            'left':dict(last_successful_fetch_at='2026-12-03T03:00:00+00:00'),
            'right':dict(last_successful_fetch_at='2026-12-02T03:00:00+00:00')})))
        (self.data/'macro_skill_inputs.json').write_text(json.dumps(dict(indicators=dict(DFII10=item))),encoding='utf-8')
        with patch('asset_stats.site_views.evaluate',return_value=dict(approved_value=2.88,ready_for_use=True,refusals=[],observation_date='2026-12-01')) as evaluate:
            result=self.view(macro=dict(indicators=dict(us_10y_real_yield=dict(indicator=dict(code='DFII10'))))).macro_card('us_10y_real_yield','Real yield')
        self.assertEqual(evaluate.call_args.args[0],item)
        self.assertEqual(result['value'],2.88)
        self.assertEqual(result['last_successful_fetch_at'],'2026-12-02T03:00:00+00:00')

    def test_unsafe_and_duplicate_config_ids_are_rejected(self):
        cfg=copy.deepcopy(self.cfg);cfg['markets'][1]['assets'].append('gold_world')
        path=self.data/'markets.json';path.write_text(json.dumps(cfg),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'duplicate'):
            load_markets(path)


if __name__ == '__main__':
    unittest.main()
