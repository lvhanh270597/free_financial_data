"""Explicit-assumption research models, separate from reported observations."""
import math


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
