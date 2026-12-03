import hashlib
import json
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError

from asset_stats.client import ArtifactUnavailable,SnapshotExpired,SnapshotSession,download
from asset_stats.publication import publish,gzip_bytes
NOW=datetime(2026,1,1,12,tzinfo=timezone.utc)


def fixture(root,n):
    stage=root/f'stage{n}'
    stage.mkdir()
    for name in ('statistics.json','skill_inputs.json','source_manifest.json','chart_series.json','history/index.json'):
        path=stage/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(dict(marker=n)),encoding='utf-8')
    ctx=dict(schema_version=1,schema_revision='1.1',as_of_date='2026-01-01',as_of_timezone='Asia/Saigon',
        generated_at_utc='2026-01-01T00:00:00+00:00',build_id=f'20260101T000000Z-{n:012x}',producer={})
    return publish(stage,root/'data',ctx)


class SessionTests(unittest.TestCase):
    def test_pointer_changes_do_not_mix_files_and_archive_replays_offline(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            first=fixture(root,1)
            calls=[]
            def loader(url):
                calls.append(url)
                return (root/'data'/url.removeprefix('https://example.invalid/data/')).read_bytes()
            session=SnapshotSession('https://example.invalid/data/',loader,root/'cache',now=NOW)
            fixture(root,2)
            self.assertEqual(session.get('skill_inputs.json')['marker'],1)
            self.assertEqual(session.get('source_manifest.json')['marker'],1)
            self.assertEqual(sum(url.endswith('current.json') for url in calls),1)
            archived=SnapshotSession.from_archive(root/'cache'/first['build_id'])
            self.assertEqual(archived.get('skill_inputs.json')['marker'],1)
            session.restart()
            self.assertEqual(session.get('skill_inputs.json')['marker'],2)
            self.assertNotIn('source_manifest.json',session.documents)

    def test_bad_hash_rejects_one_artifact_without_fallback_to_other_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            fixture(root,1)
            def loader(url):
                if url.endswith('chart_series.json.gz'):return gzip_bytes(b'{}')
                return (root/'data'/url.removeprefix('https://example.invalid/data/')).read_bytes()
            session=SnapshotSession('https://example.invalid/data/',loader,now=NOW)
            with self.assertRaisesRegex(ValueError,'mismatch'):session.get('chart_series.json')
            self.assertEqual(session.get('skill_inputs.json')['marker'],1)

    def test_pruned_snapshot_requires_explicit_full_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            first=fixture(root,1)
            expired=False
            def loader(url):
                if expired and '/snapshots/'+first['build_id']+'/' in url:raise HTTPError(url,404,'pruned',None,None)
                return (root/'data'/url.removeprefix('https://example.invalid/data/')).read_bytes()
            session=SnapshotSession('https://example.invalid/data/',loader,now=NOW)
            fixture(root,2)
            expired=True
            with self.assertRaises(SnapshotExpired):session.get('skill_inputs.json')
            self.assertEqual(session.build_id,first['build_id'])
            session.restart()
            self.assertEqual(session.get('skill_inputs.json')['marker'],2)

    def test_transient_http_retry_keeps_the_same_url(self):
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"ok":true}'
        with (patch('asset_stats.client.urlopen',side_effect=[HTTPError('https://example.invalid',503,'temporary',None,None),response]) as get,
              patch('asset_stats.client.time.sleep')):
            self.assertEqual(download('https://example.invalid/pinned.json'),b'{"ok":true}')
        self.assertEqual(get.call_count,2)
        self.assertEqual(get.call_args_list[0].args[0].full_url,get.call_args_list[1].args[0].full_url)
