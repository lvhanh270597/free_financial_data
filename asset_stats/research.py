"""Source-verified specialist exports and field-specific consumer decisions."""
import copy
import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from .sources import require,git_metadata

BASE='research_data/data/'
PRECISION='parsed_source_precision_no_display_rounding/1'


def verify_derived_ocr(reader,descriptor,original_sha256):
    path=descriptor['path']
    require(re.fullmatch(r'derived/ocr/[0-9a-f]{64}\.json',path),'Unsafe derived OCR path')
    payload=reader.payload(BASE+path)
    require(hashlib.sha256(payload).hexdigest()==descriptor['sha256'],'Derived OCR artifact hash mismatch')
    doc=json.loads(payload)
    require(doc.get('schema_version')==1 and doc.get('inputs',{}).get('source_pdf_sha256')==original_sha256==descriptor['source_pdf_sha256'],'Derived OCR original/source identity mismatch')
    def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    require(digest(doc['inputs'])==path.rsplit('/',1)[1][:-5],'Derived OCR cache-key identity mismatch')
    require(doc.get('integrity_sha256')==digest({k:v for k,v in doc.items() if k!='integrity_sha256'}),'Derived OCR cache content integrity mismatch')
    return dict(path=BASE+path,sha256=descriptor['sha256'],bytes=len(payload),original_pdf_sha256=original_sha256,
        kind='derived_ocr_not_original_publisher_bytes',access='Derived page OCR retained in pinned private upstream Git; original PDF remains the publisher evidence')


def encode_research(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n'


def instant(value):
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    require(result.tzinfo is not None,'Source timestamp requires timezone')
    return result


def redact(value):
    """Publish facts/coordinates, never mirror private full article/PDF extracts."""
    if isinstance(value,list):return [redact(item) for item in value]
    if not isinstance(value,dict):return value
    return {key:redact(item) for key,item in value.items() if key not in ('text','text_excerpt','header_excerpt','original_utf8_text')}


def load_research(reader):
    registry=reader.json('research_data/catalog.json')
    require(registry.get('version')==1,'Unsupported research registry')
    manifest=reader.json(BASE+'fetch_manifest.json')
    datasets={};lookup={};derived_lookup={};failures=[];verified={}
    def archive(digest,path,url):
        require(re.fullmatch('[0-9a-f]{64}',digest or ''),'Invalid original payload hash')
        require(path==f'raw/{digest}.raw','Unexpected source archive path')
        if digest not in verified:
            require(hashlib.sha256(reader.payload(BASE+path)).hexdigest()==digest,'Original source archive hash mismatch')
            verified[digest]=True
        record=lookup.setdefault(digest,dict(sha256=digest,upstream_path=BASE+path,source_urls=[],
            access='Original bytes retained in private upstream Git history; public URL grants source access subject to publisher terms, not a public raw mirror'))
        record['storage']='single_file' if reader.path(BASE+path).exists() else 'concatenated_parts/1'
        if record['storage']!='single_file':record['descriptor_path']=BASE+path+'.parts.json'
        if url not in record['source_urls']:record['source_urls'].append(url)
    for spec in registry['datasets']:
        pid=spec['id'];require(re.fullmatch('[a-z][a-z0-9_]{1,100}',pid),'Unsafe dataset ID')
        state=manifest.get('datasets',{}).get(pid,{})
        try:
            require(state.get('path')==f'datasets/{pid}.json','No successfully validated dataset; see source attempts')
            raw=reader.payload(BASE+state['path'])
            require(hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()==state['sha256'],'Normalized dataset hash mismatch')
            doc=json.loads(raw);require(doc['dataset']['id']==pid,'Research identity mismatch')
            periods=set()
            for row in doc['observations']:
                require(row['period'] not in periods,'Duplicate research period');periods.add(row['period'])
                provenance=row['provenance'];archive(provenance['payload_sha256'],provenance['payload_path'],provenance['source_url'])
                evidence=row.get('issuer_evidence')
                if evidence:archive(evidence['payload_sha256'],evidence['payload_path'],evidence['url'])
                benchmark=row.get('benchmark_evidence')
                if benchmark:archive(benchmark['payload_sha256'],benchmark['payload_path'],benchmark['url'])
                for support in row.get('supporting_evidence',[]):archive(support['payload_sha256'],support['payload_path'],support['url'])
                for derived in row.get('derived_evidence',[]):
                    derived_lookup[derived['sha256']]=verify_derived_ocr(reader,derived,provenance['payload_sha256'])
            track=state.get('tracking') or doc.get('tracking')
            if track:
                payload=reader.payload(BASE+'tracking/'+pid+'.json')
                require(hashlib.sha256(payload.replace(b'\r\n',b'\n')).hexdigest()==track['sha256'],'Research tracking hash mismatch')
                tracking=json.loads(payload)
                require(tracking.get('record_fields')==['value','first_seen_at','value_first_seen_at'],'Unsupported research tracking')
                for row in doc['observations']:
                    entry=tracking['records'].get(row['period'])
                    require(entry and entry[0]==row['fields'],'Research observations/tracking disagree')
                    row['time']=dict(first_seen_at=entry[1],value_first_seen_at=entry[2],released_at=None,vintage_at=None,
                        initial_import_at=tracking['initial_import_at'],tracking_started_at=tracking['tracking_started_at'])
                doc['revision_log']={k:v for k,v in tracking.items() if k!='records'}
                for revision in tracking.get('revisions',[]):
                    for key in ('payload_sha256','previous_payload_sha256'):
                        if revision.get(key):archive(revision[key],'raw/'+revision[key]+'.raw',revision['source_url'])
            if doc.get('definition_tracking'):
                descriptor=doc['definition_tracking'];payload=reader.payload(BASE+'tracking/'+descriptor['path'])
                require(hashlib.sha256(payload.replace(b'\r\n',b'\n')).hexdigest()==descriptor['sha256'],'Definition tracking hash mismatch')
                doc['definition_revision_log']=json.loads(payload)
            doc['source_fetch'].update({k:v for k,v in state.items() if k in ('last_attempt_at','last_attempt_status','last_successful_fetch_at','attempts','errors','error','status')})
            # The publisher explicitly restricts redistribution of this workbook.
            if doc.get('provider_metadata',{}).get('publication_eligible') is False or spec.get('publication')=='metadata_only_restricted_source':
                doc['observations']=[];doc['implementation_status']='source_restricted'
                for field in doc['field_coverage'].values():
                    field.update(status='source_restricted',latest_source_value=None,latest_populated_value=None)
                doc.pop('revision_log',None)
                doc.pop('definition_revision_log',None)
                doc['public_values_withheld_reason']=doc.get('provider_metadata',{}).get('publication_restriction') or 'Issuer workbook redistribution restriction; publish metadata and source link only'
            datasets[pid]=redact(doc)
        except Exception as exc:
            failures.append(dict(id=pid,error=str(exc),category='integrity_or_schema_failure' if state.get('path') else 'source_gap'))
            datasets[pid]=dict(dataset=spec,implementation_status='source_unavailable',source_fetch=state,
                field_coverage={k:dict(v,status='unavailable',latest_source_value=None,reason=str(exc)) for k,v in spec['fields'].items()},
                observations=[],error=str(exc))
            for field in spec.get('requested_fields',[]):
                datasets[pid]['field_coverage'].setdefault(field,dict(unit=None,status='not_verified',latest_source_value=None,reason='No verified structured source field'))
        # Failed HTTP attempts are evidence too; no assumption that HTTP 200 means data.
        for event in state.get('attempts',[]):
            if event.get('payload_sha256'):
                try:archive(event['payload_sha256'],event['payload_path'],event['url'])
                except Exception as exc:
                    failures.append(dict(id=pid,error='Attempt evidence integrity failure: '+str(exc),category='integrity_or_schema_failure'))
                    datasets[pid]['source_fetch'].update(status='error',error='Attempt evidence integrity failure')
    # A distributor disagreement is economic evidence, separate from matching bytes.
    ons=datasets.get('uk_cpi_ons_d7bt',{});oecd=datasets.get('united_kingdom_cpi_oecd_direct',{})
    reference={r['period']:r['fields'].get('value') for r in ons.get('observations',[])}
    conflicts=[]
    for row in oecd.get('observations',[]):
        expected=reference.get(row['period']);reported=row['fields'].get('value')
        if expected is not None and reported is not None and abs(expected-reported)>.050001:
            row.setdefault('field_issues',{}).setdefault('value',[]).append('same_definition_primary_reference_mismatch')
            conflicts.append(dict(period=row['period'],ons=expected,oecd=reported,difference=reported-expected))
    if conflicts:
        oecd['implementation_status']='partial'
        oecd['economic_comparison']=dict(status='mismatch',primary_reference='uk_cpi_ons_d7bt',absolute_tolerance=.050001,
            conflicts=conflicts,policy='Conflicting distributor observations refused; original ONS remains independently available. No automatic numeric repair.')
    probe_path=BASE+'policy_move_probe.json'
    if reader.path(probe_path).exists() and 'ice_move_index' in datasets:
        candidate=reader.json(probe_path).get('move_yahoo',{})
        if candidate.get('payload_sha256'):
            archive(candidate['payload_sha256'],candidate['payload_path'],candidate['url'])
            try:
                meta=json.loads(reader.payload(BASE+candidate['payload_path']))['chart']['result'][0]['meta']
                datasets['ice_move_index'].setdefault('provider_metadata',{})['alternate_source_check']=dict(attempt=candidate,
                    expected='ICE MOVE bond volatility benchmark',observed_identity={k:meta.get(k) for k in ('symbol','longName','shortName','instrumentType')},
                    status='rejected_identity_mismatch',scope='Bounded investigation at the recorded retrieval time; not a verified fallback or a current value')
            except (KeyError,ValueError,TypeError):pass
    calendars=reader.json(BASE+'calendars.json')
    for cal in calendars.get('calendars',{}).values():
        if cal.get('source_payload_sha256'):archive(cal['source_payload_sha256'],cal['source_payload_path'],cal['source_url'])
    receipt=reader.json('pipeline/run_status.json') if reader.path('pipeline/run_status.json').exists() else dict(status='unavailable',reason='No collection completion receipt in this upstream commit')
    return dict(datasets=datasets,lookup=lookup,derived_lookup=derived_lookup,calendars=calendars,failures=failures,receipt=receipt,upstream=git_metadata(reader.root))


def unavailable_research(reader,error):
    datasets={}
    try:specs=reader.json('research_data/catalog.json')['datasets']
    except Exception:specs=[]
    for spec in specs:
        if not isinstance(spec,dict) or not {'id','fields','data_kind','max_observation_age_days','max_fetch_age_days','group','name','frequency','scope','urls'}<=set(spec):continue
        if not isinstance(spec['fields'],dict) or not all(isinstance(v,dict) for v in spec['fields'].values()):continue
        if not re.fullmatch('[a-z][a-z0-9_]{1,100}',spec.get('id','')):continue
        datasets[spec['id']]=dict(dataset=spec,implementation_status='source_unavailable',observations=[],
            field_coverage={field:dict(definition,status='unavailable',latest_source_value=None,reason=error) for field,definition in spec['fields'].items()},
            source_fetch=dict(status='error',error=error),error=error)
    return dict(datasets=datasets,lookup={},calendars=dict(calendars={},failures=[{'error':error}]),
        failures=[dict(id='research_manifest',error=error,category='integrity_or_schema_failure')],receipt=dict(status='error'),upstream=git_metadata(reader.root))


def expected_context_sessions(calendar,now,count):
    require(calendar.get('verification')=='verified','Calendar not verified')
    require('rth_context_sessions' in calendar.get('allowed_uses',[]),'Calendar scope does not permit context sessions')
    local=now.astimezone(ZoneInfo(calendar['source_timezone']))
    require(calendar['coverage_start']<=local.date().isoformat()<=calendar['coverage_end'],'Outside verified calendar coverage')
    # Explicit conservative policy cutoff. This does not assert index release time.
    return [session for session in calendar['sessions'] if instant(calendar['policy_complete_after_utc'][session])<=now][-count:]


def cboe_fallback(points,original,bundle,spec,as_of):
    from .macro import snapshot
    pid='cboe_'+spec['code'].removesuffix('CLS').lower()
    doc=bundle['datasets'].get(pid)
    if not doc or doc.get('source_fetch',{}).get('status')=='error':return points,None
    rows={date.fromisoformat(r['period']):r for r in doc['observations'] if r['period']<=as_of.isoformat() and not r.get('field_issues',{}).get('close')}
    old=dict(points);overlap=[day for day in sorted(rows,reverse=True) if day in old and old[day] is not None and rows[day]['fields']['close'] is not None][:10]
    require(len(overlap)>=3 and all(abs(old[d]-rows[d]['fields']['close'])<1e-9 for d in overlap),'CBOE/FRED benchmark overlap verification failed')
    changed={d:r for d,r in rows.items() if d>max(old) or d in old and old[d] is None and r['fields']['close'] is not None}
    if not changed:return points,None
    merged=sorted({**old,**{d:r['fields']['close'] for d,r in changed.items()}}.items())
    last=rows[max(changed)];provenance=copy.deepcopy(doc['source_fetch'])
    provenance.update(source_url=last['provenance']['source_url'],status='ok',
        fetch_age_calendar_days=(as_of-instant(provenance['last_successful_fetch_at']).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()).days,
        fallback=dict(reason='Original FRED distribution lacks later/missing observations for the identical CBOE index',
            verified_overlap_dates=[d.isoformat() for d in overlap],absolute_tolerance=1e-9,
            original_distribution=original['provenance'],replacement_periods={d.isoformat():r['provenance'] for d,r in changed.items()}))
    meta=dict(original['indicator'],source_url=last['provenance']['source_url'],active_publisher='Cboe',legacy_distribution_code=spec['code'])
    item=snapshot(meta,merged,as_of,provenance)
    item['tracked_time']=last.get('time',{})
    item['benchmark_comparison']=dict(status='matched',checks=len(overlap),kind='FRED distribution versus original Cboe same-index close',source_urls=spec.get('urls',[]))
    return merged,item


def assess_field(document,field,now,policy=None,calendars=None):
    policy=dict(policy or {});spec=document['dataset'];coverage=document['field_coverage'].get(field)
    allowed={'max_observation_age_days','max_fetch_age_days','allowed_data_kinds','allow_forecast','allow_preliminary','period','required_completed_sessions','calendar_id','required_unit'}
    require(not set(policy)-allowed,'Unknown research field policy key')
    for key in ('max_observation_age_days','max_fetch_age_days'):
        if key in policy:require(type(policy[key]) is int and 0<=policy[key]<=36500,'Invalid age policy type/range')
    for key in ('allow_forecast','allow_preliminary'):
        if key in policy:require(type(policy[key]) is bool,'Acceptance flag requires boolean')
    if 'allowed_data_kinds' in policy:
        require(isinstance(policy['allowed_data_kinds'],list) and all(isinstance(k,str) for k in policy['allowed_data_kinds']),'Invalid accepted data kind policy')
    reasons=[];rows=document.get('observations',[])
    selected=next((r for r in reversed(rows) if r['period']==policy['period']),None) if policy.get('period') else (rows[-1] if rows else None)
    value=selected['fields'].get(field) if selected else None
    if value is not None and type(value) not in (int,float):reasons.append('field_is_metadata_not_numeric_financial_input')
    if coverage is None:reasons.append('unknown_field')
    latest_filing=document.get('provider_metadata',{}).get('latest_consolidated_filing')
    if latest_filing and not latest_filing.get('matches_reviewed_source') and not policy.get('period'):
        reasons.append('newer_or_unverified_latest_issuer_filing_requires_mapping_review')
    if value is None:reasons.append('source_field_missing')
    unit=(coverage or {}).get('unit')
    if unit is None or any(x in unit.lower() for x in ('unverified','pending')):reasons.append('unit_not_verified')
    if unit in ('boolean','characters','items','records','text'):reasons.append('field_is_metadata_not_numeric_financial_input')
    if policy.get('required_unit') and unit!=policy['required_unit']:reasons.append('unit_mismatch')
    if document.get('implementation_status')=='source_restricted':reasons.append('source_redistribution_restricted')
    kind=spec['data_kind']
    if kind=='source_document':reasons.append('document_is_not_a_structured_financial_input')
    default_kinds=['published_level','stock','flow','ratio','price_index','reported_statement_sample']
    if kind not in policy.get('allowed_data_kinds',default_kinds):reasons.append('data_kind_requires_explicit_acceptance')
    if selected:
        field_period=selected.get('field_periods',{}).get(field) or selected['period']
        if spec.get('data_kind')=='flow' and spec.get('frequency')=='daily' and not policy.get('allow_preliminary'):
            fetched_at=selected.get('provenance',{}).get('last_successful_fetch_at') or document.get('source_fetch',{}).get('last_successful_fetch_at')
            try:
                native_fetch_day=instant(fetched_at).astimezone(ZoneInfo(spec.get('source_timezone','UTC'))).date()
                if field_period[:10]>=native_fetch_day.isoformat():reasons.append('current_native_day_flow_completion_unverified')
            except (ValueError,TypeError,AttributeError,KeyError):reasons.append('flow_period_completion_basis_unknown')
        fields=selected['fields']
        if field in ('total_assets','liabilities','equity') and selected.get('accounting_checks',{}).get('assets_equals_liabilities_plus_equity'):
            if fields['total_assets']!=fields['liabilities']+fields['equity']:reasons.append('accounting_identity_mismatch_after_normalization')
        if (selected.get('is_preliminary') or selected.get('field_is_preliminary',{}).get(field)) and not policy.get('allow_preliminary'):reasons.append('preliminary_or_estimated_value_requires_acceptance')
        if selected.get('field_issues',{}).get(field):reasons.extend(selected['field_issues'][field])
        if selected.get('observation_kind')=='forecast' and not policy.get('allow_forecast'):reasons.append('forecast_not_allowed')
        try:
            native_day=now.astimezone(ZoneInfo(spec.get('source_timezone','UTC'))).date()
        except (ValueError,KeyError):
            native_day=now.date();reasons.append('source_timezone_unverified')
        if 'T' in field_period:
            observed=instant(field_period)
            age=(now-observed).total_seconds()/86400
        else:age=(native_day-date.fromisoformat(field_period)).days
        if age<0 and not policy.get('allow_forecast'):reasons.append('future_observation')
        if age>policy.get('max_observation_age_days',spec['max_observation_age_days']):reasons.append('observation_stale')
    else:age=None;field_period=None
    fetch=document.get('source_fetch',{});fetched=fetch.get('last_successful_fetch_at')
    fetch_age=(now-instant(fetched)).total_seconds()/86400 if fetched else None
    if fetch.get('last_attempt_status')=='error' or fetch.get('status')=='error':reasons.append('latest_source_fetch_failed')
    if fetch_age is None or not 0<=fetch_age<=policy.get('max_fetch_age_days',spec['max_fetch_age_days']):reasons.append('source_fetch_stale_or_unknown')
    expected=None
    if policy.get('required_completed_sessions'):
        count=policy['required_completed_sessions'];require(type(count) is int and 1<=count<=365,'Invalid session count')
        try:
            cal=(calendars or {})[policy.get('calendar_id',spec.get('calendar'))]
            expected=expected_context_sessions(cal,now,count)
            have={r['period'][:10] for r in rows if r['fields'].get(field) is not None}
            if len(expected)<count or not set(expected)<=have:reasons.append('required_completed_context_sessions_missing')
        except (ValueError,KeyError):reasons.append('required_session_calendar_unverified_or_outside_coverage')
    effective=dict(max_observation_age_days=spec['max_observation_age_days'],max_fetch_age_days=spec['max_fetch_age_days'],
        allowed_data_kinds=default_kinds,allow_forecast=False,allow_preliminary=False,**{k:v for k,v in policy.items() if k not in ('max_observation_age_days','max_fetch_age_days','allowed_data_kinds','allow_forecast','allow_preliminary')})
    effective.update(policy)
    policy_id='research_field/3'
    policy_hash=hashlib.sha256(json.dumps(dict(id=policy_id,config=effective),sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return dict(ready=not reasons,reasons=reasons,value=value if not reasons else None,raw_value=value,field=field,unit=unit,
        period=field_period,source_row_period=selected['period'] if selected else None,observation_age_days=age,source_fetch_age_days=fetch_age,
        expected_context_sessions=expected,source_publication_deadline='unknown unless explicitly supplied by source',
        evaluated_at=now.isoformat(),policy_id=policy_id,policy_sha256=policy_hash,policy=effective)


def export_research(bundle,assets,macro,output,context):
    from .build import atomic_text,json_text
    now=instant(context['generated_at_utc']);catalog=[];blockers=[];summaries=[]
    def write(name,value):
        value['upstream']=bundle['upstream']
        value['numeric_precision']=PRECISION
        atomic_text(output/name,encode_research(value))
    from .models import mining_electricity_model,realized_metrics,bitview_realized_metrics,hpg_native_ttm_bridge
    scenarios=[]
    dependencies=[('hashrate_th_s','btc_hashrate','value'),('efficiency_j_th','cambridge_mining_hardware_efficiency','estimated_hardware_efficiency_j_th'),
        ('electricity_usd_kwh','cambridge_mining_cost_survey_2025','median_electricity_usd_kwh'),('subsidy_btc','bitcoin_chain_tip','subsidy_btc'),
        ('fees_btc_day','btc_fees','value')]
    model_values={};lineage=[];missing=[]
    for arg,pid,field in dependencies:
        doc=bundle['datasets'].get(pid)
        decision=assess_field(doc,field,now,dict(allowed_data_kinds=['published_level','survey'])) if doc else dict(ready=False,reasons=['dataset_unavailable'])
        lineage.append(dict(parameter=arg,dataset=pid,field=field,decision=decision))
        if decision['ready']:model_values[arg]=decision['value']
        else:missing.append(dict(dataset=pid,field=field,reasons=decision['reasons']))
    model=dict(id='model:mining_electricity_historical_survey_scenario',data_kind='model',
        ready_for_current_valuation=False,scope='Current reported network quantities with explicitly historical survey efficiency and power-cost assumptions',
        assumptions_policy='Historical survey medians accepted as scenario assumptions, not current measured network costs; 144 target blocks/day is an expectation, not observed blocks',
        lineage=lineage,missing_dependencies=missing)
    if not missing:model.update(status='computed_scenario',result=mining_electricity_model(**model_values))
    else:model.update(status='not_computable',result=None)
    scenarios.append(model)
    cm=bundle['datasets'].get('coinmetrics_btc_community',{});rows=cm.get('observations',[])
    latest=rows[-1] if rows else {};fields=latest.get('fields',{})
    valid=all(type(fields.get(k)) in (float,int) and fields[k]>0 for k in ('market_cap_usd','realized_cap_usd','supply_btc'))
    scenarios.append(dict(id='model:realized_metrics_same_provider',data_kind='model',status='computed_historical' if valid else 'not_computable',
        namespace='computed_same_provider/1',period=latest.get('period'),ready_for_current_valuation=False,
        result=realized_metrics(fields['market_cap_usd'],fields['realized_cap_usd'],fields['supply_btc']) if valid else None,
        missing_dependencies=[k for k in ('market_cap_usd','realized_cap_usd','supply_btc') if fields.get(k) is None],
        scope='No last-nonnull substitution for missing current realized cap; provider MVRV and model values use separate namespaces'))
    if any(pid.startswith('btc_bitview_') for pid in bundle['datasets']):
        scenarios.append(bitview_realized_metrics(bundle['datasets'],now,assess_field))
    if 'vietnam_hpg_issuer_reviewed_quarter' in bundle['datasets']:
        scenarios.append(hpg_native_ttm_bridge(bundle['datasets'],now,assess_field))
    write('models.json',dict(models=scenarios,convention='Scenarios and derived metrics retain their own namespace and are not automated investment valuations'))
    related={
        'fed_policy_decisions':['fed_fomc_implementation'],
        'ecb_policy_decisions':['ecb_native_monetary_decision','ecb_policy_rate_history'],
        'boj_policy_decisions':['boj_native_overnight_target'],
        'pboc_policy_decisions':['pboc_native_repo_operations'],
        'sp_global_pmi':['sp_us_manufacturing_public_release'],
        'silver_supply_demand_cost':['silver_institute_public_supply_demand','usgs_silver_production','silver_primary_aisc_h1_2026'],
        'copper_supply_demand_cost':['icsg_copper_public_ytd','usgs_copper_production','cochilco_chile_copper_c1_cost'],
        'wti_dated_contract_curve':['cme_wti_bulletin_settlements','wti_contract_2027_01','wti_contract_2027_06'],
        'iea_upstream_investment':['iea_upstream_investment_2026'],
        'bitcoin_holder_cohorts':['btc_bitview_lth_supply','btc_bitview_sth_supply','btc_bitview_realized_price','btc_bitview_mvrv'],
        'vietnam_hpg_financial_filings':['vietnam_hpg_issuer_reviewed_quarter','vietnam_hpg_issuer_reviewed_annual','vietnam_hpg_native_annual_income_ocr'],
        'vietnam_hpg_corporate_actions':['vietnam_hpg_vsdc_cash_dividend','vietnam_hpg_vsdc_stock_dividend','vietnam_hpg_vsdc_registered_shares'],
        'btc_binance_funding':['btc_binance_archive_funding','btc_binance_archive_metrics'],
        'eth_binance_funding':['eth_binance_archive_funding','eth_binance_archive_metrics']}
    for pid,doc in bundle['datasets'].items():
        spec=doc['dataset'];fields={}
        for field,cov in doc['field_coverage'].items():
            decision=assess_field(doc,field,now,calendars=bundle['calendars'].get('calendars'))
            fields[field]=dict(cov,consumer_default=decision)
        unavailable={k:v['consumer_default']['reasons'] for k,v in fields.items() if not v['consumer_default']['ready']}
        status=doc['implementation_status']
        if unavailable:
            blockers.append(dict(id=pid,group=spec['group'],implementation_status=status,affected_fields=unavailable,
                source_urls=spec['urls'],attempts=doc.get('source_fetch',{}).get('attempts',[]),error=doc.get('error') or doc.get('source_fetch',{}).get('error'),
                source_limitations=doc.get('provider_metadata',{}).get('limitations') or doc.get('provider_metadata',{}).get('limitation') or spec.get('limitation'),
                alternate_source_check=doc.get('provider_metadata',{}).get('alternate_source_check'),
                related_verified_datasets=[i for i in related.get(pid,[]) if i in bundle['datasets']],
                related_dataset_convention='Discover usable subsets here; these are not automatic fallbacks or proof of the entire original requirement',
                resolution_conditions='Fresh validated native field, matching definition/unit/universe, explicit acceptance where appropriate; no substitution with different economics'))
        entry=dict(spec,implementation_status=status,output=f'datasets/{pid}.json',schema='research-dataset/1',
            coverage=doc.get('coverage'),fields=fields,provider_metadata=doc.get('provider_metadata',{}),
            pipeline_frequency='daily primary plus bounded daily late-source retry',source_fetch=doc.get('source_fetch',{}),
            fallbacks=[],related_verified_datasets=[i for i in related.get(pid,[]) if i in bundle['datasets']],verification_scope='Per-field parser checks and original payload hashes; a document retrieval does not verify its requested structured fields',
            purposes=dict(supported=spec.get('supports',[]),default_ready_fields=[k for k,v in fields.items() if v['consumer_default']['ready']],missing_fields=unavailable))
        catalog.append(entry)
        summaries.append({k:entry[k] for k in ('id','name','group','implementation_status','frequency','data_kind','output','coverage','purposes')})
        doc['field_coverage']=fields
        write(entry['output'],doc)
    for failure in bundle['failures']:
        if failure['id']=='research_manifest':blockers.append(dict(id='research_manifest',group='warehouse',implementation_status='source_unavailable',affected_fields=['specialist_group'],error=failure['error'],resolution_conditions='Restore a valid pinned source registry/manifest and its verified datasets; price/macro artifacts remain independent'))
    for pid,item in assets.items():
        currency=item['asset'].get('currency');quantity=item['asset'].get('unit')
        quote_unit=f'{currency}_per_{quantity}' if currency not in (None,'ratio','percentage_points') else quantity
        catalog.append(dict(id='price:'+pid,name=item['asset'].get('name',pid),group='prices',implementation_status=item['status'],
            definition=item['asset'],frequency='daily',data_kind='price',unit=quote_unit,quote_currency=currency,native_quantity_unit=quantity,
            source=item.get('quality',{}).get('source'),quality=item.get('quality'),output=f'assets/{pid}.json',history=f'history/{pid}.json',
            formulas='statistics.json conventions and per-window sampling/availability',purposes=item.get('quality',{}).get('usability',{})))
    for pid,item in (macro or {}).get('indicators',{}).items():
        meta=item['indicator'];catalog.append(dict(id='macro:'+pid,name=meta.get('name',pid),group='macro',implementation_status=item['status'],
            definition=meta,frequency=meta.get('frequency'),data_kind=meta.get('source_type'),unit=meta.get('unit'),
            provenance=item.get('provenance'),quality=item.get('quality'),coverage=item.get('coverage'),
            output='macro.json',selector=pid,purposes=item.get('quality',{}).get('usability',{})))
    for scenario in scenarios:
        catalog.append(dict(id=scenario['id'],name=scenario['id'],group='models',implementation_status=scenario['status'],
            definition=scenario['scope'],data_kind='model',output='models.json',selector=scenario['id'],
            dependencies=scenario.get('lineage') or ['coinmetrics_btc_community'],purposes=dict(ready_for_current_valuation=False),
            missing_dependencies=scenario['missing_dependencies']))
    for entry in catalog:
        definition=entry.get('definition',{});definition=definition if isinstance(definition,dict) else {}
        source_meta=definition.get('provider_benchmark_evidence',{})
        entry.setdefault('identity',definition or dict(dataset_id=entry['id'],scope=entry.get('scope')))
        entry.setdefault('native_frequency',entry.get('frequency','model_evaluation'))
        entry.setdefault('publication_frequency','provider_defined_or_unknown')
        entry.setdefault('pipeline_frequency','daily primary plus bounded daily late-source retry')
        entry.setdefault('source_timezone',source_meta.get('exchangeTimezoneName') or ('America/New_York' if definition.get('code') else 'unverified'))
        entry.setdefault('geography',definition.get('geography','provider_defined_universe'))
        entry.setdefault('universe',entry.get('scope') or definition.get('benchmark') or definition.get('components') or definition.get('name') or entry['id'])
        entry.setdefault('outputs',[entry['output']])
        entry.setdefault('dependencies',definition.get('component_ids') or definition.get('components') or [])
        entry.setdefault('formula',definition.get('formula'))
        entry.setdefault('formula_version',context['producer']['formula_version'])
        entry.setdefault('verification',entry.get('quality') or 'Read per-field provenance and semantic scope; integrity is not independent economic validation')
        entry.setdefault('coverage',None)
        entry.setdefault('fields',dict(value=dict(unit=entry.get('unit'),definition='See definition and output selector',readiness=entry.get('purposes'))))
        entry.setdefault('source_urls',[definition['source_url']] if definition.get('source_url') else entry.get('urls',[]))
    counts=dict(Counter(d['implementation_status'] for d in bundle['datasets'].values()))
    write('catalog.json',dict(catalog_version=1,datasets=catalog,count=len(catalog),specialist_count=len(summaries),
        conventions='Stable prefixed price:/macro: IDs preserve legacy selectors; specialist IDs are unprefixed. No filling or proxy substitution.'))
    write('capabilities.json',dict(groups={g:[r for r in summaries if r['group']==g] for g in sorted({r['group'] for r in summaries})},
        coverage_counts=counts,interpretation='Adapter implementation, business coverage and readiness are separate; read per-field decisions'))
    write('research.json',dict(datasets=summaries,coverage_counts=counts,blocked_sources_path='blocked_sources.json',catalog_path='catalog.json'))
    write('blocked_sources.json',dict(blockers=blockers,count=len(blockers),checked_at=now.isoformat(),
        convention='One table of access, publication, field definition and policy limitations; valid independent fields remain available'))
    write('calendars.json',bundle['calendars'])
    write('pipeline_receipt.json',bundle['receipt'])
    comparisons=[]
    left=bundle['datasets'].get('uk_cpi_ons_d7bt',{});right=bundle['datasets'].get('united_kingdom_cpi_oecd_direct',{})
    a={r['period']:r['fields'].get('value') for r in left.get('observations',[])}
    b={r['period']:r['fields'].get('value') for r in right.get('observations',[])}
    overlap=[day for day in sorted(a.keys()&b.keys(),reverse=True) if a[day] is not None and b[day] is not None][:12]
    comparisons.append(dict(id='uk_cpi_ons_vs_oecd',kind='independent_distribution_same_economic_definition',
        definition='UK all-items national CPI, 2015=100, NSA, native month',tolerance_absolute=.050001,
        status='matched' if overlap and all(abs(a[d]-b[d])<=.050001 for d in overlap) else 'mismatch' if overlap else 'unavailable',
        checks=[dict(period=d,ons=a[d],oecd=b[d],difference=a[d]-b[d]) for d in overlap],
        source_urls=[left.get('dataset',{}).get('urls'),right.get('dataset',{}).get('urls')]))
    for name,reason in [('crypto_prices_across_providers','Provider aggregates, venues and timestamps differ; no exact same-benchmark comparison claimed'),
        ('cot_annual_vs_pre','Annual CFTC ZIP is verified original; PRE access was blocked, so no independent distribution comparison claimed'),
        ('policy_rates_cross_country','Representative tools differ (Fed midpoint, ECB deposit, China LPR); numerical equality is not expected')]:
        comparisons.append(dict(id=name,status='not_comparable_or_source_unavailable',kind='economic_definition_review',reason=reason))
    write('research_comparison.json',dict(comparisons=comparisons,
        distinction='Economic comparisons above are separate from archive SHA, parser schema and internal accounting checks'))
    write('source_lookup.json',dict(payloads=bundle['lookup'],count=len(bundle['lookup']),derived_evidence=bundle.get('derived_lookup',{}),
        lookup_basis='Each exported specialist observation references a preserved original SHA; hash is integrity evidence, not independent economic validation. Legacy price source_evidence envelopes retain the latest payload; earlier unarchived originals are not reconstructed.',
        retention='Original archives and forward revisions retained in private upstream Git; public normalized snapshots follow output-manifest retention',
        upstream_commit_required=True))
    matrix=[]
    for rid,group,description in [
        ('8.1',('macro','macro_risk','macro_policy','macro_international'),'International policy, inflation/activity, risk, expectations and release evidence'),
        ('8.2',('cot',),'Gold/silver/copper/WTI disaggregated futures and combined, positions distinct from release'),
        ('8.3',('etf',),'ETF flows, issuer holdings, shares and AUM with universe and publication restrictions'),
        ('8.4',('metals','prices'),'Metals prices, inventories, costs, supply/demand and SJC'),
        ('8.5',('energy',),'Energy stocks/flows, STEO vintage forecasts, survey costs and dated curve limits'),
        ('8.6',('bitcoin','crypto_derivatives'),'Bitcoin chain metrics, protocols, realized valuation, derivatives and stablecoins'),
        ('8.7',('altcoin',),'Identity, supply/economic rights, unlocks, protocol usage, security and source releases'),
        ('8.8',('vietnam',),'Vietnam configured HPG sample, raw/adjusted prices, issuer statements and accounting checks')]:
        ids=[r['id'] for r in catalog if r['group'] in group]
        matrix.append(dict(requirement=rid,description=description,status='implemented_with_explicit_source_or_definition_limits',catalog_ids=ids,
            evidence=['catalog.json','capabilities.json','blocked_sources.json','source_lookup.json'],tests='tests/test_research.py; upstream research_data/tests'))
    for rid,description,paths in [
        ('2','Preserved 1.2 regressions',['statistics.json','macro.json','history/index.json']),
        ('3','Complete catalog, business and field coverage',['catalog.json','capabilities.json']),
        ('4','Bounded per-dataset acquisition, revisions and original hashes',['blocked_sources.json','source_lookup.json']),
        ('5','Native time and production calendar scopes',['calendars.json','datasets/cboe_vix.json']),
        ('6','Field policy, no fill, exact lags, sampling and warm-up',['skill_inputs.json','macro_skill_inputs.json','catalog.json']),
        ('7','Immutable snapshot, reader replay, operations and dashboard',['output_manifest.json','health.json']),
        ('9','Forward-only tracking; historical baseline release/vintage unknown',['source_lookup.json','macro_observation_log.json']),
        ('10','Separate source comparisons, behavior tests and deployed smoke',['source_comparison.json','health.json']),
        ('11','Single handoff report and blocker matrix',['requirements_matrix.json','blocked_sources.json'])]:
        matrix.append(dict(requirement=rid,description=description,status='implemented',evidence=paths))
    write('requirements_matrix.json',dict(requirements=matrix,handoff='free-financial-data-complete-handoff.md',baseline_revision='1.2',revision='1.3'))
    return dict(coverage_counts=counts,datasets=len(summaries),catalog_entries=len(catalog),blocked_datasets=len(blockers),
        verification_failures=[f for f in bundle['failures'] if f['category']!='source_gap'],
        source_gaps=[f for f in bundle['failures'] if f['category']=='source_gap'],
        paths=['research.json','catalog.json','capabilities.json','blocked_sources.json','calendars.json','requirements_matrix.json'])
