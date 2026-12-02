"""Regression fixtures from the 2026-12-02 consumer handoff."""
import hashlib
import copy
import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, timedelta
from pathlib import Path

from asset_stats.build import ROOT, skill_inputs,main
from asset_stats.metrics import asset_statistics, return_risk, technicals
from asset_stats.macro import build_macro
from asset_stats.quality import enrich_price
from asset_stats.sources import Reader, Series, load_config

DEFAULTS = load_config(ROOT / 'statistics_config.json')['defaults']


class SchemaTimezoneTests(unittest.TestCase):
    def test_legacy_vietnam_timezone_identity_uses_canonical_tzdb_lookup(self):
        from asset_stats.validation import validate_document
        value=dict(schema_version=1,schema_revision='1.2',as_of_date='2026-12-02',
                   generated_at_utc='2026-12-02T00:00:00+00:00',as_of_timezone='Asia/Saigon')
        with patch('asset_stats.validation.ZoneInfo') as lookup:
            validate_document(value,'current.json')
        lookup.assert_called_once_with('Asia/Ho_Chi_Minh')
        self.assertEqual(value['as_of_timezone'],'Asia/Saigon')


def rows(values, start=date(2026, 11, 1), step=1):
    return [dict(date=start + timedelta(days=i*step), value=value, eligible=value is not None, flags=[],
                 exclusion_reasons=[] if value is not None else ['missing_price'], ohlc_eligible=value is not None,
                 open=value, high=value+2 if value is not None else None, low=value-2 if value is not None else None,
                 source_timezone='UTC', source_url='https://example.invalid', quote_at=None) for i,value in enumerate(values)]


def price_item(data):
    return Series(dict(id='example', name='Example', symbol='TEST', kind='price', instrument_type='test_price',
                       currency='USD', unit='item', annualization_periods=365, price_basis='source_field'), data, [])


def macro_fixture(root, records, as_of, frequency='monthly', code='CPIAUCSL'):
    folder=root/'macro_data/data'
    folder.mkdir(parents=True)
    spec=dict(id='cpi',code=code,name='CPI',frequency=frequency,unit='index',max_age_days=180,group='inflation',publisher='BLS',seasonal_adjustment='SA')
    (root/'macro_data/series.json').write_text(json.dumps(dict(version=1,series=[spec])),encoding='utf-8')
    content='date,value\n'+''.join(f'{day},{value if value is not None else ""}\n' for day,value in records)
    (folder/'cpi.csv').write_text(content,encoding='utf-8',newline='')
    provenance=dict(status='ok',last_successful_fetch_at=as_of.isoformat()+'T00:00:00+00:00',
                    source_url='https://fred.stlouisfed.org/series/'+code,sha256=hashlib.sha256(content.encode()).hexdigest())
    (folder/'fetch_manifest.json').write_text(json.dumps(dict(schema_version=1,series=dict(cpi=provenance))),encoding='utf-8')
    return dict(config='macro_data/series.json',directory='macro_data/data')


def multi_macro_fixture(root,specs,as_of):
    folder=root/'macro_data/data';folder.mkdir(parents=True)
    catalog=[];manifest={}
    for pid,code,frequency,unit,records in specs:
        catalog.append(dict(id=pid,code=code,name=pid,frequency=frequency,unit=unit,max_age_days=21))
        text='date,value\n'+''.join(f'{day},{"" if val is None else val}\n' for day,val in records)
        (folder/f'{pid}.csv').write_text(text,encoding='utf-8',newline='')
        manifest[pid]=dict(status='ok',last_successful_fetch_at=as_of.isoformat()+'T00:00:00+00:00',source_url='https://example.invalid/'+code,sha256=hashlib.sha256(text.encode()).hexdigest())
    (root/'macro_data/series.json').write_text(json.dumps(dict(version=1,series=catalog)),encoding='utf-8')
    (folder/'fetch_manifest.json').write_text(json.dumps(dict(schema_version=1,series=manifest)),encoding='utf-8')
    return dict(config='macro_data/series.json',directory='macro_data/data')


class LatestSourceRegressionTests(unittest.TestCase):
    def test_published_missing_tail_is_consistent_across_history_statistics_and_skill(self):
        for values in ('100\n2026-11-28,','\n2026-11-28,'):
            with tempfile.TemporaryDirectory() as temp:
                root=Path(temp);source=root/'source';source.mkdir()
                (source/'quotes.csv').write_text('date,close\n2026-11-27,'+values+'\n',encoding='utf-8')
                cfg=copy.deepcopy(load_config(ROOT/'statistics_config.json'))
                cfg['market_data']['enabled']=False;cfg['macro_data']['enabled']=False;cfg['derived_series']=[]
                cfg['series']=[dict(id='example',name='Example',symbol='TEST',path='quotes.csv',kind='price',instrument_type='test_price',currency='USD',unit='item',
                    annualization_periods=365,source_timezone='UTC',fields=dict(price='close'))]
                path=root/'config.json';path.write_text(json.dumps(cfg),encoding='utf-8')
                self.assertEqual(main(['--config',str(path),'--source-dir',str(source),'--output-dir',str(root/'data'),'--as-of','2026-11-30']),1)
                feed=json.loads((root/'data/skill_inputs.json').read_text(encoding='utf-8'))['assets']['example']
                self.assertIsNone(feed['price'])
                self.assertEqual(feed['observation_date'],'2026-11-28')
                history=json.loads((root/'data/history/example.json').read_text(encoding='utf-8'))
                self.assertIsNone(history['observations'][-1]['close'])
    def test_trailing_nulls_keep_source_quote_and_usable_scopes_distinct(self):
        for values in ([100,None], [100,None,None], [None,None]):
            with self.subTest(values=values), tempfile.TemporaryDirectory() as temp:
                item=price_item(rows(values))
                result=asset_statistics(item,DEFAULTS,date(2026,11,30))
                enrich_price(item,result,dict(id='example'),Reader(Path(temp)),date(2026,11,30),7)
                exported=skill_inputs(result)
                latest_date=item.rows[-1]['date'].isoformat()
                self.assertEqual(result['latest_source_observation']['date'],latest_date)
                self.assertEqual(result['quality']['observation_date'],latest_date)
                self.assertIsNone(result['latest_source_observation']['value'])
                self.assertFalse(result['quality']['usability']['daily_price'])
                self.assertIsNone(exported['price'])
                self.assertEqual(exported['observation_date'],latest_date)
                self.assertEqual(result['technical']['status'],'latest_value_excluded')
                if values[0] is not None:
                    self.assertEqual(result['latest_usable']['value'],100)
                    self.assertEqual(result['retained_previous_observation']['observation']['date'],item.rows[0]['date'].isoformat())
                else:
                    self.assertIsNone(result['latest_usable'])

    def test_last_numeric_but_excluded_keeps_raw_value_without_permission(self):
        item=price_item(rows([100,25]))
        item.rows[-1].update(eligible=False,exclusion_reasons=['suspect_close_scale_or_jump_over_20pct'],flags=['suspect_close_scale_or_jump_over_20pct'])
        with tempfile.TemporaryDirectory() as temp:
            result=asset_statistics(item,DEFAULTS,date(2026,11,3))
            enrich_price(item,result,dict(id='example'),Reader(Path(temp)),date(2026,11,3),7)
        self.assertEqual(result['latest_source_observation']['value'],25)
        self.assertEqual(result['latest_usable']['value'],100)
        self.assertIsNone(skill_inputs(result)['price'])


class MacroTargetRegressionTests(unittest.TestCase):
    def test_synthetic_fx_keeps_component_dates_when_one_updates_early(self):
        pairs=[('eu','DEXUSEU','USD_per_EUR',1.1),('jp','DEXJPUS','JPY_per_USD',150),
               ('gb','DEXUSUK','USD_per_GBP',1.3),('ca','DEXCAUS','CAD_per_USD',1.4),
               ('se','DEXSDUS','SEK_per_USD',10.5),('ch','DEXSZUS','CHF_per_USD',.9)]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            specs=[(pid,code,'daily',unit,[('2026-11-27',value)]+([('2026-11-30',value)] if pid=='eu' else [])) for pid,code,unit,value in pairs]
            cfg=multi_macro_fixture(root,specs,date(2026,12,2))
            item=build_macro(Reader(root),cfg,date(2026,12,2))['indicators']['synthetic_dxy']
            self.assertEqual(item['target_period'],'2026-11-30')
            self.assertIsNone(item['target_value'])
            self.assertEqual(item['last_computable']['date'],'2026-11-27')
            self.assertEqual({r['series'] for r in item['missing_dependencies']},{'DEXJPUS','DEXUSUK','DEXCAUS','DEXSDUS','DEXSZUS'})

    def test_quarter_target_keeps_latest_null_quarter(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            cfg=macro_fixture(root,[('2026-01-01',100),('2026-04-01',101),('2026-07-01',None)],date(2026,8,1),frequency='quarterly',code='GDPC1')
            item=build_macro(Reader(root),cfg,date(2026,8,1))['indicators']['us_real_gdp_qoq_annualized_pct']
            self.assertEqual(item['target_period'],'2026-07-01')
            self.assertIsNone(item['target_value'])
            self.assertEqual(item['last_computable']['date'],'2026-04-01')

    def test_daily_asynchronous_components_preserve_newest_source_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            cfg=multi_macro_fixture(root,[('nominal','DGS10','daily','percent',[('2026-11-27',4),('2026-11-30',None)]),
                                          ('two','DGS2','daily','percent',[('2026-11-27',3)])],date(2026,12,2))
            item=build_macro(Reader(root),cfg,date(2026,12,2))['indicators']['yield_curve_10y_2y']
            self.assertEqual(item['target_period'],'2026-11-30')
            self.assertEqual(item['last_computable']['date'],'2026-11-27')
            self.assertEqual({r['series'] for r in item['missing_dependencies']},{'DGS10','DGS2'})

    def test_weekly_liquidity_uses_balance_sheet_anchor_not_newer_daily_rrp(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            cfg=multi_macro_fixture(root,[('fed','WALCL','weekly','million_USD',[('2026-11-18',7000000),('2026-11-25',None)]),
                ('tga','WDTGAL','weekly','million_USD',[('2026-11-18',800000),('2026-11-25',800000)]),
                ('rrp','RRPONTSYD','daily','billion_USD',[('2026-11-18',200),('2026-11-25',200),('2026-12-01',210)])],date(2026,12,2))
            item=build_macro(Reader(root),cfg,date(2026,12,2))['indicators']['us_net_liquidity_proxy']
            self.assertEqual(item['target_period'],'2026-11-25')
            self.assertEqual(item['last_computable']['date'],'2026-11-18')
            self.assertIsNone(item['target_value'])
            self.assertEqual(item['missing_dependencies'][0]['series'],'WALCL')
    def test_missing_current_month_does_not_move_target_backwards(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            cfg=macro_fixture(root,[('2026-01-01',100),('2026-02-01',101),('2026-03-01',None)],date(2026,3,20))
            result=build_macro(Reader(root),cfg,date(2026,3,20))['indicators']['cpi_mom_pct']
            self.assertEqual(result['target_period'],'2026-03-01')
            self.assertIsNone(result['target_value'])
            self.assertEqual(result['latest']['date'],'2026-02-01')
            self.assertIn('latest_input_period_not_computable',result['issues'])
            self.assertEqual(result['missing_dependencies'][0]['period'],'2026-03-01')
            self.assertEqual(result['missing_dependencies'][0]['role'],'current_period_numerator')


class SamplingAndWarmupTests(unittest.TestCase):
    def test_expected_crypto_gap_resets_indicator_state_without_fabricated_rows(self):
        data=rows(list(range(100,140)),step=7)
        before=len(data)
        result=technicals(data,dict(DEFAULTS,return_calendar=dict(id='calendar_days',verification='declared_daily_observation_schedule')),'price')
        self.assertIsNone(result['ema']['20'])
        self.assertEqual(result['availability']['ema']['20']['samples_available'],1)
        self.assertEqual(len(data),before)
    def test_crypto_weekly_gaps_cannot_be_annualized_as_daily(self):
        result=return_risk(rows([100,110,99,108.9],step=7),365,DEFAULTS,'price')
        self.assertNotEqual(result['status'],'ok')
        self.assertIsNone(result['annualized_simple_volatility_pct'])
        self.assertEqual(result['sampling']['daily_eligible_pairs'],0)
        self.assertEqual(result['sampling']['missing_expected_sessions'],18)
        self.assertAlmostEqual(result['simple_return_pct']['mean'],10/3)

    def test_weekend_is_valid_only_with_the_appropriate_session_calendar(self):
        data=rows([100,101,102],start=date(2026,11,27))
        data[1]['date']=date(2026,11,30)
        data[2]['date']=date(2026,12,1)
        calendar=dict(id='explicit_sessions',verification='verified',version='fixture-1',source_url='https://example.invalid/fixture-calendar',
                      coverage_start='2026-11-27',coverage_end='2026-12-01',sessions=['2026-11-27','2026-11-30','2026-12-01'])
        good=return_risk(data,252,dict(DEFAULTS,return_calendar=calendar),'price')
        self.assertEqual(good['status'],'ok')
        self.assertIsNotNone(good['annualized_simple_volatility_pct'])
        self.assertIsNone(return_risk(data,252,DEFAULTS,'price')['annualized_simple_volatility_pct'])

    def test_ohlc_current_row_does_not_approve_atr_after_reset(self):
        data=rows(list(range(100,140)))
        data[-2]['ohlc_eligible']=False
        result=technicals(data,DEFAULTS,'price')
        self.assertIsNone(result['atr14_wilder'])
        state=result['availability']['atr14_wilder']
        self.assertEqual(state['samples_available'],1)
        self.assertEqual(state['samples_required'],14)
        self.assertIn('insufficient_warmup',state['reason_codes'])
        self.assertEqual(result['availability']['ema']['200']['reason'],'insufficient_history')


class ReadinessTests(unittest.TestCase):
    def current_item(self):
        return dict(asset=dict(symbol='TEST'),latest_source_observation=dict(date='2026-12-01',value=100,quality_flags=[]),
                    quality=dict(input_eligibility=dict(daily_price=True),source_fetch=dict(last_attempt_status='success',
                    last_successful_fetch_at='2026-12-01T00:00:00+00:00'),freshness=dict(max_age_days=7)))

    def test_community_acceptance_only_approves_its_explicit_daily_purpose(self):
        from asset_stats.readiness import evaluate
        item=self.current_item()
        item['latest_source_observation']['quality_flags']=['community_daily_no_quote_time']
        self.assertFalse(evaluate(item,date(2026,12,2))['ready_for_use'])
        policy=dict(id='community_daily/1',allow_daily_community=True)
        self.assertTrue(evaluate(item,date(2026,12,2),policy)['ready_for_use'])
        self.assertFalse(evaluate(item,date(2026,12,2),policy,'intraday_quote')['ready_for_use'])
        self.assertFalse(evaluate(item,date(2026,12,2),dict(policy,require_closed_bar=True))['ready_for_use'])

    def test_failed_attempt_stale_component_and_unknown_flag_refuse_only_current_use(self):
        from asset_stats.readiness import evaluate
        for case in ('attempt','component','unknown_flag'):
            item=self.current_item()
            if case=='attempt':item['quality']['source_fetch']['last_attempt_status']='error'
            if case=='component':item['quality']['source_fetch']=dict(components=dict(old=dict(last_attempt_status='success',last_successful_fetch_at='2026-11-01T00:00:00+00:00')))
            if case=='unknown_flag':item['quality']['observation']=dict(issues=[dict(code='unknown_quality_flag',severity='error',affected_fields=['unclassified'],reason='Unrecognized provider flag')])
            self.assertFalse(evaluate(item,date(2026,12,2))['ready_for_use'])
            self.assertEqual(item['latest_source_observation']['value'],100)

    def test_invalid_readiness_policies_fail_explicitly(self):
        from asset_stats.readiness import evaluate
        for policy in (dict(max_observation_age_days='7'),dict(max_observation_age_days=True),dict(require_closed_bar='yes'),dict(allow_daily_community=1)):
            with self.assertRaises(ValueError):evaluate(self.current_item(),date(2026,12,2),policy)

    def test_new_observation_does_not_make_twelve_day_old_fetch_ready(self):
        from asset_stats.quality import enrich_macro
        output=dict(as_of_date='2026-12-01',indicators=dict(test=dict(as_of_date='2026-12-01',
            indicator=dict(id='test',code='TEST',source_type='published',frequency='daily',unit='percent',max_age_days=14),
            latest=dict(date='2026-11-30',value=1,age_calendar_days=1),
            coverage=dict(last_source_period='2026-11-30',latest_source_period_value=1),
            status='incomplete',issues=['source_not_refreshed_in_3_days'],
            provenance=dict(status='ok',last_successful_fetch_at='2026-11-19T00:00:00+00:00',fetch_age_calendar_days=12))))
        enrich_macro(output)
        q=output['indicators']['test']['quality']
        self.assertEqual(q['freshness']['observation_status'],'within_age_limit')
        self.assertEqual(q['freshness']['source_fetch_status'],'stale')
        self.assertFalse(q['usability']['level'])
        self.assertTrue(q['usability']['raw_level_valid'])
        self.assertFalse(q['readiness']['ready_for_use'])


if __name__=='__main__':
    unittest.main()
