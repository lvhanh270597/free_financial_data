import json
import unittest
from unittest.mock import patch

from asset_stats.smoke import wait_for_publication,main

BUILD='20261208T134800Z-a8b321b78598'


class PublicationWait(unittest.TestCase):
    def test_waits_for_new_pointer_before_full_snapshot_verification(self):
        old=json.dumps(dict(schema_version=1,build_id='old')).encode()
        new=json.dumps(dict(schema_version=1,build_id=BUILD)).encode()
        with patch('asset_stats.smoke.download',side_effect=[old,new]) as download,patch('asset_stats.smoke.time.monotonic',side_effect=[0,1]),patch('asset_stats.smoke.time.sleep') as sleep:
            wait_for_publication('https://example.com/data/',BUILD,600)
        self.assertEqual(download.call_count,2);sleep.assert_called_once_with(10)

    def test_wait_is_bounded_and_never_accepts_the_old_snapshot(self):
        with patch('asset_stats.smoke.download',return_value=b'{"schema_version":1,"build_id":"old"}'),patch('asset_stats.smoke.time.monotonic',side_effect=[0,11]),patch('asset_stats.smoke.time.sleep') as sleep:
            with self.assertRaisesRegex(ValueError,'did not become ready'):wait_for_publication('https://example.com/data/',BUILD,10)
        sleep.assert_not_called()

    def test_wait_does_not_bypass_manifest_or_payload_hash_failures(self):
        with patch('asset_stats.smoke.wait_for_publication') as wait,patch('asset_stats.smoke.verify_remote',side_effect=ValueError('payload hash mismatch')):
            self.assertEqual(main(['--base-url','https://example.com/data/','--expected-build',BUILD,'--publication-wait-seconds','600']),1)
        wait.assert_called_once_with('https://example.com/data/',BUILD,600)


if __name__=='__main__':unittest.main()
