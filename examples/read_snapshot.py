"""Pinned assessment session with field-specific readiness; Python stdlib only."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from asset_stats.client import SnapshotSession


def inputs():
    session=SnapshotSession()
    return session.build_id,{name:session.get(name) for name in ('skill_inputs.json','macro_skill_inputs.json')}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache-dir',type=Path)
    parser.add_argument('--asset',default='bitcoin')
    parser.add_argument('--macro',default='DFII10')
    args=parser.parse_args()
    session=SnapshotSession(cache_dir=args.cache_dir)
    session.get('source_manifest.json')
    price,pready=session.price(args.asset)
    macro,mready=session.macro(args.macro)
    print(json.dumps(dict(build_id=session.build_id,price=price.get('price'),raw_price=price.get('raw_latest_value'),
        price_readiness=pready,macro_value=macro.get('latest',{}).get('value'),macro_readiness=mready),ensure_ascii=True,indent=2))


if __name__=='__main__':main()
