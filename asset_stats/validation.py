"""State-aware schema/invariant validation; economic correctness requires separate evidence."""
import hashlib
import csv
import json
import io
import math
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .sources import require


def iso_day(value,nullable=False):
    if value is None and nullable:return
    require(isinstance(value,str) and date.fromisoformat(value).isoformat()==value,'Invalid ISO date')


def utc_time(value,nullable=False):
    if value is None and nullable:return
    require(isinstance(value,str),'Timestamp must be a string')
    require(datetime.fromisoformat(value.replace('Z','+00:00')).tzinfo is not None,'Timestamp requires timezone')


def numeric(value):
    require(value is None or type(value) in (float,int) and math.isfinite(value),'Invalid number/nullability')


def price_snapshot(item):
    if item.get('status')=='error':
        require(item.get('quality',{}).get('usability',{}).get('daily_price') is False,'Failed asset cannot be ready')
        return
    source=item['latest_source_observation']
    iso_day(source['date'])
    numeric(source['value'])
    require(source['value'] is not None or not source['eligible_for_statistics'],'Null price cannot be eligible')
    q=item['quality']
    require(q['scope']=='latest_source_observation' and q['observation_date']==source['date'],'Price quality scope/date mismatch')
    for key in ('latest_quoted_observation','latest_usable'):
        retained=item.get(key)
        if retained:
            iso_day(retained['date'])
            require(retained['date']<=source['date'],'Retained quote is after source period')
    if 'technical' in item:
        require(item['technical']['observation_date']==source['date'],'Technical/source period mismatch')
        if q['usability'].get('atr'):
            require(item['technical']['atr14_wilder'] is not None,'ATR readiness without computed ATR')


def macro_item(item):
    if item.get('status')=='error':return
    meta=item['indicator']
    require(meta['frequency'] in ('daily','weekly','monthly','quarterly'),'Unknown macro frequency')
    require(meta['unit'],'Macro unit is required')
    iso_day(item['coverage']['last_source_period'])
    last=item.get('latest')
    if last:
        iso_day(last.get('date'),nullable=last.get('value') is None)
        numeric(last.get('value'))
        for key in ('released_at','first_seen_at','vintage_at','value_first_seen_at','initial_import_at','tracking_started_at','last_successful_fetch_at'):
            utc_time(last.get('time',{}).get(key),nullable=True)
    if meta.get('source_type')=='computed':
        iso_day(item['target_period'])
        if item['target_value'] is None:
            require(not item['quality']['usability']['latest_input_period'],'Unavailable target cannot be approved')
        for dependency in item['missing_dependencies']:
            iso_day(dependency['period'],nullable=True)
            require(dependency['role'] and dependency['series'],'Missing dependency identity/role')


def validate_document(value,path):
    require(value.get('schema_version')==1,'Unsupported document schema')
    require(value.get('schema_revision') in ('1.1','1.2','1.3'),'Unknown schema revision')
    iso_day(value['as_of_date'])
    utc_time(value['generated_at_utc'])
    # Minimal Linux tzdb installations may omit backward aliases. Keep the
    # published identity while validating the equivalent canonical IANA zone.
    ZoneInfo('Asia/Ho_Chi_Minh' if value['as_of_timezone']=='Asia/Saigon' else value['as_of_timezone'])
    if value.get('schema_revision') not in ('1.2','1.3'):return
    if path.startswith('vietnam/assets/'):
        from .vietnam import SYMBOL,COLUMNS,valid
        symbol=value['asset']['symbol']
        require(SYMBOL.fullmatch(symbol) and path=='vietnam/assets/'+symbol+'.json','Vietnam asset path/identity mismatch')
        require(value['artifact_kind']=='vietnam_price_asset/1' and value['history']['columns']==COLUMNS,'Invalid Vietnam price schema')
        rows=value['history']['rows'];dates=[r[0] for r in rows]
        require(dates==sorted(set(dates)),'Vietnam price periods must be unique and sorted')
        for r in rows:
            require(len(r)==8 and isinstance(r[7],list),'Invalid Vietnam OHLCV row');iso_day(r[0])
            for number in r[1:7]:numeric(number)
        quote=value['quote']
        if quote['ready']:
            require(quote['value'] is not None and not quote['reasons'] and value['source']['unit_verified'],'Unverified Vietnam quote approved')
            matched=next((r for r in rows if r[0]==quote['period']),None)
            require(matched is not None and valid(matched) and matched[4]==quote['value'] and matched[0]<value['as_of_date'],'Vietnam quote requires its exact completed native observation')
        else:require(quote['value'] is None,'Refused Vietnam value must be null')
    elif path=='vietnam/index.json':
        from .vietnam import SYMBOL
        items=value['instruments'];symbols=[i['symbol'] for i in items]
        require(len(symbols)==len(set(symbols))==value['stock_count']+value['index_count'],'Vietnam universe count/identity mismatch')
        for item in items:
            require(SYMBOL.fullmatch(item['symbol']) and item['path']==f"vietnam/assets/{item['symbol']}.json",'Unsafe Vietnam index reference')
            require(len(item['sha256'])==64 and item['bytes']>0,'Vietnam artifact integrity reference missing')
    elif path.startswith('assets/'):
        price_snapshot(value)
    elif path=='statistics.json':
        for item in value['assets'].values():price_snapshot(item)
    elif path=='skill_inputs.json':
        for item in value['assets'].values():
            if item.get('status')=='error':continue
            require(item['observation_date']==item['latest_source_observation']['date'],'Skill/source date mismatch')
            if not item['quality']['usability']['daily_price']:
                require(item['price'] is None,'Unready current skill price must be null')
    elif path in ('macro.json','macro_skill_inputs.json'):
        for item in value['indicators'].values():macro_item(item)
    elif path=='source_manifest.json':
        require(value.get('manifest_kind')=='input_sources','Wrong input manifest role')
    elif path.startswith('datasets/'):
        require(path=='datasets/'+value['dataset']['id']+'.json','Dataset path/identity mismatch')
        require(value['implementation_status'] in ('implemented','partial','source_unavailable','source_restricted'),'Invalid research implementation status')
        seen=set()
        for row in value['observations']:
            require(row['period'] not in seen,'Duplicate research period');seen.add(row['period'])
            if len(row['period'])==10:iso_day(row['period'])
            else:utc_time(row['period'])
            require(row.get('source_coordinate') is not None,'Research observation lacks coordinates')
            require(len(row['provenance']['payload_sha256'])==64,'Research observation lacks original hash')
            for number in row['fields'].values():
                if type(number) in (float,int):numeric(number)
            if value.get('numeric_precision')=='parsed_source_precision_no_display_rounding/1' and row.get('accounting_checks',{}).get('assets_equals_liabilities_plus_equity'):
                fields=row['fields']
                require(fields['total_assets']==fields['liabilities']+fields['equity'],'Statement identity changed during normalization')
        if value['implementation_status']=='source_restricted':require(not value['observations'],'Restricted source values leaked')
    elif path=='catalog.json':
        ids=[r['id'] for r in value['datasets']]
        require(len(ids)==len(set(ids))==value['count'],'Catalog identity/count mismatch')
    elif path=='calendars.json':
        for calendar in value['calendars'].values():
            if calendar.get('verification')=='verified':
                require(calendar.get('source_url') and calendar.get('source_payload_sha256') and calendar.get('coverage_start'),'Calendar needs evidence and coverage')
    elif path.startswith('source_evidence/'):
        raw=value['original_utf8_text'].encode('utf-8')
        require(hashlib.sha256(raw).hexdigest()==value['source_payload_sha256'],'Original provider evidence hash mismatch')
        json.loads(raw)
    elif path.startswith('history/') and path!='history/index.json':
        for row in value['observations']:
            iso_day(row['date'])
            require(row['session_date']==row['date'],'History session/date mismatch')
            numeric(row['close'])
            require(row['close'] is not None or not row['eligible_for_statistics'],'Missing history value cannot be eligible')
            for key in ('quote_at','bar_start_utc','bar_end_utc'):utc_time(row.get(key),nullable=True)
            require(row.get('is_closed') is None or type(row['is_closed']) is bool,'Invalid closed-bar enum')


def validate_cross_files(folder,read_bytes=None):
    read_bytes=read_bytes or (lambda name:(folder/name).read_bytes())
    stats=json.loads(read_bytes('statistics.json'))
    if stats.get('schema_revision') not in ('1.2','1.3'):return
    skill=json.loads(read_bytes('skill_inputs.json'))
    with io.StringIO(read_bytes('latest.csv').decode('utf-8'),newline='') as stream:
        latest={row['asset_id']:row for row in csv.DictReader(stream)}
    for pid,item in stats['assets'].items():
        if item['status']=='error':continue
        history=json.loads(read_bytes(f'history/{pid}.json'))
        source=item['latest_source_observation']
        last=history['observations'][-1]
        require((last['date'],last['close'])==(source['date'],source['value']),f'History/source mismatch: {pid}')
        require(history['asset']['benchmark']==item['asset']['benchmark'],f'Benchmark mismatch: {pid}')
        require(skill['assets'][pid]['observation_date']==last['date'],f'Skill/history period mismatch: {pid}')
        exported=skill['assets'][pid]
        require(exported['raw_latest_value']==last['close'],f'Skill/history value mismatch: {pid}')
        require(exported['quality']==item['quality'] and exported['benchmark']==item['asset']['benchmark'],f'Skill quality/benchmark mismatch: {pid}')
        require(exported['price']==(source['value'] if item['quality']['readiness']['daily_price']['ready_for_use'] else None),f'Skill current price/readiness mismatch: {pid}')
        require(latest[pid]['date']==last['date'],f'Latest CSV/history date mismatch: {pid}')
        csv_value=float(latest[pid]['latest_value']) if latest[pid]['latest_value'] else None
        require(csv_value==last['close'],f'Latest CSV/history value mismatch: {pid}')
        asset=json.loads(read_bytes(f'assets/{pid}.json'))
        require(all(asset.get(key)==value for key,value in item.items()) and asset.get('upstream')==stats.get('upstream'),f'Asset/statistics mismatch: {pid}')
        require(last['quality_flags']==source['quality_flags'],f'Flags mismatch: {pid}')
        for days,window in item['calendar_windows'].items():
            count=sum(row['eligible_for_statistics'] and row['date']>=window['requested_start'] for row in history['observations'])
            require(count==window['price']['count'],f'Rolling sample count mismatch: {pid}/{days}')
