"""Check BTC/WTI timestamp and close samples against archived provider bytes.

This is a provenance/round-trip check of the same provider, not independent venue
or settlement verification. Run after pinning a public build or with --data-dir.
"""
import argparse
import json
import math
import sys
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from asset_stats.client import SnapshotSession
from asset_stats.publication import verify_current


def check(get):
    checks=[]
    for pid in ('bitcoin','wti'):
        evidence=get(f'source_evidence/{pid}.json')
        history=get(f'history/{pid}.json')
        original=json.loads(evidence['original_utf8_text'])['chart']['result'][0]
        meta=original['meta']
        assert meta['symbol']==history['asset']['symbol']==evidence['symbol']
        assert meta['currency']==history['asset']['currency']==evidence['currency']
        raw=dict(zip(original['timestamp'],original['indicators']['quote'][0]['close']))
        matched=[]
        for row in history['observations']:
            source=row.get('source_time_evidence') or {}
            epoch=source.get('provider_timestamp_unix')
            if source.get('payload_sha256')!=evidence['source_payload_sha256'] or epoch not in raw:continue
            timestamp=datetime.fromtimestamp(epoch,timezone.utc).isoformat()
            assert source['source_timestamp_utc']==timestamp
            assert datetime.fromtimestamp(epoch,ZoneInfo(source['source_timezone'])).date().isoformat()==row['date']
            close=raw[epoch]
            assert (close is None and row['close'] is None) or close is not None and row['close'] is not None and math.isclose(close,row['close'],rel_tol=1e-10,abs_tol=1e-10)
            assert row['bar_start_utc'] is None and row['bar_end_utc'] is None and row['is_closed'] is None
            matched.append(dict(date=row['date'],provider_timestamp_unix=epoch,source_timestamp_utc=timestamp,
                                stored_close=row['close'],provider_close=close))
        assert matched,'No matching original payload observations: '+pid
        checks.append(dict(asset=pid,symbol=meta['symbol'],provider_exchange_code=meta.get('exchangeName'),
                           source_timezone=meta['exchangeTimezoneName'],observations_checked=len(matched),
                           sample=matched[-1],status='matched_provider_payload; closure_unverified'))
    return dict(status='ok',scope='Same-provider original bytes, timestamp/date and rounded close; not independent settlement verification',checks=checks)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path)
    args=parser.parse_args()
    if args.data_dir:
        pointer,_=verify_current(args.data_dir)
        folder=args.data_dir/pointer['snapshot_path']
        get=lambda name:json.loads((folder/name).read_text(encoding='utf-8'))
        build_id=pointer['build_id']
    else:
        session=SnapshotSession()
        get=session.get;build_id=session.build_id
    print(json.dumps(dict(build_id=build_id,**check(get)),indent=2))


if __name__=='__main__':main()
