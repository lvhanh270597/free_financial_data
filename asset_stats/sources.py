"""Read and validate upstream CSVs without changing source data."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import subprocess
from zoneinfo import ZoneInfo
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass
class Series:
    metadata: dict
    rows: list[dict]
    sources: list[dict]

    @property
    def id(self):
        return self.metadata["id"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)


def checked_keys(value, allowed, name):
    require(isinstance(value, dict), f"{name} must be an object")
    require(not set(value) - set(allowed), f"Unknown {name} keys: {sorted(set(value) - set(allowed))}")


def load_config(path):
    cfg = load_json(path)
    checked_keys(cfg, ("version", "upstream", "defaults", "market_data", "macro_data", "vietnam_data", "series", "derived_series"), "config")
    require(type(cfg.get("version")) is int and cfg["version"] == 1, "Require config version=1")
    upstream = cfg["upstream"]
    checked_keys(upstream, ("repository", "ref"), "upstream")
    require(isinstance(upstream.get("repository"), str) and re.fullmatch(r"[\w.-]+/[\w.-]+", upstream["repository"]),
            "upstream.repository must be owner/repo")
    require(isinstance(upstream.get("ref"), str) and re.fullmatch(r"[\w./-]+", upstream["ref"])
            and not upstream["ref"].startswith("-"), "Invalid upstream.ref")
    defaults = cfg["defaults"]
    window_keys = ("calendar_windows", "observation_windows", "sma_periods", "ema_periods", "correlation_calendar_windows")
    checked_keys(defaults, (*window_keys, "max_age_days", "min_tail_returns", "min_correlation_pairs", "exclude_quality_flags"), "defaults")
    for key in window_keys:
        values = defaults[key]
        require(isinstance(values, list) and values and all(type(n) is int and n >= 2 for n in values)
                and len(values) == len(set(values)), f"Invalid {key}")
    for key in ("max_age_days", "min_tail_returns", "min_correlation_pairs"):
        require(type(defaults[key]) is int and defaults[key] >= (0 if key == "max_age_days" else 2), f"Invalid {key}")
    require(isinstance(defaults["exclude_quality_flags"], list)
            and all(isinstance(flag, str) and flag for flag in defaults["exclude_quality_flags"]), "Invalid exclusion flags")
    market = cfg["market_data"]
    if 'vietnam_data' in cfg:
        checked_keys(cfg['vietnam_data'],('enabled','directory'),'vietnam_data')
        require(type(cfg['vietnam_data'].get('enabled')) is bool and isinstance(cfg['vietnam_data'].get('directory'),str),'Invalid Vietnam source configuration')
    if "macro_data" in cfg:
        macro = cfg["macro_data"]
        checked_keys(macro, ("enabled", "config", "directory"), "macro_data")
        require(type(macro.get("enabled")) is bool, "macro_data.enabled must be boolean")
        require(all(isinstance(macro.get(key), str) and macro[key] for key in ("config", "directory")), "Invalid macro paths")
    checked_keys(market, ("enabled", "config", "directory"), "market_data")
    require(type(market["enabled"]) is bool, "market_data.enabled must be boolean")
    for key in ("config", "directory"):
        require(isinstance(market.get(key), str) and bool(market[key]), f"Invalid market_data.{key}")
    require(isinstance(cfg["series"], list) and isinstance(cfg["derived_series"], list), "Series must be lists")
    ids = set()
    for item in cfg["series"] + cfg["derived_series"]:
        require(isinstance(item, dict), "Expected series object")
        pid = item.get("id")
        require(isinstance(pid, str) and re.fullmatch(r"[a-z][a-z0-9_]*", pid), f"Invalid series id: {pid}")
        require(pid not in {"con", "prn", "aux", "nul", *[f"com{i}" for i in range(1, 10)], *[f"lpt{i}" for i in range(1, 10)]},
                f"Reserved series id: {pid}")
        require(pid not in ids, f"Duplicate series id: {pid}")
        ids.add(pid)
        for key in ("name", "kind", "currency", "unit"):
            require(isinstance(item.get(key), str) and bool(item[key]), f"{pid}: missing {key}")
        require(item["kind"] in ("price", "signed_metric"), f"{pid}: invalid kind")
        require(type(item.get("annualization_periods")) is int and item["annualization_periods"] > 0,
                f"{pid}: invalid annualization_periods")
    for item in cfg["series"]:
        checked_keys(item, ("id", "name", "path", "symbol", "instrument_type", "kind", "currency", "unit", "annualization_periods",
                            "source_timezone", "fields", "price_fields", "price_aggregation", "required_values"), "series")
        require(isinstance(item.get("path"), str) and bool(item["path"]), f"{item['id']}: requires path")
        for key in ("symbol", "instrument_type", "source_timezone"):
            require(isinstance(item.get(key), str) and bool(item[key]), f"{item['id']}: requires {key}")
        require(isinstance(item.get("fields"), dict), f"{item['id']}: requires fields mapping")
        checked_keys(item["fields"], ("price", "open", "high", "low", "volume", "buy", "sell"), "fields")
        require(all(isinstance(v, str) and v for v in item["fields"].values()), "Invalid field name")
        if "price_fields" in item:
            require(item.get("price_aggregation") == "mean" and isinstance(item["price_fields"], list)
                    and len(item["price_fields"]) >= 2 and all(isinstance(v, str) and v for v in item["price_fields"]), "Invalid price aggregation")
        else:
            require("price" in item["fields"], f"{item['id']}: price field missing")
        require(isinstance(item.get("required_values", {}), dict), "Invalid required_values")
    for item in cfg["derived_series"]:
        checked_keys(item, ("id", "name", "left", "right", "operation", "kind", "currency", "unit", "annualization_periods"), "derived_series")
        require(item.get("operation") in ("ratio", "difference"), "Unknown derived operation")
        require(all(isinstance(item.get(k), str) and item[k] for k in ("left", "right")), "Derived dependencies missing")
    return cfg


def numeric(value):
    if value in (None, ""):
        return None
    require(not isinstance(value, bool), "Boolean numeric input")
    result = float(value)
    require(math.isfinite(result), f"Nonfinite input: {value!r}")
    return result


class Reader:
    def __init__(self, root):
        self.root = root.resolve()
        self.csv_cache = {}
        self.manifest = {}

    def path(self, relative):
        result = (self.root / relative).resolve()
        require(result.is_relative_to(self.root), f"Source path leaves input directory: {relative}")
        return result

    def payload(self, relative):
        target=self.path(relative)
        if not target.exists() and relative.endswith('.raw') and self.path(relative+'.parts.json').exists():
            descriptor=self.json(relative+'.parts.json');digest=descriptor['sha256'];chunks=[]
            require(descriptor.get('storage')=='concatenated_parts/1' and 0<descriptor['bytes']<=25_000_000 and 1<=len(descriptor['parts'])<=8,'Invalid original archive descriptor')
            require(target.name==digest+'.raw' and re.fullmatch('[a-f0-9]{64}',digest),'Invalid original archive identity')
            parent=relative.rsplit('/',1)[0]
            for i,part in enumerate(descriptor['parts']):
                require(part['path']==f'raw/{digest}.parts/{i:04}.bin','Unsafe original archive part path')
                require(type(part['bytes']) is int and 0<part['bytes']<=4_000_000,'Invalid original archive part size')
                chunk=self.payload(parent+'/'+digest+f'.parts/{i:04}.bin')
                require(len(chunk)==part['bytes'] and hashlib.sha256(chunk).hexdigest()==part['sha256'],'Original archive part hash/size mismatch')
                chunks.append(chunk)
            payload=b''.join(chunks)
            require(len(payload)==descriptor['bytes'] and hashlib.sha256(payload).hexdigest()==digest,'Original archive reconstruction mismatch')
        else:payload=target.read_bytes()
        self.manifest[relative] = dict(path=relative, sha256=hashlib.sha256(payload).hexdigest(), bytes=len(payload))
        return payload

    def csv(self, relative):
        if relative not in self.csv_cache:
            text = self.payload(relative).decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text), strict=True)
            require(reader.fieldnames and len(set(reader.fieldnames)) == len(reader.fieldnames), f"{relative}: bad CSV header")
            require("date" in reader.fieldnames, f"{relative}: missing date column")
            rows = list(reader)
            require(all(None not in row for row in rows), f"{relative}: malformed CSV row")
            self.csv_cache[relative] = reader.fieldnames, rows
        return self.csv_cache[relative]

    def json(self, relative):
        return json.loads(self.payload(relative), object_pairs_hook=unique_object)


def build_specs(cfg, reader):
    specs = [dict(item) for item in cfg["series"]]
    market = cfg["market_data"]
    if market["enabled"]:
        upstream = reader.json(market["config"])
        require(upstream.get("version") == 1 and isinstance(upstream.get("products"), list), "Unsupported upstream product config")
        for product in upstream["products"]:
            if not product.get("enabled", True):
                continue
            pid = product["id"]
            require(isinstance(pid, str) and re.fullmatch(r"[a-z][a-z0-9_]*", pid), f"Invalid upstream product id: {pid}")
            expected = dict(product_id=pid, **{key: product[key] for key in ("symbol", "instrument_type", "currency", "unit")},
                            provider=product["source"]["provider"])
            specs.append(dict(id=pid, name=product.get("name", pid), path=f"{market['directory'].rstrip('/')}/{pid}_daily.csv",
                              symbol=product["symbol"], instrument_type=product["instrument_type"], currency=product["currency"],
                              unit=product["unit"], kind="price", annualization_periods=365 if (
                                  product["instrument_type"] == "cryptocurrency" or product["source"].get("instrument_type") == "CRYPTOCURRENCY") else 252,
                              fields=dict(price="close", open="open", high="high", low="low", volume="volume", buy="buy", sell="sell"),
                              auto_price=True, expected_identity=expected))
            specs[-1]['provider_instrument_type']=product['source'].get('instrument_type')
    vietnam=cfg.get('vietnam_data',{})
    if vietnam.get('enabled') and reader.path(vietnam['directory']+'/manifest.json').exists():
        registry=reader.json(vietnam['directory']+'/manifest.json');item=registry['instruments'].get('VNINDEX',{})
        if registry.get('last_attempt_status')=='error':item=dict(item,last_attempt_status='error',last_attempt_at=registry.get('last_attempt_at'))
        if item.get('artifact'):
            require(item['artifact']['path']=='prices/VNINDEX.csv','Unsafe VN-Index artifact')
            specs.append(dict(id='vnindex',name='VN-Index',symbol='VNINDEX',instrument_type='vietnam_equity_index',
                currency='index_points',unit='index_point',kind='price',annualization_periods=252,source_timezone='Asia/Ho_Chi_Minh',
                path=vietnam['directory']+'/prices/VNINDEX.csv',fields=dict(price='close',open='open',high='high',low='low',volume='volume'),
                vietnam_index=True,vietnam_source=item,source_artifact_sha256=item['artifact']['sha256']))
    ids = [item["id"] for item in specs] + [item["id"] for item in cfg["derived_series"]]
    require(len(ids) == len(set(ids)), "Static, automatic and derived series IDs must be unique")
    return specs


def read_series(spec, reader, defaults, as_of):
    from .evidence import load_price_evidence
    provider_evidence=load_price_evidence(spec,reader)
    if spec.get('vietnam_index'):
        require(hashlib.sha256(reader.payload(spec['path'])).hexdigest()==spec['source_artifact_sha256'],'VN-Index CSV integrity failure')
    fields, raw_rows = reader.csv(spec["path"])
    required = set(spec["fields"].values()) | set(spec.get("price_fields", [])) | set(spec.get("required_values", {}))
    require(required <= set(fields), f"{spec['id']}: missing CSV columns {sorted(required - set(fields))}")
    rows, seen = [], set()
    for raw in raw_rows:
        day = date.fromisoformat(raw["date"])
        require(raw["date"] == day.isoformat() and day not in seen, f"{spec['id']}: invalid/duplicate date {day}")
        seen.add(day)
        if day > as_of:
            continue
        if spec.get('vietnam_index') and day>=as_of:continue
        for field, expected in spec.get("expected_identity", {}).items():
            require(raw.get(field) == expected, f"{spec['id']}: {field} differs from configured identity")
        if "symbol" in raw and spec.get("symbol"):
            require(raw["symbol"] == spec["symbol"], f"{spec['id']}: symbol differs from configured identity")
        values = {key: numeric(raw[column]) for key, column in spec["fields"].items()}
        if "price_fields" in spec:
            prices = [numeric(raw[column]) for column in spec["price_fields"]]
            values["price"] = sum(prices) / len(prices) if all(p is not None for p in prices) else None
        if spec.get("auto_price") and values["price"] is None and values.get("buy") is not None and values.get("sell") is not None:
            values["price"] = (values["buy"] + values["sell"]) / 2
        flags = [flag for flag in raw.get("quality_flags", "").split(";") if flag]
        if raw.get("is_carried") == "1":
            flags.append("carried_quote")
        reasons = [flag for flag in flags if flag in defaults["exclude_quality_flags"]]
        reasons += [f"{key}_not_{expected}" for key, expected in spec.get("required_values", {}).items() if raw[key] != expected]
        if values.get("price") is None:
            reasons.append("missing_price")
        if spec.get('vietnam_index') and values.get('price') is not None and values['price']<=0:
            reasons.append('nonpositive_index_level')
        if spec.get('vietnam_index') and 'preliminary_source_bar' in raw.get('flags','').split(';'):
            reasons.append('preliminary_source_bar')
        if values.get("buy") is not None and values.get("sell") is not None:
            require(values["buy"] <= values["sell"], f"{spec['id']}: bid exceeds ask on {day}")
        volume = values.get("volume")
        require(volume is None or volume >= 0, f"{spec['id']}: negative volume")
        eligible = not reasons
        low, high, close = values.get("low"), values.get("high"), values.get("price")
        op = values.get("open")
        ohlc_ok = eligible and all(v is not None for v in (low, high, close)) and low <= high and low <= close <= high
        if op is not None:
            ohlc_ok = ohlc_ok and low is not None and high is not None and low <= op <= high
        if low is not None and high is not None:
            if low > high:
                flags.append('low_above_high')
            else:
                if close is not None and not low <= close <= high:
                    flags.append('close_outside_daily_range')
                if op is not None and not low <= op <= high:
                    flags.append('open_outside_daily_range')
        elif any(value is not None for value in (low,high,op)):
            flags.append('incomplete_ohlc')
        source_timezone = raw.get("source_timezone") or spec.get("source_timezone")
        if source_timezone:
            ZoneInfo(source_timezone)
        if spec.get("source_timezone") and raw.get("source_timezone"):
            require(raw["source_timezone"] == spec["source_timezone"], f"{spec['id']}: source timezone differs from configured identity")
        rows.append(dict(date=day, value=values.pop("price", None), eligible=eligible, exclusion_reasons=reasons,
                         flags=sorted(set(flags)), ohlc_eligible=ohlc_ok, source_timezone=source_timezone,
                         source_url=raw.get("source_url") or raw.get("sjc_source_url"), quote_at=raw.get("quote_at") or raw.get("sjc_quote_at"),
                         **values))
        if spec.get('vietnam_index'):rows[-1]['source_url']=spec['vietnam_source'].get('source_url')
        if provider_evidence:
            rows[-1]['source_time_evidence']=provider_evidence['observations'].get(day.isoformat())
            if rows[-1]['source_time_evidence']:
                require(rows[-1]['source_timezone']==rows[-1]['source_time_evidence']['source_timezone'],'CSV/evidence timezone mismatch')
        if spec["id"] == "sjc_premium_mid_pct":
            rows[-1]["component_observations"] = {
                "gold_world": dict(date=raw.get("world_date") or None, symbol=raw.get("world_symbol"), value=numeric(raw.get("world_close_usd_per_oz")),
                                   unit="USD_per_troy_ounce", quality_flags=raw.get("world_quality_flags", "").split(";") if raw.get("world_quality_flags") else [], source_url=raw.get("world_source_url")),
                "usdvnd": dict(date=raw.get("fx_date") or None, value=numeric(raw.get("usdvnd_close")), unit="VND_per_USD",
                               quality_flags=raw.get("fx_quality_flags", "").split(";") if raw.get("fx_quality_flags") else [], source_url=raw.get("fx_source_url")),
                "sjc_mid": dict(date=day.isoformat(), value=numeric(raw.get("sjc_mid_vnd_per_luong")), unit="VND_per_luong", quote_at=raw.get("sjc_quote_at") or None)}
            rows[-1]["comparison_cutoff"] = raw.get("comparison_cutoff") or None
    rows.sort(key=lambda row: row["date"])
    require(bool(rows), f"{spec['id']}: no observations on/before {as_of}")
    metadata = {key: spec.get(key) for key in ("id", "name", "symbol", "instrument_type", "currency", "unit", "kind", "annualization_periods")}
    metadata["price_basis"] = "bid_ask_midpoint" if "price_fields" in spec or spec.get("auto_price") and any(
        raw.get("close") in (None, "") for raw in raw_rows) else "source_field"
    metadata["input_fields"] = spec.get("price_fields") or [spec["fields"].get("price")]
    if spec["id"] == "sjc_premium_mid_pct":
        metadata.update(components=["sjc_mid", "gold_world", "usdvnd"],
                        formula="100*(sjc_mid_vnd_per_luong/(world_close_usd_per_oz*usdvnd_close*37.5/31.1034768)-1)",
                        alignment_note="World/FX observations must have completed before comparison_cutoff; component dates and flags are preserved")
    if provider_evidence:
        metadata['provider_benchmark_evidence']={key:provider_evidence['provider_metadata'].get(key) for key in ('symbol','exchangeName','fullExchangeName','instrumentType','currency','exchangeTimezoneName','regularMarketTime','currentTradingPeriod','underlyingSymbol','expireDate')}
        metadata['source_evidence_path']=provider_evidence['public_evidence_path']
    item=Series(metadata, rows, [reader.manifest[spec["path"]]])
    item.provider_evidence=provider_evidence
    return item


def derive_series(spec, series):
    left, right = series[spec["left"]], series[spec["right"]]
    require(left.metadata["currency"] == right.metadata["currency"], f"{spec['id']}: input currencies differ")
    if spec["operation"] == "difference":
        require(left.metadata["unit"] == right.metadata["unit"], f"{spec['id']}: input units differ")
    if spec["id"] == "gold_silver_ratio":
        require(left.metadata["unit"] == right.metadata["unit"] == "troy_ounce", "GSR requires both quotes per troy ounce")
    lrows, rrows = ({row["date"]: row for row in item.rows} for item in (left, right))
    rows = []
    for day in sorted(lrows.keys() & rrows.keys()):
        lrow, rrow = lrows[day], rrows[day]
        lv, rv = lrow["value"], rrow["value"]
        eligible = lrow["eligible"] and rrow["eligible"] and lv is not None and rv is not None
        value = None
        if eligible:
            if spec["operation"] == "ratio":
                eligible = rv > 0 and lv > 0
                if eligible:
                    value = lv / rv
            else:
                value = lv - rv
        flags = [f"left:{flag}" for flag in lrow["flags"]] + [f"right:{flag}" for flag in rrow["flags"]]
        rows.append(dict(date=day, value=value, eligible=eligible, flags=flags, ohlc_eligible=False,
                         exclusion_reasons=[] if eligible else ["invalid_or_excluded_component"],
                         component_values={left.id: lv, right.id: rv},
                         source_timezone=None, source_url=None, quote_at=None))
    require(any(row["value"] is not None for row in rows), f"{spec['id']}: no usable common dates")
    metadata = {key: spec.get(key) for key in ("id", "name", "currency", "unit", "kind", "annualization_periods")}
    metadata.update(symbol=f"{left.id}/{right.id}" if spec["operation"] == "ratio" else f"{left.id}-{right.id}",
                    instrument_type="derived_" + spec["operation"], price_basis="same_calendar_label_no_fill",
                    formula=f"{left.id} / {right.id}" if spec["operation"] == "ratio" else f"{left.id} - {right.id}",
                    components=[left.id, right.id], alignment_note="Exact date labels; source daily closes may occur at different times.")
    sources = {source["path"]: source for source in left.sources + right.sources}
    return Series(metadata, rows, list(sources.values()))


def git_metadata(root):
    def run(*args):
        try:
            result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
        except OSError:
            return None
        return result.stdout.strip() if result.returncode == 0 else None
    commit = run("rev-parse", "HEAD")
    dirty = run("status", "--porcelain") if commit else None
    return dict(commit=commit, working_tree_dirty=bool(dirty) if dirty is not None else None)
