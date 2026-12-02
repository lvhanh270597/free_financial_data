"""Validate provider timestamp evidence against archived bytes, without inferring closure."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

from .sources import require


def load_price_evidence(spec,reader):
    if not spec.get('auto_price'):
        return None
    directory=str(PurePosixPath(spec['path']).parent)
    path=f"{directory}/{spec['id']}_metadata.json"
    if not reader.path(path).exists():
        return None
    metadata=reader.json(path)
    for key in ('symbol','currency','unit','instrument_type'):
        require(metadata.get(key)==spec[key],f'Provider evidence identity mismatch: {key}')
    cache=getattr(reader,'provider_payload_cache',{})
    reader.provider_payload_cache=cache

    def payload(relative,digest):
        key=f'{directory}/{relative}'
        if key not in cache:
            raw=reader.payload(key)
            require(hashlib.sha256(raw).hexdigest()==digest,'Provider payload hash mismatch')
            result=json.loads(raw)['chart']['result'][0]
            require(result['meta']['symbol']==spec['symbol'] and result['meta']['currency']==spec['currency'],'Raw provider benchmark mismatch')
            if spec.get('provider_instrument_type'):
                require(result['meta']['instrumentType']==spec['provider_instrument_type'],'Raw provider instrument type mismatch')
            times={timestamp:i for i,timestamp in enumerate(result['timestamp'])}
            cache[key]=(raw,result,times)
        return cache[key]

    original,result,_=payload(metadata['payload_path'],metadata['payload_sha256'])
    metadata['public_evidence_path']=f"source_evidence/{spec['id']}.json"
    for day,item in metadata['observations'].items():
        _,raw,times=payload(item['payload_path'],item['payload_sha256'])
        timestamp=item['provider_timestamp_unix']
        require(timestamp in times,'Evidence timestamp absent from original payload')
        expected=datetime.fromtimestamp(timestamp,timezone.utc).isoformat()
        require(item['source_timestamp_utc']==expected,'Source timestamp differs from raw epoch')
        require(datetime.fromtimestamp(timestamp,ZoneInfo(item['source_timezone'])).date().isoformat()==day,'Provider timestamp/date label mismatch')
    metadata['_original_payload_utf8']=original.decode('utf-8')
    return metadata


def export_source_evidence(series,output,context):
    from .build import atomic_text
    from .publication import encode
    for pid,item in series.items():
        evidence=getattr(item,'provider_evidence',None)
        if not evidence:continue
        atomic_text(output/evidence['public_evidence_path'],encode(dict(**context,
            provider=evidence['provider'],symbol=evidence['symbol'],currency=evidence['currency'],unit=evidence['unit'],
            retrieved_at=evidence['last_successful_fetch_at'],request_url=evidence['request_url'],
            source_payload_sha256=evidence['payload_sha256'],original_utf8_text=evidence['_original_payload_utf8'],
            semantic_limit='Provider timestamps are preserved; bar boundaries/closure are not inferred from midnight or 24-hour addition')))
