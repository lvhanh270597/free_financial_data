import copy
import hashlib
import json
import unittest
import tempfile
from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from asset_stats.research import assess_field,cboe_fallback,expected_context_sessions,redact,encode_research
from asset_stats.publication import verify_payload,safe_path
from asset_stats.sampling import pair_sampling
from asset_stats.upstream_wait import receipt_matches,receipt_matches_run
from asset_stats.build import expected_preliminary_index


class ProvisionalIndex(unittest.TestCase):
    def test_only_fresh_same_day_preliminary_rows_are_expected(self):
        day = date(2026, 12, 10)
        generated = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)
        observation = dict(date='2026-12-10', exclusion_reasons=['preliminary_source_bar'])
        verified = dict(date='2026-12-09', eligible_for_statistics=True)
        item = dict(status='latest_excluded', latest_source_observation=observation, latest_usable=verified,
                    quality=dict(source_fetch=dict(last_attempt_status='success')))
        self.assertTrue(expected_preliminary_index(item, day, 7, generated))
        self.assertFalse(expected_preliminary_index(item, date(2026, 12, 11), 7, generated))
        self.assertFalse(expected_preliminary_index(dict(item, latest_usable=dict(verified, date='2026-12-02')), day, 7, generated))
        observation['exclusion_reasons'].append('missing_price')
        self.assertFalse(expected_preliminary_index(item, day, 7, generated))

    def test_evening_provisional_bar_is_expected_after_midnight_only_until_morning(self):
        day = date(2026, 12, 17)
        generated = datetime(2026, 12, 16, 17, 1, tzinfo=timezone.utc)
        fetch = dict(last_attempt_status='success', last_successful_fetch_at='2026-12-16T16:51:38+00:00')
        item = dict(status='latest_excluded',
                    latest_source_observation=dict(date='2026-12-16', exclusion_reasons=['preliminary_source_bar']),
                    latest_usable=dict(date='2026-12-15', eligible_for_statistics=True),
                    quality=dict(source_fetch=fetch))
        self.assertTrue(expected_preliminary_index(item, day, 7, generated))
        self.assertFalse(expected_preliminary_index(item, day, 7, generated + timedelta(hours=9)))
        fetch['last_successful_fetch_at'] = '2026-12-15T16:51:38+00:00'
        self.assertFalse(expected_preliminary_index(item, day, 7, generated))
        fetch.update(last_attempt_status='error', last_successful_fetch_at='2026-12-16T16:51:38+00:00')
        self.assertFalse(expected_preliminary_index(item, day, 7, generated))

NOW=datetime(2026,12,2,13,tzinfo=timezone.utc)


def document():
    return dict(dataset=dict(id='fixture',fields={'price':{'unit':'USD'}},data_kind='published_level',max_observation_age_days=3,max_fetch_age_days=3),
        implementation_status='implemented',field_coverage={'price':{'unit':'USD'}},
        source_fetch=dict(status='ok',last_attempt_status='success',last_successful_fetch_at='2026-12-02T01:00:00+00:00'),
        observations=[dict(period='2026-12-01',fields={'price':10},provenance=dict(payload_sha256='a'*64))])


class FieldPolicy(unittest.TestCase):
    def test_current_day_flow_does_not_claim_complete_day(self):
        doc=document();doc['dataset'].update(data_kind='flow',frequency='daily');doc['observations'][0]['period']='2026-12-02'
        self.assertIn('current_native_day_flow_completion_unverified',assess_field(doc,'price',NOW)['reasons'])
        self.assertTrue(assess_field(doc,'price',NOW,{'allow_preliminary':True})['ready'])
        self.assertIn('current_native_day_flow_completion_unverified',assess_field(doc,'price',NOW+timedelta(days=1))['reasons'])

    def test_native_statement_precision_preserves_accounting_identity(self):
        fields=dict(total_assets=283449770464603.0,liabilities=133881417845277.0,equity=149568352619326.0)
        exported=json.loads(encode_research({'fields':fields}))['fields']
        self.assertEqual(exported['total_assets'],exported['liabilities']+exported['equity'])
        self.assertEqual(exported['total_assets'],283449770464603)
        doc=document();doc['field_coverage']['total_assets']={'unit':'VND'}
        doc['observations'][0].update(fields=fields,accounting_checks={'assets_equals_liabilities_plus_equity':True})
        self.assertTrue(assess_field(doc,'total_assets',NOW)['ready'])
        doc['observations'][0]['fields']['total_assets']+=1
        self.assertIn('accounting_identity_mismatch_after_normalization',assess_field(doc,'total_assets',NOW)['reasons'])

    def test_delayed_field_uses_its_own_period(self):
        doc=document();doc['observations'][0]['field_periods']={'price':'2026-11-28T23:00:00+00:00'}
        result=assess_field(doc,'price',NOW,{'max_observation_age_days':3})
        self.assertIn('observation_stale',result['reasons'])
        self.assertEqual(result['period'],'2026-11-28T23:00:00+00:00')
        self.assertEqual(result['source_row_period'],'2026-12-01')

    def test_re_evaluate_at_consumer_clock_and_hash_effective_policy(self):
        doc=document();good=assess_field(doc,'price',NOW)
        self.assertTrue(good['ready']);self.assertEqual(good['value'],10);self.assertEqual(len(good['policy_sha256']),64)
        old=assess_field(doc,'price',NOW+timedelta(days=5))
        self.assertFalse(old['ready']);self.assertIsNone(old['value']);self.assertEqual(old['raw_value'],10)
        self.assertIn('source_fetch_stale_or_unknown',old['reasons'])
        self.assertNotEqual(good['policy_sha256'],assess_field(doc,'price',NOW,{'max_fetch_age_days':1})['policy_sha256'])

    def test_last_null_is_not_replaced_with_old_nonnull(self):
        doc=document();doc['observations'].append(dict(period='2026-12-02',fields={'price':None}))
        self.assertIn('source_field_missing',assess_field(doc,'price',NOW)['reasons'])
        self.assertTrue(assess_field(doc,'price',NOW,{'period':'2026-12-01'})['ready'])

    def test_failed_source_independent_fields_and_unknown_policy(self):
        bad=document();bad['source_fetch']['last_attempt_status']='error'
        self.assertIn('latest_source_fetch_failed',assess_field(bad,'price',NOW)['reasons'])
        self.assertTrue(assess_field(document(),'price',NOW)['ready'])
        with self.assertRaises(ValueError):assess_field(bad,'price',NOW,{'ignore_all_quality':True})

    def test_unit_and_source_acceptance(self):
        doc=document();doc['field_coverage']['price']['unit']='provider_display_unit_unverified'
        self.assertIn('unit_not_verified',assess_field(doc,'price',NOW)['reasons'])
        self.assertIn('unit_mismatch',assess_field(document(),'price',NOW,{'required_unit':'VND'})['reasons'])
        doc=document();doc['implementation_status']='source_restricted'
        self.assertIn('source_redistribution_restricted',assess_field(doc,'price',NOW)['reasons'])

    def test_model_survey_and_representative_policy_require_acceptance(self):
        for kind in ('survey','model','representative_policy_rate'):
            doc=document();doc['dataset']['data_kind']=kind
            self.assertFalse(assess_field(doc,'price',NOW)['ready'])
            self.assertTrue(assess_field(doc,'price',NOW,{'allowed_data_kinds':[kind]})['ready'])

    def test_forecast_never_an_actual(self):
        doc=document();doc['dataset']['data_kind']='forecast';doc['observations'][0].update(period='2027-01-01',observation_kind='forecast')
        result=assess_field(doc,'price',NOW,{'allowed_data_kinds':['forecast']})
        self.assertIn('forecast_not_allowed',result['reasons'])
        self.assertTrue(assess_field(doc,'price',NOW,{'allowed_data_kinds':['forecast'],'allow_forecast':True})['ready'])

    def test_etf_partial_universe_zero_refused_but_known_fund_independent(self):
        doc=document();doc['observations'][0].update(fields={'price':0,'known_fund':10},field_issues={'price':['incomplete_fund_universe']})
        doc['field_coverage']['known_fund']={'unit':'million_USD_per_day'}
        self.assertIn('incomplete_fund_universe',assess_field(doc,'price',NOW)['reasons'])
        self.assertTrue(assess_field(doc,'known_fund',NOW)['ready'])

    def test_document_metadata_is_not_financial_input_and_prose_removed(self):
        doc=document();doc['dataset']['data_kind']='source_document'
        self.assertIn('document_is_not_a_structured_financial_input',assess_field(doc,'price',NOW)['reasons'])
        self.assertEqual(redact({'pages':[{'page':1,'text':'private prose'}],'text_excerpt':'private','source_url':'https://example.com'}),
            {'pages':[{'page':1}],'source_url':'https://example.com'})


class Calendars(unittest.TestCase):
    def calendar(self):
        dates=['2026-11-27','2026-11-30','2026-12-01','2026-12-02']
        return dict(verification='verified',allowed_uses=['rth_context_sessions'],source_timezone='America/New_York',
            coverage_start='2026-01-01',coverage_end='2026-12-31',sessions=dates,
            policy_complete_after_utc={d:d+'T22:00:00+00:00' for d in dates})

    def test_three_completed_context_sessions_and_missing_one(self):
        c=self.calendar();self.assertEqual(expected_context_sessions(c,NOW,3),['2026-11-27','2026-11-30','2026-12-01'])
        doc=document();doc['dataset']['calendar']='context'
        for day in ('2026-11-27','2026-11-30'):doc['observations'].insert(0,dict(period=day,fields={'price':10}))
        policy={'required_completed_sessions':3}
        self.assertTrue(assess_field(doc,'price',NOW,policy,{'context':c})['ready'])
        doc['observations'].pop(0)
        self.assertIn('required_completed_context_sessions_missing',assess_field(doc,'price',NOW,policy,{'context':c})['reasons'])

    def test_outside_calendar_and_wrong_scope_fail_closed(self):
        c=self.calendar()
        with self.assertRaises(ValueError):expected_context_sessions(c,NOW+timedelta(days=40),3)
        c['allowed_uses']=['h15_publication_days']
        with self.assertRaises(ValueError):expected_context_sessions(c,NOW,3)

    def test_dst_early_close_and_crypto_gap_are_not_daily_returns(self):
        zone=ZoneInfo('America/New_York')
        self.assertEqual(datetime(2026,3,6,17,tzinfo=zone).utcoffset(),timedelta(hours=-5))
        self.assertEqual(datetime(2026,3,9,17,tzinfo=zone).utcoffset(),timedelta(hours=-4))
        # RTH context cannot be re-used as verified price/index sampling.
        self.assertFalse(pair_sampling(date(2026,11,27),date(2026,11,30),dict(self.calendar(),id='cboe_options_rth_context'))['eligible_for_daily_annualization'])
        self.assertFalse(pair_sampling(date(2026,11,23),date(2026,11,30),{'id':'calendar_days'})['eligible_for_daily_annualization'])
        self.assertFalse(pair_sampling(date(2027,1,1),date(2027,1,2),dict(id='calendar_days',coverage_start='2026-01-01',coverage_end='2026-12-31'))['eligible_for_daily_annualization'])


class Operations(unittest.TestCase):
    def test_source_original_parts_are_verified_before_use(self):
        from asset_stats.sources import Reader
        raw=b'original source bytes'*100;digest=hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);base=root/'research_data/data/raw';parts=[]
            for i,chunk in enumerate((raw[:500],raw[500:])):
                path=f'raw/{digest}.parts/{i:04}.bin';target=root/'research_data/data'/path
                target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(chunk)
                parts.append(dict(path=path,bytes=len(chunk),sha256=hashlib.sha256(chunk).hexdigest()))
            (base/(digest+'.raw.parts.json')).write_text(json.dumps(dict(storage='concatenated_parts/1',sha256=digest,bytes=len(raw),parts=parts)))
            reader=Reader(root);self.assertEqual(reader.payload('research_data/data/raw/'+digest+'.raw'),raw)
            (root/'research_data/data'/parts[0]['path']).write_bytes(b'damaged')
            with self.assertRaises(ValueError):Reader(root).payload('research_data/data/raw/'+digest+'.raw')

    def test_reader_pins_replays_and_reverifies_research_artifacts(self):
        from asset_stats.client import SnapshotSession
        build='20261202T130000Z-'+'1'*12
        ctx=dict(schema_version=1,schema_revision='1.3',build_id=build,generated_at_utc=NOW.isoformat(),as_of_date='2026-12-02',as_of_timezone='Asia/Saigon',producer={'fixture':True})
        doc=document();doc['observations'][0]['source_coordinate']='fixture'
        bodies={'research.json':dict(datasets=[{'id':'fixture'}]),'datasets/fixture.json':doc,'calendars.json':dict(calendars={})}
        payloads={key:(json.dumps(dict(value,**ctx))+'\n').encode() for key,value in bodies.items()}
        entries=[dict(path=key,media_type='application/json',sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw)) for key,raw in payloads.items()]
        manifest=json.dumps(dict(ctx,manifest_kind='output_artifacts',files=entries)).encode()
        pointer=dict(ctx,manifest_path=f'snapshots/{build}/output_manifest.json',manifest_bytes=len(manifest),manifest_sha256=hashlib.sha256(manifest).hexdigest())
        requests=[]
        def loader(url):
            requests.append(url)
            if url.endswith('current.json'):return json.dumps(pointer).encode()
            if url.endswith('output_manifest.json'):return manifest
            key=url.split('/'+build+'/')[1];return payloads[key]
        with tempfile.TemporaryDirectory() as tmp:
            session=SnapshotSession(base_url='https://example.com/data/',loader=loader,cache_dir=tmp,now=NOW)
            _,decision=session.research('fixture','price');self.assertTrue(decision['ready'])
            self.assertEqual(sum(url.endswith('current.json') for url in requests),1)
            replay=SnapshotSession.from_archive(session.folder,now=NOW+timedelta(days=5))
            _,stale=replay.research('fixture','price');self.assertFalse(stale['ready'])
            (session.folder/'datasets/fixture.json').write_text('{}',encoding='utf-8')
            damaged=SnapshotSession.from_archive(session.folder,now=NOW)
            with self.assertRaises(ValueError):damaged.research('fixture','price')
            self.assertEqual(damaged.get('research.json')['datasets'][0]['id'],'fixture')

    def test_cboe_fallback_requires_same_benchmark_overlap(self):
        from asset_stats.macro import snapshot
        native=[(date(2026,11,day),value) for day,value in [(26,20),(27,21),(30,22)]]
        meta=dict(id='vix',code='VIXCLS',frequency='daily',max_age_days=14,unit='index',source_type='published',source_url='https://fred.example.com')
        original=snapshot(meta,native,date(2026,12,2),{'source_url':'https://fred.example.com','last_successful_fetch_at':NOW.isoformat()})
        doc=document();doc['source_fetch']['status']='success';doc['observations']=[]
        for day,value in native+[(date(2026,12,1),19.26)]:
            doc['observations'].append(dict(period=day.isoformat(),fields={'close':value},provenance={'source_url':'https://cboe.example.com','payload_sha256':'a'*64}))
        points,replacement=cboe_fallback(native,original,{'datasets':{'cboe_vix':doc}},meta,date(2026,12,2))
        self.assertEqual(replacement['latest']['value'],19.26)
        self.assertEqual(replacement['provenance']['fallback']['original_distribution']['source_url'],'https://fred.example.com')
        self.assertEqual(original['latest']['value'],22)
        doc['observations'][0]['fields']['close']=999
        with self.assertRaises(ValueError):cboe_fallback(native,original,{'datasets':{'cboe_vix':doc}},meta,date(2026,12,2))

    def test_mining_units_and_realized_namespaces(self):
        from asset_stats.models import mining_electricity_model,realized_metrics
        model=mining_electricity_model(1000,20,.05,3.125,0)
        self.assertEqual(model['energy_kwh_day'],480)
        self.assertEqual(model['electricity_usd_day'],24)
        self.assertAlmostEqual(model['electricity_usd_per_btc'],24/450)
        self.assertEqual(realized_metrics(200,100,10)['mvrv'],2)
        self.assertIsNone(realized_metrics(200,100,10)['mvrv_zscore'])
        with self.assertRaises(ValueError):mining_electricity_model(1,float('nan'),1,1,1)
        with self.assertRaises(ValueError):realized_metrics(1,0,1)

    def test_receipt_matches_date_slot_and_completion(self):
        good=dict(schema_version=1,as_of_date='2026-12-02',slot='primary',status='completed_with_gaps',finished_at=NOW.isoformat())
        self.assertTrue(receipt_matches(good,'2026-12-02','primary'))
        self.assertFalse(receipt_matches(good,'2026-12-02','retry'))
        self.assertFalse(receipt_matches(dict(good,status='running'),'2026-12-02','primary'))
        self.assertFalse(receipt_matches(good,'2026-12-03','primary'))
        self.assertFalse(receipt_matches(dict(good,component_errors=['macro']),'2026-12-02','primary'))

    def test_manual_rehearsal_rejects_wrong_run_date_and_failed_component(self):
        good = dict(schema_version=1, as_of_date='2026-12-10', slot='manual', status='completed_with_gaps',
                    run_id='12345', finished_at='2026-12-09T17:02:00+00:00', component_errors=[])
        self.assertTrue(receipt_matches_run(good, '2026-12-10', '12345'))
        self.assertFalse(receipt_matches_run(good, '2026-12-09', '12345'))
        self.assertFalse(receipt_matches_run(good, '2026-12-10', '12346'))
        self.assertFalse(receipt_matches_run(dict(good, component_errors=['vietnam']), '2026-12-10', '12345'))

    def test_unknown_revision_and_unsafe_paths_rejected(self):
        raw=json.dumps(dict(schema_version=1,schema_revision='9',build_id='example')).encode()
        entry=dict(path='dataset.json',media_type='application/json',bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):verify_payload(raw,entry,'example')
        for path in ('../a','C:/escape','CON.json','a//b','a./b','a\\b'):
            with self.subTest(path=path),self.assertRaises(ValueError):safe_path(Path('fixture'),path)


if __name__=='__main__':unittest.main()
