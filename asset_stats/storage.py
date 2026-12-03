"""Losslessly pack retained snapshots; current JSON/CSV aliases stay unchanged."""
import argparse
import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path

from .publication import BUILD_ID,pack_snapshots,verify_current,read_snapshot_payload,encode
from .sources import require


def directory_bytes(root):
    return sum(path.stat().st_size for path in root.rglob('*') if path.is_file())


def migrate(data_dir):
    data_dir=Path(data_dir).resolve()
    pointer,manifest=verify_current(data_dir)
    before=directory_bytes(data_dir)
    aliases={entry['path']:hashlib.sha256((data_dir/entry['path']).read_bytes()).hexdigest() for entry in manifest['files']}
    manifests={folder.name:(folder/'output_manifest.json').read_bytes() for folder in (data_dir/'snapshots').iterdir()
        if folder.is_dir() and BUILD_ID.fullmatch(folder.name)}
    packed=pack_snapshots(data_dir)
    require(packed['build_id']==pointer['build_id'] and packed['manifest_sha256']==pointer['manifest_sha256'],'Storage migration changed pinned data identity')
    for name,digest in aliases.items():require(hashlib.sha256((data_dir/name).read_bytes()).hexdigest()==digest,'Current alias changed: '+name)
    verified=0
    for build,raw in manifests.items():
        folder=data_dir/'snapshots'/build
        require((folder/'output_manifest.json').read_bytes()==raw,'Historical manifest changed: '+build)
        for entry in json.loads(raw)['files']:
            require(hashlib.sha256(read_snapshot_payload(folder,entry)).hexdigest()==entry['sha256'],'Historical bytes changed: '+entry['path'])
            verified+=1
    after=directory_bytes(data_dir)
    return dict(status='ok',checked_at=datetime.now(timezone.utc).isoformat(),build_id=pointer['build_id'],
        before_bytes=before,after_bytes=after,saved_bytes=before-after,
        reduction_percent=100*(before-after)/before if before else 0,
        retained_builds=sorted(manifests),verified_historical_artifacts=verified,verified_current_aliases=len(aliases),
        original_manifests_unchanged=True,current_alias_bytes_unchanged=True,
        convention='Gzip transport only; original JSON/CSV bytes, data identities and hashes are preserved. Snapshot filenames gain .gz; current aliases stay plain JSON/CSV.')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path,default=Path('data'))
    parser.add_argument('--report',type=Path)
    args=parser.parse_args(argv);report=migrate(args.data_dir)
    if args.report:
        from .publication import write_text
        write_text(args.report,encode(report))
    print(json.dumps(report,ensure_ascii=False))
    return 0


if __name__=='__main__':raise SystemExit(main())
