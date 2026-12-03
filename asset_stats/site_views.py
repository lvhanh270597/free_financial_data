"""Market projections for HTML only; canonical data artifacts are never changed."""
import json
import math
import re
import statistics
from datetime import datetime,timedelta,timezone,date
from pathlib import Path
from zoneinfo import ZoneInfo

from .readiness import evaluate
from .research import assess_field
from .sources import require


def load_markets(path):
    cfg=json.loads(path.read_text(encoding='utf-8'));require(cfg.get('version')==1,'Unsupported market configuration')
    seen=set();assets=set()
    for market in cfg['markets']:
        require(re.fullmatch(r'[a-z][a-z0-9_]{1,40}',market['id']) and market['id'] not in seen,'Unsafe/duplicate market id')
        require(market['page']==market['id'],'Market page must match its stable id');seen.add(market['id'])
        for asset in market['assets']:
            require(re.fullmatch(r'[a-z][a-z0-9_]{1,60}',asset) and asset not in assets,'Unsafe/duplicate market asset');assets.add(asset)
    return cfg


def unit(meta):
    if meta.get('currency')=='index_points':return 'điểm'
    if meta.get('currency')=='percentage_points':return 'điểm %'
    if meta.get('currency')=='ratio':return 'tỷ lệ'
    names=dict(troy_ounce='oz t',pound='lb',barrel='thùng',luong='lượng')
    return meta.get('currency','')+' / '+names.get(meta.get('unit'),meta.get('unit','đơn vị'))


def refusal_codes(decision):
    return [r['code'] if isinstance(r,dict) else r for r in decision.get('refusals',[])]


def oldest_fetch(source):
    if source.get('components'):
        times=[oldest_fetch(child) for child in source['components'].values()]
        return min(times) if times and all(times) else None
    return source.get('last_successful_fetch_at')


class SiteViews:
    def __init__(self,data,stats,chart,macro,cfg,now=None):
        self.data=Path(data);self.stats=stats;self.chart=chart;self.macro=macro or {};self.cfg=cfg
        self.now=now or datetime.now(timezone.utc);self.docs={}
        self.skill=self.read('skill_inputs.json',{}).get('assets',{})
        self.macro_skill=self.read('macro_skill_inputs.json',{}).get('indicators',{})
        self.index={}
        for pid,s in stats['assets'].items():
            parent=next((m for m in cfg['markets'] if pid in m['assets']),None)
            self.index[pid]=dict(id=pid,label=s['asset'].get('name',pid),symbol=s['asset'].get('symbol',pid),
                unit=unit(s['asset']),market=parent['id'] if parent else 'macro',market_page=(parent['page'] if parent else 'macro')+'.html')
        for pid,item in cfg.get('asset_overrides',{}).items():
            self.index[pid]=dict(item,id=pid,market_page=item['market']+'.html')

    def read(self,name,default=None):
        path=self.data/name
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

    def doc(self,pid):
        require(re.fullmatch(r'[a-z][a-z0-9_]{1,100}',pid),'Unsafe UI dataset id')
        if pid not in self.docs:
            doc=self.read('datasets/'+pid+'.json')
            if doc:
                require(doc.get('dataset',{}).get('id')==pid,'UI research dataset identity mismatch')
                if self.stats.get('build_id'):require(doc.get('build_id')==self.stats['build_id'],'UI research dataset belongs to another build')
            self.docs[pid]=doc
        return self.docs[pid]

    def research(self,pid,field,label,policy=None,note=''):
        doc=self.doc(pid)
        if not doc:return dict(label=label,value=None,ready=False,reasons=['source_field_missing'],unit='',period=None,note=note)
        d=assess_field(doc,field,self.now,policy)
        return dict(label=label,value=d['value'],ready=d['ready'],reasons=d['reasons'],unit=d['unit'],period=d['period'],
            evaluated_at=d['evaluated_at'],source_timezone=doc['dataset'].get('source_timezone','UTC'),
            max_observation_age_days=d['policy']['max_observation_age_days'],max_fetch_age_days=d['policy']['max_fetch_age_days'],
            last_successful_fetch_at=doc.get('source_fetch',{}).get('last_successful_fetch_at'),
            source_url=doc['dataset']['urls'][0],download='data/datasets/'+pid+'.json',note=note,
            dataset_id=pid,field=field)

    def macro_card(self,pid,label):
        full=self.macro.get('indicators',{}).get(pid,{})
        item=self.macro_skill.get(full.get('indicator',{}).get('code') or pid)
        if not item:return dict(label=label,value=None,ready=False,reasons=['source_field_missing'],unit='',period=None)
        d=evaluate(item,self.now,purpose='macro_level',macro=True)
        return dict(label=label,value=d.get('approved_value') if d['ready_for_use'] else None,ready=d['ready_for_use'],
            reasons=refusal_codes(d),unit=item.get('indicator',{}).get('unit',''),period=d.get('observation_date'),
            max_observation_age_days=item.get('indicator',{}).get('max_age_days',90),max_fetch_age_days=3,
            last_successful_fetch_at=oldest_fetch(item.get('quality',{}).get('source_fetch',{})),
            source_url=full.get('provenance',{}).get('source_url') or item.get('indicator',{}).get('source_url'),download='data/macro.json',note=full.get('indicator',{}).get('name',pid))

    def drivers(self,market,asset_id=None):
        cards=[]
        for definition in market.get('drivers',[]):
            if market['id']=='crypto' and asset_id=='ethereum' and definition['id'].startswith(('btc_','bitcoin_')):continue
            if market['id']=='crypto' and asset_id=='bitcoin' and definition['id'].startswith('eth_'):continue
            if definition['kind']=='macro':card=self.macro_card(definition['id'],definition['label'])
            else:
                policy={}
                if definition.get('required_unit'):policy['required_unit']=definition['required_unit']
                if definition.get('previous_utc_day'):policy['period']=(self.now.date()-timedelta(days=1)).isoformat()
                if definition.get('previous_native_session'):
                    doc=self.doc(definition['id'])
                    day=self.now.astimezone(ZoneInfo((doc or {}).get('dataset',{}).get('source_timezone','UTC'))).date().isoformat()
                    previous=[r['period'] for r in (doc or {}).get('observations',[]) if r['period']<day]
                    if previous:policy['period']=previous[-1]
                card=self.research(definition['id'],definition['field'],definition['label'],policy,definition.get('note',''))
            card['display_multiplier']=definition.get('display_multiplier',1)
            card['display_unit']=definition.get('display_unit',card.get('unit',''))
            cards.append(card)
        return cards

    def asset(self,pid,full=False):
        meta=self.index[pid]
        if pid=='hpg':return self.hpg(full)
        s=self.stats['assets'].get(pid,{})
        item=self.skill.get(pid)
        if item:d=evaluate(item,self.now)
        else:d=dict(ready_for_use=False,approved_value=None,refusals=['source_field_missing'])
        latest=s.get('latest_source_observation') or s.get('latest') or {}
        quote=dict(label=meta['label'],ready=d['ready_for_use'],value=d.get('approved_value') if d['ready_for_use'] else None,
            period=d.get('observation_date') or latest.get('date'),unit=meta['unit'],reasons=refusal_codes(d),
            max_observation_age_days=(item or {}).get('quality',{}).get('freshness',{}).get('max_age_days',7),max_fetch_age_days=3,
            last_successful_fetch_at=oldest_fetch((item or {}).get('quality',{}).get('source_fetch',{})),
            source_url=latest.get('source_url'),download='data/assets/'+pid+'.json',source_timezone=latest.get('source_timezone','UTC'))
        p=self.chart.get('series',{}).get(pid,{}).get('points',[])
        out=dict(meta,quote=quote,points=p if full else p[-90:],change_pct=latest.get('return_from_previous_observation_pct'),
            change_gap_days=latest.get('return_gap_calendar_days'),description=f"{meta['symbol']} · {meta['unit']}",
            coverage=s.get('coverage',{}),stats_rows=[],risk=[],indicators=[],source_note='Giá và thống kê theo các quan sát thực có; giữ đúng benchmark của nguồn.')
        if full:
            for days in ('30','60','365'):
                w=s.get('calendar_windows',{}).get(days,{})
                out['stats_rows'].append(dict(days=int(days),**{k:w.get('price',{}).get(k) for k in ('count','mean','min','max','sample_std')},
                    complete=w.get('full_history_available',False),first=w.get('requested_start'),last=w.get('end_date')))
            w=s.get('calendar_windows',{}).get('365',{})
            out['risk']=[dict(label='Biến động năm hóa',value=w.get('returns',{}).get('annualized_log_volatility_pct'),unit='%'),
                dict(label='Drawdown lớn nhất',value=w.get('drawdown',{}).get('max_drawdown_pct'),unit='%'),
                dict(label='VaR lịch sử 95%',value=w.get('returns',{}).get('historical_var95_loss_pct'),unit='%')]
            out['technical']=s.get('technical',{});out['momentum']=s.get('momentum',{})
        return out

    def hpg(self,full=False):
        meta=self.index['hpg'];doc=self.doc(meta['dataset']);rows=(doc or {}).get('observations',[])
        day=self.now.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat()
        past=[r for r in rows if r['period']<day]
        selected=past[-1] if past else None
        quote=self.research(meta['dataset'],'close_vnd','Hòa Phát',dict(required_unit='VND_per_share',**({'period':selected['period']} if selected else {})),
            'Phiên trước gần nhất trong dữ liệu; phiên sơ bộ và chênh lệch giá giữa nguồn bị loại.')
        if selected is None:
            quote.update(ready=False,value=None,reasons=quote['reasons']+['no_completed_native_session'])
        quote['unit']=meta['unit']
        points=[]
        for row in rows:
            value=row['fields'].get('close_vnd')
            eligible=(doc or {}).get('field_coverage',{}).get('close_vnd',{}).get('unit')=='VND_per_share' and type(value) in (int,float) and math.isfinite(value) and not row.get('is_preliminary') and not row.get('field_issues',{}).get('close_vnd') and row['period']<day
            points.append([row['period'],value if eligible else None])
        out=dict(meta,quote=quote,points=points if full else points[-90:],change_pct=None,
            description='HPG · HOSE · Giá VND/cổ phiếu đã kiểm tra thang giá; giữ khoảng trống và trạng thái sơ bộ.',
            stats_rows=[],risk=[],indicators=[],source_note='Giá điều chỉnh và định giá TTM chưa được xác minh đầy đủ.')
        if full and selected:
            end=date.fromisoformat(selected['period'])
            for days in (30,60,365):
                start=(end-timedelta(days=days-1)).isoformat()
                values=[v for d,v in points if start<=d<=selected['period'] and v is not None]
                out['stats_rows'].append(dict(days=days,count=len(values),mean=statistics.fmean(values) if values else None,
                    min=min(values) if values else None,max=max(values) if values else None,
                    sample_std=statistics.stdev(values) if len(values)>1 else None,
                    complete=bool(points) and points[0][0]<=start,first=start,last=selected['period']))
            out['stats_scope']='Thống kê mô tả giá hợp lệ theo ngày lịch, VND/cổ phiếu; chưa năm hóa rủi ro.'
        return out

    def market(self,definition):
        return dict(definition,asset_views=[self.asset(pid,full=True) for pid in definition['assets'] if pid in self.index],
            drivers=self.drivers(definition))

    def asset_detail(self,pid):
        view=self.asset(pid,full=True)
        market=next((m for m in self.cfg['markets'] if m['id']==view['market']),None)
        view['drivers']=self.drivers(market,pid) if market else []
        view['market_label']=market['label'] if market else 'Bối cảnh vĩ mô'
        return view
