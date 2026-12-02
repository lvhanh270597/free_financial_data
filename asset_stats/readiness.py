"""Versioned current-use policies; raw/history validity is never freshness approval."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json

VN = timezone(timedelta(hours=7))
DEFAULT_POLICY = dict(id='daily_context/1', max_source_age_days=3, allow_daily_community=False)


def day_of(now):
    return now.astimezone(VN).date() if isinstance(now,datetime) else now


def normalize_fetch(evidence, now):
    item = dict(evidence)
    components = item.get('components')
    if components:
        item['components'] = {pid:normalize_fetch(value,now) for pid,value in components.items()}
        item['status'] = 'ready' if all(v['status']=='ready' for v in item['components'].values()) else 'component_not_ready'
        item['freshness_status'] = item['status']
        return item
    fetched = item.get('last_successful_fetch_at')
    attempt = item.get('last_attempt_status') or ('success' if item.get('status') in ('ok','success') else 'error' if item.get('status')=='error' else 'unknown')
    item.update(last_attempt_status=attempt,last_attempt_at=item.get('last_attempt_at'),last_successful_fetch_at=fetched)
    age,seconds = None,None
    try:
        instant = datetime.fromisoformat(fetched.replace('Z','+00:00'))
        if instant.tzinfo is None:
            raise ValueError('Missing timezone')
        age = (day_of(now)-instant.astimezone(VN).date()).days
        seconds = (now-instant).total_seconds() if isinstance(now,datetime) else None
    except (ValueError,TypeError,AttributeError):
        pass
    state = ('unknown' if age is None else 'future' if age<0 or seconds is not None and seconds < -60
             else 'stale' if age>3 or seconds is not None and seconds>3*86400 else 'within_age_limit')
    item.update(age_calendar_days=age,fetch_age_calendar_days=age,age_seconds=seconds,freshness_status=state,
                status='attempt_failed' if attempt in ('error','failure') else 'ready' if state=='within_age_limit' and attempt=='success' else state)
    return item


def fetch_refusals(evidence, now, maximum=3, prefix='source'):
    failures=[]
    components=evidence.get('components') or {}
    if components:
        for pid,child in components.items():
            failures.extend(fetch_refusals(child,now,maximum,prefix+'/'+pid))
        return failures
    current=normalize_fetch(evidence,now)
    if current['last_attempt_status']!='success':
        failures.append(dict(code='source_attempt_not_successful',field=prefix,reason=current['last_attempt_status']))
    age=current.get('age_calendar_days')
    seconds=current.get('age_seconds')
    if age is None or age<0 or age>maximum or seconds is not None and not -60<=seconds<=maximum*86400:
        failures.append(dict(code='source_fetch_not_fresh',field=prefix,reason=current['freshness_status']))
    return failures


def evaluate(item, now, policy=None, purpose='daily_price', *, macro=False):
    policy=dict(DEFAULT_POLICY,**(policy or {}))
    expected_keys=('symbol','instrument_type','currency','unit','code','source_type','frequency','source_timezone')
    allowed={'id','max_source_age_days','max_observation_age_days','allow_daily_community','require_closed_bar'}|{'expected_'+key for key in expected_keys}
    if set(policy)-allowed or type(policy['allow_daily_community']) is not bool or type(policy['max_source_age_days']) is not int or policy['max_source_age_days']<0:
        raise ValueError('Invalid readiness policy')
    if ('max_observation_age_days' in policy and (type(policy['max_observation_age_days']) is not int or policy['max_observation_age_days']<0)
            or 'require_closed_bar' in policy and type(policy['require_closed_bar']) is not bool
            or not isinstance(policy['id'],str) or not policy['id']
            or purpose not in (('macro_level',) if macro else ('daily_price','atr14','intraday_quote'))):
        raise ValueError('Invalid readiness policy or purpose')
    q=item.get('quality',{})
    meta=item.get('indicator',{}) if macro else item.get('asset',item)
    source=q.get('source_fetch',{})
    refusals=fetch_refusals(source,now,policy['max_source_age_days'])
    for issue in q.get('observation',{}).get('issues',[]):
        if issue.get('severity')=='error' and set(issue.get('affected_fields',[]))&{'value','daily_price','benchmark','unit','unclassified'}:
            refusals.append(dict(code=issue['code'],field='observation',reason=issue['reason']))
    for pid,component in q.get('freshness',{}).get('component_observations',{}).items():
        try:
            component_age=(day_of(now)-date.fromisoformat(component['observation_period'])).days
            if not 0<=component_age<=component['max_age_days']:raise ValueError('stale')
        except (ValueError,TypeError):
            refusals.append(dict(code='component_observation_not_fresh',field=pid,reason='Component native source period fails its age guard'))
    if macro:
        period=item.get('target_period') or item.get('coverage',{}).get('last_source_period')
        value=item.get('target_value') if meta.get('source_type')=='computed' else item.get('coverage',{}).get('latest_source_period_value')
        valid=value is not None and not item.get('missing_dependencies') and item.get('status')!='error'
        maximum=policy.get('max_observation_age_days',meta.get('max_age_days',14))
    else:
        last=item.get('latest_source_observation',{})
        period=last.get('date')
        valid=q.get('input_eligibility',q.get('usability',{})).get('daily_price',False)
        maximum=policy.get('max_observation_age_days',q.get('freshness',{}).get('max_age_days',7))
        flags=last.get('quality_flags',[])
        for pid,component in q.get('component_input_context',{}).items():
            if not component['eligible']:
                refusals.append(dict(code='component_input_ineligible',field=pid,reason='Required component is missing or excluded'))
            if 'community_daily_no_quote_time' in component.get('quality_flags',[]) and not policy['allow_daily_community']:
                refusals.append(dict(code='source_policy_not_accepted',field=pid,reason='Component community source requires explicit acceptance'))
            try:
                component_age=(day_of(now)-date.fromisoformat(component['observation_date'])).days
                if not 0<=component_age<=min(maximum,component['max_age_days']):raise ValueError('age')
            except (ValueError,TypeError):
                refusals.append(dict(code='component_observation_not_fresh',field=pid,reason='Required component period fails age guard'))
        if 'community_daily_no_quote_time' in flags and not policy['allow_daily_community']:
            refusals.append(dict(code='source_policy_not_accepted',field='daily_price',reason='community_daily_requires_explicit_policy_acceptance'))
        if purpose=='atr14' and q.get('indicator_availability',{}).get('atr14_wilder',{}).get('status')!='available':
            refusals.append(dict(code='indicator_unavailable',field='atr14',reason='See technical.availability.atr14_wilder'))
        if purpose=='atr14' and not q.get('indicator_availability',{}).get('atr14_wilder',{}).get('daily_sampling_eligible',False):
            refusals.append(dict(code='indicator_daily_sampling_unverified',field='atr14',reason='Numerical ATR on native rows does not certify daily/session coverage'))
        if purpose=='intraday_quote':
            refusals.append(dict(code='intraday_not_certified',field='quote_at',reason='Daily dataset does not certify an intraday quote'))
        if policy.get('require_closed_bar') and last.get('is_closed') is not True:
            refusals.append(dict(code='bar_close_not_confirmed',field='is_closed',reason='Source does not confirm bar closure'))
    if not valid:
        refusals.append(dict(code='latest_input_unavailable',field='value' if macro else purpose,reason='Latest target/source period is missing, excluded or not accepted'))
    try:
        age=(day_of(now)-date.fromisoformat(period)).days
        if not 0<=age<=maximum:
            raise ValueError('Outside observation-age policy')
    except (ValueError,TypeError):
        refusals.append(dict(code='observation_not_fresh',field='observation_period',reason='Missing, stale or future period'))
    for key in expected_keys[:-1]:
        expected=policy.get('expected_'+key)
        if expected is not None and meta.get(key)!=expected:
            refusals.append(dict(code='benchmark_mismatch',field=key,reason=f'Expected {expected}'))
    timezone_expected=policy.get('expected_source_timezone')
    if timezone_expected is not None and not macro and item.get('latest_source_observation',{}).get('source_timezone')!=timezone_expected:
        refusals.append(dict(code='timezone_mismatch',field='source_timezone',reason='Source timezone differs from policy'))
    approved=value if macro else q.get('indicator_availability',{}).get('atr14_wilder',{}).get('value') if purpose=='atr14' else item.get('latest_source_observation',{}).get('value')
    return dict(ready_for_use=not refusals,approved_value=approved if not refusals else None,evaluated_at=now.isoformat(),
                policy_sha256=hashlib.sha256(json.dumps(policy,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
                policy_id=policy['id'],purpose=purpose,scope='current_target_period' if macro else 'latest_source_observation',
                observation_date=period,refusals=refusals,
                policy=policy,warning='This policy is daily-context readiness, not verified intraday execution or point-in-time availability')
