"""Explicit-assumption research models, separate from reported observations."""
import math
import statistics
from datetime import date,timedelta


def mining_electricity_model(hashrate_th_s,efficiency_j_th,electricity_usd_kwh,subsidy_btc,fees_btc_day,blocks_day=144):
    parameters=locals().copy()
    if any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in parameters.values()):
        raise ValueError('Mining model requires finite nonnegative native-unit inputs')
    if blocks_day==0 or subsidy_btc*blocks_day+fees_btc_day==0:raise ValueError('Zero modeled bitcoin output')
    # TH/s × J/TH = J/s = W; W × 24 / 1000 = kWh/day.
    kwh_day=hashrate_th_s*efficiency_j_th*24/1000
    usd_day=kwh_day*electricity_usd_kwh
    btc_day=blocks_day*subsidy_btc+fees_btc_day
    return dict(model_id='mining_electricity_only/1',data_kind='model',assumptions=parameters,
        energy_kwh_day=kwh_day,electricity_usd_day=usd_day,modeled_btc_day=btc_day,electricity_usd_per_btc=usd_day/btc_day,
        formula='TH/s * J/TH * 24 / 1000 * USD/kWh / (blocks/day * BTC/block + BTC fees/day)',
        scope='Electricity only; excludes hardware, finance, cooling/PUE, downtime and pool fees. Not a spot fair value or universal breakeven.')


def realized_metrics(market_cap_usd,realized_cap_usd,supply_btc):
    if any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in (market_cap_usd,realized_cap_usd,supply_btc)):
        raise ValueError('Realized metrics require positive compatible native inputs')
    return dict(namespace='computed_same_provider/1',data_kind='model',mvrv=market_cap_usd/realized_cap_usd,
        realized_price_usd_btc=realized_cap_usd/supply_btc,mvrv_zscore=None,
        limitation='Inputs must share provider methodology and observation period; no Z-score without its specified historical denominator')


def hpg_native_ttm_bridge(datasets,now,assess):
    """Explicit reported-basis bridge; accounting-regime reconciliation pending."""
    result=dict(id='model:hpg_native_annual_ytd_bridge',data_kind='model',namespace='hpg_reported_basis_bridge/1',
        status='not_computable',result=None,lineage=[],missing_dependencies=[],ready_for_current_valuation=False,
        scope='Configured HPG consolidated VND: FY2025 plus nine months 2026 minus comparative nine months 2025. Raw reported-basis scenario; cross-regime restatement reconciliation remains required.')
    values={}
    for label,pid,fields in [('annual','vietnam_hpg_issuer_reviewed_annual',('net_revenue_vnd','net_profit_vnd','parent_profit_vnd','cfo_vnd')),
        ('quarter','vietnam_hpg_issuer_reviewed_quarter',tuple(k+'_'+p+'_vnd' for k in ('net_revenue','net_profit','parent_profit','cfo') for p in ('ytd','prior_ytd')))]:
        doc=datasets.get(pid)
        for field in fields:
            decision=assess(doc,field,now,dict(max_observation_age_days=800)) if doc else dict(ready=False,reasons=['dataset_unavailable'])
            expected='2025-12-31' if label=='annual' else '2025-09-30' if '_prior_ytd_' in field else '2026-09-30'
            if decision.get('ready') and (decision.get('period')!=expected or decision.get('unit')!='VND'):
                decision=dict(decision,ready=False,reasons=['native_ttm_period_or_unit_mismatch'])
            result['lineage'].append(dict(dataset=pid,field=field,decision=decision))
            if decision['ready']:values[(label,field)]=decision['value']
            else:result['missing_dependencies'].append(dict(dataset=pid,field=field,reasons=decision['reasons']))
    if result['missing_dependencies']:return result
    metrics={k+'_ttm_vnd':values[('annual',k+'_vnd')]+values[('quarter',k+'_ytd_vnd')]-values[('quarter',k+'_prior_ytd_vnd')] for k in ('net_revenue','net_profit','parent_profit','cfo')}
    result.update(status='computed_reported_basis_scenario',period='2026-09-30',result=dict(metrics,
        formula='native FY2025 + native nine-month 2026 - native comparative nine-month 2025',
        limitation='Annual and interim forms cite different Vietnamese accounting regimes; these arithmetic bridges are not a verified restated TTM or reported EPS. Parent profit excludes NCI; consolidated profit remains separate.'))
    return result


def bitview_realized_metrics(datasets,now,assess):
    """Recompute compatible ratios and a named historical population Z variant."""
    period=(now.date()-timedelta(days=1)).isoformat()
    result=dict(id='model:btc_bitview_realized_metrics',data_kind='model',
        namespace='computed_bitview_all_utxo/1',period=period,ready_for_current_valuation=False,
        scope='Bitview all-UTXO observations for the previous complete UTC day; LTH/STH partition uses 150 days, not 155',
        lineage=[],missing_dependencies=[],status='not_computable',result=None,
        ready_for_current_metrics=False)
    inputs={}
    for metric in ('market_cap','realized_cap','price','realized_price','mvrv','lth_supply','sth_supply','lth_realized_price','sth_realized_price'):
        pid='btc_bitview_'+metric;doc=datasets.get(pid)
        decision=assess(doc,'value',now,dict(period=period)) if doc else dict(ready=False,reasons=['dataset_unavailable'])
        result['lineage'].append(dict(parameter=metric,dataset=pid,field='value',decision=decision))
        if decision['ready']:inputs[metric]=decision['value']
        else:result['missing_dependencies'].append(dict(dataset=pid,field='value',reasons=decision['reasons']))
    core=('market_cap','realized_cap','realized_price','price','mvrv')
    if any(type(inputs.get(k)) not in (int,float) or inputs[k]<=0 for k in core):return result
    ratio=inputs['market_cap']/inputs['realized_cap']
    if not math.isclose(ratio,inputs['mvrv'],rel_tol=1e-6,abs_tol=1e-8):
        result['missing_dependencies'].append(dict(dataset='btc_bitview_mvrv',reasons=['same_provider_cap_ratio_disagrees_with_reported_mvrv']))
        return result
    supply=inputs['market_cap']/inputs['price']
    if not math.isclose(inputs['realized_cap']/supply,inputs['realized_price'],rel_tol=1e-6,abs_tol=1e-6):
        result['missing_dependencies'].append(dict(dataset='btc_bitview_realized_price',reasons=['same_provider_cap_price_supply_identity_mismatch']))
        return result
    values=dict(mvrv_computed=ratio,mvrv_reported=inputs['mvrv'],realized_price_usd_btc=inputs['realized_price'],
        implied_utxo_supply_btc=supply,mvrv_z_population_available_history=None,
        mvrv_formula='same-period Bitview market_cap / realized_cap',
        implied_supply_formula='same-period Bitview market_cap / price; provider all-UTXO valuation supply, not protocol issued supply',
        provider_cap_ratio_checks='MVRV and realized-price identities checked to relative tolerance 1e-6')
    records=[r for r in datasets['btc_bitview_market_cap']['observations'] if r['period']<=period]
    first=next((i for i,r in enumerate(records) if type(r['fields'].get('value')) in (int,float) and r['fields']['value']>0),None)
    history=records[first:] if first is not None else []
    dates=[date.fromisoformat(r['period']) for r in history]
    complete=bool(history) and dates[-1].isoformat()==period and all((b-a).days==1 for a,b in zip(dates,dates[1:]))
    complete=complete and all(type(r['fields'].get('value')) in (int,float) and r['fields']['value']>0 for r in history)
    complete=complete and all(not r.get('is_preliminary') and not r.get('field_issues',{}).get('value') for r in history)
    if complete and len(history)>=365:
        sd=statistics.pstdev(r['fields']['value'] for r in history)
        if sd>0:
            values['mvrv_z_population_available_history']=(inputs['market_cap']-inputs['realized_cap'])/sd
            values['z_denominator']=dict(formula='population standard deviation (ddof=0) of positive daily market cap from first priced observation through selected day',
                stddev_usd=sd,observations=len(history),first_period=history[0]['period'],last_period=history[-1]['period'],
                definition='No missing/nonpositive observation allowed after first priced day; pre-price zeros/nulls excluded',
                source_dataset='btc_bitview_market_cap',scope='Cumulative available priced history in this namespace; not a claim of Glassnode or Coin Metrics MVRV-Z equivalence')
    if values['mvrv_z_population_available_history'] is None:
        values['z_refusal']='Contiguous positive full priced market-cap history through the target day, at least 365 observations, and nonzero population deviation required'
    if all(k in inputs for k in ('lth_supply','sth_supply')):
        cohort_total=inputs['lth_supply']+inputs['sth_supply']
        values['cohort_total_utxo_supply_btc']=cohort_total
        values['cohort_partition_agrees_with_implied_utxo_supply']=math.isclose(cohort_total,supply,rel_tol=1e-6,abs_tol=1e-8)
        if cohort_total>0:
            values['lth_supply_share_pct']=100*inputs['lth_supply']/cohort_total
            values['sth_supply_share_pct']=100*inputs['sth_supply']/cohort_total
    result.update(status='computed_observed_metrics',ready_for_current_metrics=True,result=values)
    return result
