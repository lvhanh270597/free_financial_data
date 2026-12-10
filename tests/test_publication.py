import csv
import functools
import hashlib
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from asset_stats.publication import copy_public_data, encode, publish, prune_snapshots, safe_path, verify_current, verify_payload,read_snapshot_payload
from asset_stats.smoke import verify_remote


def context(number):
    return dict(schema_version=1, schema_revision='1.1', build_id=f'20260101T000000Z-{number:012x}',
                generated_at_utc='2026-01-01T00:00:00+00:00', as_of_date='2026-01-01', as_of_timezone='Asia/Saigon', producer={})


def stage(root, number):
    folder = root / f'stage{number}'
    folder.mkdir()
    for name in ('statistics.json', 'skill_inputs.json', 'chart_series.json', 'source_manifest.json', 'history/index.json'):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(encode(dict(example=number)), encoding='utf-8')
    (folder / 'latest.csv').write_text('asset_id,value\nexample,1\n', encoding='utf-8')
    return folder


class SnapshotTests(unittest.TestCase):
    def test_retention_keeps_all_recent_builds_beyond_count_floor(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            now=datetime.now(timezone.utc)
            recent=[(now-timedelta(hours=n)).strftime('%Y%m%dT%H%M%SZ-')+f'{n:012x}' for n in range(5)]
            old=(now-timedelta(hours=25)).strftime('%Y%m%dT%H%M%SZ-')+'f'*12
            for build in recent+[old]:(root/build).mkdir()
            prune_snapshots(root,recent[0])
            self.assertEqual({p.name for p in root.iterdir()},set(recent))

    def test_files_and_csv_are_in_one_build_with_exact_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pointer = publish(stage(root, 1), root / 'data', context(1))
            _, manifest = verify_current(root / 'data')
            self.assertEqual(len(manifest['files']), 6)
            self.assertEqual(pointer['build_id'], context(1)['build_id'])
            for entry in manifest['files']:
                payload = (root / 'data' / entry['path']).read_bytes()
                self.assertEqual(entry['bytes'], len(payload))
                self.assertEqual(entry['sha256'], hashlib.sha256(payload).hexdigest())
                self.assertIn('/snapshots/' + pointer['build_id'] + '/', entry['url'])

    def test_different_builds_are_detected_and_old_snapshot_stays_immutable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old = publish(stage(root, 1), root / 'data', context(1))
            entry=next(e for e in verify_current(root/'data')[1]['files'] if e['path']=='skill_inputs.json')
            original = read_snapshot_payload(root/'data'/old['snapshot_path'],entry)
            publish(stage(root, 2), root / 'data', context(2))
            self.assertEqual(original, read_snapshot_payload(root/'data'/old['snapshot_path'],entry))
            (root / 'data/skill_inputs.json').write_bytes(original)
            with self.assertRaisesRegex(ValueError, 'mismatch'):
                verify_current(root / 'data')

    def test_failed_validation_cannot_advance_pointer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            publish(stage(root, 1), root / 'data', context(1))
            previous = (root / 'data/current.json').read_bytes()
            with patch('asset_stats.publication.verify_snapshot', side_effect=ValueError('incomplete snapshot')):
                with self.assertRaisesRegex(ValueError, 'incomplete'):
                    publish(stage(root, 2), root / 'data', context(2))
            self.assertEqual(previous, (root / 'data/current.json').read_bytes())
            verify_current(root / 'data')

    def test_retention_and_published_site_include_the_same_manifested_endpoints(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for n in range(1, 5):
                publish(stage(root, n), root / 'data', context(n))
            self.assertEqual(len(list((root / 'data/snapshots').iterdir())), 3)
            (root / 'data/private-notes.txt').write_text('do not publish', encoding='utf-8')
            copy_public_data(root / 'data', root / 'site/data')
            pointer, _ = verify_current(root / 'site/data')
            self.assertEqual(pointer['build_id'], context(4)['build_id'])
            self.assertTrue((root / 'site/data/source_manifest.json').exists())
            self.assertTrue((root / 'site/data/chart_series.json').exists())
            self.assertFalse((root / 'site/data/private-notes.txt').exists())

    def test_corrupt_manifest_or_missing_endpoint_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pointer = publish(stage(root, 1), root / 'data', context(1))
            path = root / 'data' / pointer['manifest_path']
            path.write_bytes(path.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'manifest hash mismatch'):
                verify_current(root / 'data')

    def test_wrong_timestamp_is_rejected_even_when_id_and_hash_match(self):
        ctx = context(1)
        payload = encode(dict(ctx, generated_at_utc='2025-01-01T00:00:00+00:00')).encode()
        entry = dict(path='example.json', bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest(), media_type='application/json')
        with self.assertRaisesRegex(ValueError, 'metadata mismatch'):
            verify_payload(payload, entry, ctx['build_id'], ctx)

    def test_wrong_producer_is_rejected_even_when_payload_hash_matches_manifest(self):
        ctx=context(1)
        payload=encode(dict(ctx,producer=dict(commit='different'))).encode()
        entry=dict(path='example.json',bytes=len(payload),sha256=hashlib.sha256(payload).hexdigest(),media_type='application/json')
        with self.assertRaisesRegex(ValueError,'metadata mismatch.*producer'):
            verify_payload(payload,entry,ctx['build_id'],ctx)

    def test_obsolete_history_alias_is_removed_without_removing_immutable_history(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = stage(root, 1)
            (first / 'history/removed.json').write_text('{}', encoding='utf-8')
            previous = publish(first, root / 'data', context(1))
            copy_public_data(root / 'data', root / 'site/data')
            publish(stage(root, 2), root / 'data', context(2))
            copy_public_data(root / 'data', root / 'site/data')
            for directory in (root / 'data', root / 'site/data'):
                self.assertFalse((directory / 'history/removed.json').exists())
                self.assertTrue((directory / previous['snapshot_path'] / 'history/removed.json.gz').exists())

    def test_manifest_path_escape_is_rejected(self):
        for path in ('../secret.json', '/etc/passwd', 'a/../../secret', 'a\\secret.json'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                safe_path(Path('data'), path)

    def test_post_deploy_smoke_checks_pinned_and_legacy_endpoints(self):
        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            staged = stage(root, 1)
            optional = 'history/other.json'
            (staged / optional).write_text('{}', encoding='utf-8')
            publish(staged, root / 'data', context(1))
            server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=str(root)))
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                base = f'http://127.0.0.1:{server.server_port}/data/'
                self.assertEqual(verify_remote(base, context(1)['build_id'])['status'], 'ok')
                (root / 'data' / optional).unlink()
                with self.assertRaisesRegex(ValueError, optional):
                    verify_remote(base, context(1)['build_id'])
                self.assertEqual(verify_remote(base, context(1)['build_id'], public_smoke=True)['endpoints_checked'], 15)
                (root / 'data/chart_series.json').unlink()
                with self.assertRaisesRegex(ValueError, 'chart_series.json'):
                    verify_remote(base, context(1)['build_id'], public_smoke=True)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
