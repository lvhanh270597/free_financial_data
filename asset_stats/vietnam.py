"""Whole-universe price statistics; issuer accounting remains a separate namespace."""
import hashlib
import json
import math
import re
from collections import Counter
from datetime import date,datetime,timedelta,timezone
from statistics import fmean

from .metrics import describe,lower_tail_mean,quantile,technicals,drawdowns
from .sources import require,numeric
from .readiness import fetch_refusals

COLUMNS=['date','open','high','low','close','volume','provider_adjusted_close','flags']
SYMBOL=re.compile(r'[A-Z][A-Z0-9]{1,11}')


def approved(doc,now):
    q=dict(doc['quote']);reasons=list(q.get('reasons',[]));source=doc['source']
    reasons += [r['code'] for r in fetch_refusals(source,now,source.get('max_fetch_age_days',3))]
    period=q.get('period')
    if not period:reasons.append('no_completed_source_period')
    else:
        age=(now.astimezone(timezone(timedelta(hours=7))).date()-date.fromisoformat(period)).days
        if not 0<=age<=source.get('max_observation_age_days',7):reasons.append('observation_stale_or_future')
    q['reasons']=sorted(set(reasons));q['ready']=bool(q.get('ready') and not reasons)
    if not q['ready']:q['value']=None
    return q


def valid(row):
    return row[4] is not None and row[4]>0 and not set(row[7])&{'missing_or_nonpositive_close','no_matched_trades','trade_value_unit_mismatch','preliminary_source_bar'}


def observed_returns(rows,session_pairs):
    values={};rejected=Counter()
    for a,b in zip(rows,rows[1:]):
        pair=(a[0],b[0])
        if not valid(a) or not valid(b):rejected['invalid_endpoint']+=1;continue
        if pair not in session_pairs:rejected['missing_reference_session']+=1;continue
        af=a[6]/a[4] if a[6] is not None and a[6]>0 else None
        bf=b[6]/b[4] if b[6] is not None and b[6]>0 else None
        if af is not None and bf is not None and abs(bf/af-1)>.005:
            rejected['provider_adjustment_factor_changed']+=1;continue
        values[pair]=(b[4]/a[4]-1)*100
    return values,dict(rejected)


def correlation(left,right,start):
    common=sorted(p for p in left.keys()&right.keys() if p[0]>=start)
    x=[left[p] for p in common];y=[right[p] for p in common];n=len(x);r=beta=None
    if n>=30:
        xm,ym=fmean(x),fmean(y);xx=sum((v-xm)**2 for v in x);yy=sum((v-ym)**2 for v in y);xy=sum((a-xm)*(b-ym) for a,b in zip(x,y))
        if xx>0 and yy>0:r=max(-1,min(1,xy/math.sqrt(xx*yy)));beta=xy/yy
    return dict(pairs=n,pearson_correlation=r,beta_on_vnindex=beta,status='ok' if r is not None else 'insufficient_pairs_or_variance',alignment='identical previous/date pairs; raw-price returns excluding detected provider adjustment breaks')


def stock_document(meta,rows,manifest,as_of,defaults,benchmark_rows,context,source_artifact):
    completed=[r for r in rows if r[0]<as_of.isoformat()]
    latest=completed[-1] if completed else None
    end=date.fromisoformat(latest[0]) if latest else as_of
    source={k:meta.get(k) for k in ('status','last_attempt_status','last_attempt_at','last_successful_fetch_at','source_url','unit_verified','unit_verification','latest_payloads','independent_close_check','revisions_detected')}
    source.update(source_timezone='Asia/Ho_Chi_Minh',max_fetch_age_days=manifest['max_fetch_age_days'],
        max_observation_age_days=manifest['max_observation_age_days'],csv=source_artifact,
        original_archive_scope='Exact responses retained as SHA-256 named gzip archives in the pinned private upstream; CSV rows retain original response SHA',
        price_type='unadjusted_close',volume_scope='matched shares only' if meta['kind']=='stock' else 'index accumulated volume including put-through')
    reasons=[]
    if not meta.get('unit_verified'):reasons.append('native_unit_unverified')
    if latest and not valid(latest):reasons+=latest[7]
    quote=dict(period=latest[0] if latest else None,value=latest[4] if latest and valid(latest) else None,
        ready=bool(latest and valid(latest) and not reasons),reasons=reasons,unit=meta['unit'])
    output=dict(**context,artifact_kind='vietnam_price_asset/1',asset={k:meta.get(k) for k in ('symbol','name','company_name','exchange','kind','unit','isin','listed_date')},
        source=source,quote=quote,latest_source_observation=dict(period=rows[-1][0],value=rows[-1][4],is_preliminary=rows[-1][0]>=as_of.isoformat() or 'preliminary_source_bar' in rows[-1][7],flags=rows[-1][7]) if rows else None,
        history=dict(columns=COLUMNS,rows=rows,excluded_current_native_day=True),calendar_windows={},
        conventions=dict(price='VND/share for stocks; points for indices; unadjusted source close',
            daily_returns='Adjacent observed VN-Index sessions, both endpoints valid; exclude provider adjustment-factor changes >0.5%; not total return',
            adjustment='Provider adjusted close is retained for break detection only; adjustment methodology and historical vintages unverified',
            annualization='No annualized risk is approved without a verified exchange calendar',
            first_seen='Baseline import does not establish historical publication or point-in-time availability',
            financials='No price-derived P/E, P/B or issuer statements are invented for the wider universe'))
    output['quote']=approved(output,datetime.fromisoformat(context['generated_at_utc']))
    session_pairs=set(zip([r[0] for r in benchmark_rows],[r[0] for r in benchmark_rows][1:]))
    ret,_=observed_returns(completed,session_pairs);benchmark_ret,_=observed_returns(benchmark_rows,session_pairs)
    for days in defaults['calendar_windows']:
        start=(end-timedelta(days=days-1)).isoformat();window=[r for r in completed if start<=r[0]<=end.isoformat()]
        prices=[r[4] for r in window if valid(r)]
        returns,excluded=observed_returns(window,session_pairs);rr=list(returns.values());rs=describe(rr)
        raw_path=[dict(date=date.fromisoformat(r[0]),value=r[4],eligible=valid(r)) for r in window]
        output['calendar_windows'][str(days)]=dict(start=start,end=end.isoformat(),full_history_available=bool(completed and completed[0][0]<=start),
            price=describe(prices,latest[4] if latest and valid(latest) else None),volume=describe([r[5] for r in window if r[5] is not None]),
            returns=dict(simple_return_pct=rs,valid_pairs=len(rr),excluded_pairs=excluded,
                annualized_log_volatility_pct=None,annualization_status='exchange_calendar_unverified',
                historical_var95_loss_pct=max(0,-quantile(rr,.05)) if len(rr)>=defaults['min_tail_returns'] else None,
                historical_es95_loss_pct=max(0,-lower_tail_mean(rr)) if len(rr)>=defaults['min_tail_returns'] else None),
            raw_price_drawdown=drawdowns(raw_path,'price'),benchmark=correlation(ret,benchmark_ret,start))
    if completed:
        technical_rows=[dict(date=date.fromisoformat(r[0]),value=r[4],eligible=valid(r),ohlc_eligible=valid(r) and 'invalid_ohlc' not in r[7],
            open=r[1],high=r[2],low=r[3],volume=r[5],flags=r[7]) for r in completed]
        output['technical']=technicals(technical_rows,defaults,'price')
        output['technical']['interpretation']='Raw price indicators; affected by corporate actions; daily calendar not certified'
    output['coverage']=dict(source_rows=len(rows),completed_rows=len(completed),valid_prices=sum(valid(r) for r in completed),
        first_date=rows[0][0] if rows else None,last_date=rows[-1][0] if rows else None)
    return output


def export_vietnam(reader,output,context,as_of,defaults,config):
    from .publication import encode
    from .build import atomic_text,clean
    directory=config['directory'].rstrip('/');manifest=reader.json(directory+'/manifest.json')
    require(manifest.get('version')==1 and manifest.get('stock_count',0)>0,'Invalid Vietnam universe manifest')
    cached={}
    def history(code,meta):
        if code in cached:return cached[code]
        artifact=meta.get('artifact')
        if not artifact:return []
        require(artifact['path']=='prices/'+code+'.csv','Unsafe Vietnam price artifact')
        raw=reader.payload(directory+'/'+artifact['path']);require(hashlib.sha256(raw).hexdigest()==artifact['sha256'] and len(raw)==artifact['bytes'],'Vietnam source CSV hash/size mismatch')
        fields,source_rows=reader.csv(directory+'/'+artifact['path']);rows=[];seen=set()
        for r in source_rows:
            period=r['date'];require(date.fromisoformat(period).isoformat()==period and period not in seen,'Invalid duplicate stock period');seen.add(period)
            if period>as_of.isoformat():continue
            values=[numeric(r[k]) for k in ('open','high','low','close','volume','adjusted_close')]
            rows.append([period,*values,r['flags'].split(';') if r['flags'] else []])
        rows.sort(key=lambda r:r[0]);cached[code]=rows;return rows
    benchmark=history('VNINDEX',manifest['instruments']['VNINDEX'])
    benchmark=[r for r in benchmark if r[0]<as_of.isoformat() and valid(r)]
    index=dict(**context,artifact_kind='vietnam_universe/1',scope=manifest['universe_scope'],stock_count=manifest['stock_count'],index_count=manifest['index_count'],
        counts=manifest['counts'],source_universe_proofs=manifest['universe_proofs'],source_finished_at=manifest['finished_at'],instruments=[],windows=defaults['calendar_windows'])
    ready=0;unavailable=[]
    for code,meta in manifest['instruments'].items():
        if manifest.get('last_attempt_status')=='error':
            meta=dict(meta,last_attempt_status='error',last_attempt_at=manifest.get('last_attempt_at'))
        require(SYMBOL.fullmatch(code) and meta['symbol']==code,'Unsafe/mismatched Vietnam symbol')
        rows=history(code,meta)
        doc=stock_document(meta,rows,manifest,as_of,defaults,benchmark,context,meta.get('artifact'))
        path=f'vietnam/assets/{code}.json';atomic_text(output/path,encode(clean(doc)))
        if doc['quote']['ready']:ready+=1
        else:unavailable.append(dict(symbol=code,reasons=doc['quote']['reasons']))
        window=doc['calendar_windows'].get('365',{})
        index['instruments'].append(dict(symbol=code,name=meta['name'],exchange=meta['exchange'],kind=meta['kind'],unit=meta['unit'],
            quote=doc['quote'],source_fetch={k:meta.get(k) for k in ('last_successful_fetch_at','last_attempt_status')},
            coverage=doc['coverage'],status=meta.get('status','unavailable'),path=path,
            summary_365=dict(mean=window.get('price',{}).get('mean'),sample_std=window.get('price',{}).get('sample_std'),
                correlation_vnindex=window.get('benchmark',{}).get('pearson_correlation'),beta_vnindex=window.get('benchmark',{}).get('beta_on_vnindex'))))
        cached.pop(code,None);reader.csv_cache.pop(directory+'/prices/'+code+'.csv',None)
    index.update(ready_count=ready,unavailable_count=len(unavailable),unavailable=unavailable,
        source_checks=reader.json(directory+'/'+manifest['source_checks_path']))
    atomic_text(output/'vietnam/index.json',encode(clean(index)))
    return dict(stock_count=index['stock_count'],index_count=index['index_count'],ready_count=ready,unavailable_count=len(unavailable),counts=index['counts'],path='vietnam/index.json')


def finalize_index(stage):
    from .publication import encode
    from .build import atomic_text
    path=stage/'vietnam/index.json'
    if not path.exists():return
    index=json.loads(path.read_text(encoding='utf-8'))
    for item in index['instruments']:
        code=item['symbol'];require(SYMBOL.fullmatch(code) and item['path']==f'vietnam/assets/{code}.json','Unsafe stock reference')
        payload=(stage/item['path']).read_bytes();item.update(sha256=hashlib.sha256(payload).hexdigest(),bytes=len(payload))
    atomic_text(path,encode(index))


def register_catalog(output,context):
    from .publication import encode
    from .build import atomic_text
    if not (output/'vietnam/index.json').exists() or not (output/'catalog.json').exists():return
    index=json.loads((output/'vietnam/index.json').read_text(encoding='utf-8'))
    catalog=json.loads((output/'catalog.json').read_text(encoding='utf-8'))
    catalog['datasets']=[r for r in catalog['datasets'] if not r['id'].startswith('vn:')]
    for item in index['instruments']:
        catalog['datasets'].append(dict(id='vn:'+item['symbol'],name=item['name'],group='vietnam_prices',
            implementation_status='implemented' if item['coverage']['source_rows'] else 'source_unavailable',
            frequency='daily',data_kind='unadjusted_price',unit=item['unit'],exchange=item['exchange'],
            output=item['path'],history=item['path'],selector='history.rows',
            identity=dict(symbol=item['symbol'],exchange=item['exchange'],kind=item['kind']),
            source_timezone='Asia/Ho_Chi_Minh',source_fetch=item['source_fetch'],coverage=item['coverage'],
            purposes=dict(daily_close=item['quote']['ready'],verified_total_return=False,issuer_financials=False),
            source_urls=['https://dstock.vndirect.com.vn/'],
            fields=dict(close=dict(unit=item['unit'],ready=item['quote']['ready'],reasons=item['quote']['reasons']))))
    catalog['count']=len(catalog['datasets']);catalog['vietnam_price_count']=len(index['instruments'])
    atomic_text(output/'catalog.json',encode(catalog))
