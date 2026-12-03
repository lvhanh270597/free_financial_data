"""Pinned field reader with a replayable archive; never auto-accept a refusal."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from asset_stats.client import SnapshotSession


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset',nargs='?',default='cboe_vix')
    parser.add_argument('field',nargs='?',default='close')
    parser.add_argument('--cache-dir',type=Path)
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--period')
    parser.add_argument('--accept-kind',action='append')
    parser.add_argument('--allow-forecast',action='store_true')
    parser.add_argument('--allow-preliminary',action='store_true')
    parser.add_argument('--completed-sessions',type=int)
    args=parser.parse_args()
    session=SnapshotSession.from_archive(args.archive) if args.archive else SnapshotSession(cache_dir=args.cache_dir)
    policy={}
    if args.period:policy['period']=args.period
    if args.accept_kind:policy['allowed_data_kinds']=args.accept_kind
    if args.allow_forecast:policy['allow_forecast']=True
    if args.allow_preliminary:policy['allow_preliminary']=True
    if args.completed_sessions:policy['required_completed_sessions']=args.completed_sessions
    doc,decision=session.research(args.dataset,args.field,policy)
    print(json.dumps(dict(build_id=session.build_id,dataset=args.dataset,decision=decision,
        provenance=doc.get('source_fetch'),archive=str(session.folder) if session.folder else None),ensure_ascii=False,indent=2))
    return 0 if decision['ready'] else 2


if __name__=='__main__':raise SystemExit(main())
