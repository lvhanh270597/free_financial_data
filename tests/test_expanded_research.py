import copy
import hashlib
import json
import unittest
from datetime import datetime,timedelta,timezone

from asset_stats.models import bitview_realized_metrics,hpg_native_ttm_bridge
from asset_stats.research import assess_field,verify_derived_ocr
from asset_stats.upstream_wait import receipt_matches

NOW=datetime(2026,12,3,1,tzinfo=timezone.utc)


def doc(fields,period='2026-12-02',unit='USD'):
    return dict(dataset=dict(data_kind='published_level',frequency='daily',source_timezone='UTC',max_observation_age_days=3,max_fetch_age_days=3),
        implementation_status='implemented',field_coverage={k:dict(unit=unit) for k in fields},
        source_fetch=dict(last_attempt_status='success',last_successful_fetch_at=NOW.isoformat()),
        observations=[dict(period=period,fields=fields)])


class PolicyBoundaries(unittest.TestCase):
    def test_date_only_effective_rate_uses_native_timezone(self):
        d=doc(dict(rate=4),period='2026-12-03',unit='percent');d['dataset']['source_timezone']='America/New_York'
        self.assertIn('future_observation',assess_field(d,'rate',NOW)['reasons'])
        self.assertTrue(assess_field(d,'rate',NOW+timedelta(hours=5))['ready'])

    def test_invalid_timezone_is_an_explicit_refusal(self):
        d=doc(dict(rate=4));d['dataset']['source_timezone']='Europe/Frankfurt'
        self.assertIn('source_timezone_unverified',assess_field(d,'rate',NOW)['reasons'])

    def test_intraday_future_is_not_approved_just_because_same_date(self):
        d=doc(dict(rate=4),period='2026-12-03T01:01:00+00:00')
        self.assertIn('future_observation',assess_field(d,'rate',NOW)['reasons'])

    def test_preliminary_flag_is_per_field_and_never_auto_finalizes(self):
        d=doc(dict(a=1,b=2));d['observations'][0]['field_is_preliminary']={'a':True}
        self.assertFalse(assess_field(d,'a',NOW)['ready']);self.assertTrue(assess_field(d,'b',NOW)['ready'])
        self.assertFalse(assess_field(d,'a',NOW+timedelta(days=1))['ready'])
        self.assertTrue(assess_field(d,'a',NOW,dict(allow_preliminary=True))['ready'])

    def test_new_issuer_filing_refuses_default_and_allows_explicit_history(self):
        d=doc(dict(profit=100));d['provider_metadata']=dict(latest_consolidated_filing=dict(matches_reviewed_source=False))
        self.assertFalse(assess_field(d,'profit',NOW)['ready'])
        self.assertTrue(assess_field(d,'profit',NOW,dict(period='2026-12-02'))['ready'])

    def test_changed_retry_cron_does_not_accept_old_slot_receipt(self):
        r=dict(schema_version=1,as_of_date='2026-12-03',slot='retry',status='completed_with_gaps',finished_at=NOW.isoformat(),scheduled_cron='15 12 * * *')
        self.assertFalse(receipt_matches(r,'2026-12-03','retry','15 16 * * *'))
        r['scheduled_cron']='15 16 * * *'
        self.assertTrue(receipt_matches(r,'2026-12-03','retry','15 16 * * *'))


def bitview_inputs():
    datasets={};history=[dict(period=(NOW.date()-timedelta(days=370-i)).isoformat(),fields=dict(value=100+i)) for i in range(370)]
    cap=history[-1]['fields']['value']
    for key,value in dict(market_cap=cap,realized_cap=250,price=cap/20,realized_price=12.5,mvrv=cap/250,lth_supply=16,sth_supply=4,lth_realized_price=10,sth_realized_price=15).items():
        datasets['btc_bitview_'+key]=doc(dict(value=value))
    datasets['btc_bitview_market_cap']['observations']=history
    return datasets


class ModelBoundaries(unittest.TestCase):
    def test_realized_metrics_have_separate_namespace_and_population_z(self):
        inputs=bitview_inputs();r=bitview_realized_metrics(inputs,NOW,assess_field)
        self.assertTrue(r['ready_for_current_metrics']);self.assertFalse(r['ready_for_current_valuation'])
        self.assertEqual(r['namespace'],'computed_bitview_all_utxo/1')
        self.assertEqual(r['result']['lth_supply_share_pct'],80)
        self.assertEqual(r['result']['z_denominator']['observations'],370)
        import statistics
        self.assertAlmostEqual(r['result']['mvrv_z_population_available_history'],(469-250)/statistics.pstdev(range(100,470)))

    def test_history_gap_or_flag_refuses_z_without_discarding_valid_current_ratio(self):
        for flag in (False,True):
            inputs=bitview_inputs();rows=inputs['btc_bitview_market_cap']['observations']
            if flag:rows[10]['field_issues']={'value':['bad_source_field']}
            else:del rows[10]
            r=bitview_realized_metrics(inputs,NOW,assess_field)
            self.assertTrue(r['ready_for_current_metrics']);self.assertIsNone(r['result']['mvrv_z_population_available_history'])

    def test_mismatched_native_mvrv_refuses_combination(self):
        inputs=bitview_inputs();inputs['btc_bitview_mvrv']['observations'][0]['fields']['value']=100
        self.assertEqual(bitview_realized_metrics(inputs,NOW,assess_field)['status'],'not_computable')

    def test_missing_target_day_does_not_use_previous_ratio(self):
        inputs=bitview_inputs();inputs['btc_bitview_realized_cap']['observations'][0]['period']='2026-12-01'
        self.assertEqual(bitview_realized_metrics(inputs,NOW,assess_field)['status'],'not_computable')

    def test_ttm_uses_native_annual_and_matching_comparatives_but_keeps_basis_limit(self):
        annual=doc({k+'_vnd':100 for k in ('net_revenue','net_profit','parent_profit','cfo')},'2025-12-31','VND')
        quarter=doc({k+'_'+p+'_vnd':v for k in ('net_revenue','net_profit','parent_profit','cfo') for p,v in [('ytd',90),('prior_ytd',50)]},'2026-09-30','VND')
        quarter['observations'][0]['field_periods']={k:'2025-09-30' for k in quarter['observations'][0]['fields'] if '_prior_ytd_' in k}
        inputs=dict(vietnam_hpg_issuer_reviewed_annual=annual,vietnam_hpg_issuer_reviewed_quarter=quarter)
        r=hpg_native_ttm_bridge(inputs,NOW,assess_field)
        self.assertEqual(r['result']['parent_profit_ttm_vnd'],140);self.assertFalse(r['ready_for_current_valuation'])
        quarter['observations'][0]['field_periods']['parent_profit_prior_ytd_vnd']='2025-06-30'
        self.assertEqual(hpg_native_ttm_bridge(inputs,NOW,assess_field)['status'],'not_computable')


class DerivedEvidence(unittest.TestCase):
    def test_original_key_and_internal_integrity_are_all_verified(self):
        def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        inputs=dict(source_pdf_sha256='a'*64,pdf_page=10);key=digest(inputs)
        value=dict(schema_version=1,inputs=inputs,items=[]);value['integrity_sha256']=digest(value)
        raw=json.dumps(value).encode();descriptor=dict(path='derived/ocr/'+key+'.json',sha256=hashlib.sha256(raw).hexdigest(),source_pdf_sha256='a'*64)
        class Reader:
            def payload(self,path):return raw
        self.assertEqual(verify_derived_ocr(Reader(),descriptor,'a'*64)['kind'],'derived_ocr_not_original_publisher_bytes')
        value['items']=[dict(text='changed')];raw=json.dumps(value).encode();descriptor['sha256']=hashlib.sha256(raw).hexdigest()
        with self.assertRaisesRegex(ValueError,'content integrity'):verify_derived_ocr(Reader(),descriptor,'a'*64)


if __name__=='__main__':unittest.main()
