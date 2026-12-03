"""Lossless storage migration, corruption refusal, and legacy-reader inputs."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

from asset_stats.client import SnapshotSession
from asset_stats.publication import (decode_snapshot,encode,gzip_bytes,pack_snapshots,
    read_snapshot_payload,verify_current)
from test_client import fixture,NOW


def unpack_legacy(root):
    pointer,manifest=verify_current(root)
    for folder in (root/'snapshots').iterdir():
        old=json.loads((folder/'output_manifest.json').read_text(encoding='utf-8'))
        for entry in old['files']:
            target=folder/entry['path'];target.write_bytes(read_snapshot_payload(folder,entry))
            target.with_name(target.name+'.gz').unlink()
    pointer.pop('snapshot_transport',None)
    (root/'current.json').write_text(encode(pointer),encoding='utf-8')
    return pointer,manifest


class SnapshotStorage(unittest.TestCase):
    def test_migration_preserves_alias_bytes_manifests_and_all_retained_builds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture(root,1);fixture(root,2)
            pointer,manifest=unpack_legacy(root/'data')
            aliases={e['path']:(root/'data'/e['path']).read_bytes() for e in manifest['files']}
            manifests={p.name:(p/'output_manifest.json').read_bytes() for p in (root/'data/snapshots').iterdir()}
            result=pack_snapshots(root/'data')
            self.assertEqual(result['build_id'],pointer['build_id'])
            self.assertEqual(result['producer'],pointer['producer'])
            self.assertEqual(result['manifest_sha256'],pointer['manifest_sha256'])
            for name,raw in aliases.items():self.assertEqual((root/'data'/name).read_bytes(),raw)
            for build,raw in manifests.items():
                folder=root/'data/snapshots'/build
                self.assertEqual((folder/'output_manifest.json').read_bytes(),raw)
                for entry in json.loads(raw)['files']:
                    payload=read_snapshot_payload(folder,entry)
                    self.assertEqual(hashlib.sha256(payload).hexdigest(),entry['sha256'])
                    self.assertFalse((folder/entry['path']).exists())
                    self.assertTrue((folder/(entry['path']+'.gz')).exists())
            verify_current(root/'data')

    def test_repacking_is_idempotent_and_does_not_create_another_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture(root,1)
            before={p.relative_to(root/'data'):p.read_bytes() for p in (root/'data').rglob('*') if p.is_file()}
            pack_snapshots(root/'data')
            after={p.relative_to(root/'data'):p.read_bytes() for p in (root/'data').rglob('*') if p.is_file()}
            self.assertEqual(before,after)

    def test_gzip_header_is_stable_and_has_no_clock_or_filename(self):
        payload=b'unchanged historical observation\n'*2000
        first=gzip_bytes(payload)
        self.assertEqual(first,gzip_bytes(payload))
        self.assertEqual(first[4:8],b'\x00'*4)
        self.assertEqual(first[3]&8,0)
        self.assertLess(len(first),len(payload)//10)

    def test_bad_checksum_truncated_stream_and_wrong_original_hash_are_refused(self):
        raw=b'{"historical":1}\n';packed=gzip_bytes(raw)
        entry=dict(path='example.json',bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        self.assertEqual(decode_snapshot(packed,entry),raw)
        for bad in (packed[:-5],packed[:-8]+b'\x00'*8,b'not gzip'):
            with self.subTest(payload=bad),self.assertRaises(ValueError):decode_snapshot(bad,entry)
        with self.assertRaisesRegex(ValueError,'SHA-256'):decode_snapshot(packed,dict(entry,sha256='0'*64))

    def test_expansion_is_bounded_by_original_manifest_size(self):
        entry=dict(path='example.json',bytes=100,sha256='0'*64)
        with self.assertRaisesRegex(ValueError,'expansion size'):decode_snapshot(gzip_bytes(b'x'*1_000_000),entry)
        with self.assertRaisesRegex(ValueError,'expansion size'):decode_snapshot(b'',dict(entry,bytes=64_000_001))

    def test_reader_still_accepts_uncompressed_legacy_snapshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture(root,1);unpack_legacy(root/'data')
            def loader(url):return (root/'data'/url.removeprefix('https://example.invalid/data/')).read_bytes()
            session=SnapshotSession('https://example.invalid/data/',loader,now=NOW)
            self.assertEqual(session.get('skill_inputs.json')['marker'],1)

    def test_old_pinned_pointer_falls_back_only_to_same_build_gzip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);pointer=fixture(root,1);pointer.pop('snapshot_transport')
            calls=[]
            def loader(url):
                calls.append(url)
                if url.endswith('current.json'):return encode(pointer).encode()
                path=root/'data'/url.removeprefix('https://example.invalid/data/')
                if not path.exists():raise HTTPError(url,404,'gzip migration',None,None)
                return path.read_bytes()
            session=SnapshotSession('https://example.invalid/data/',loader,root/'cache',now=NOW)
            fixture(root,2)
            self.assertEqual(session.get('skill_inputs.json')['marker'],1)
            self.assertTrue(calls[-2].endswith('/skill_inputs.json'))
            self.assertTrue(calls[-1].endswith('/skill_inputs.json.gz'))
            replay=SnapshotSession.from_archive(root/'cache'/pointer['build_id'])
            self.assertEqual(replay.get('skill_inputs.json')['marker'],1)

    def test_corrupt_compressed_artifact_does_not_advance_or_mix_pointer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);pointer=fixture(root,1)
            target=root/'data'/pointer['snapshot_path']/'chart_series.json.gz'
            target.write_bytes(gzip_bytes(b'{}'))
            with self.assertRaisesRegex(ValueError,'mismatch'):verify_current(root/'data')
            self.assertEqual(json.loads((root/'data/current.json').read_text())['build_id'],pointer['build_id'])

    def test_unknown_transport_is_refused_before_artifact_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);pointer=fixture(root,1);pointer['snapshot_transport']['encoding']='unknown'
            def loader(url):
                if url.endswith('current.json'):return encode(pointer).encode()
                return (root/'data'/url.removeprefix('https://example.invalid/data/')).read_bytes()
            with self.assertRaisesRegex(ValueError,'Unsupported snapshot transport'):SnapshotSession('https://example.invalid/data/',loader,now=NOW)


if __name__=='__main__':unittest.main()
