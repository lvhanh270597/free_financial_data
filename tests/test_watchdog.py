import json
import tempfile
import unittest
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import MagicMock,patch

from asset_stats.watchdog import decide,source_health,main

NOW=datetime(2026,12,8,13,tzinfo=timezone.utc)


def run(rid=1,result='failure',hours=2,title='Collect',event='schedule',status='completed',now=NOW):
    return dict(id=rid,head_branch='main',event=event,status=status,conclusion=result,created_at=(now-timedelta(hours=hours)).isoformat(),display_title=title,html_url='https://example.com/'+str(rid))


class RecoveryPolicy(unittest.TestCase):
    def test_failure_recovers_from_last_success_with_explicit_backfill(self):
        result=decide([run(2),run(1,'success',hours=50)],NOW,'main','collector')
        self.assertEqual(result['status'],'recover');self.assertEqual(result['inputs'],dict(recovery_of='2',backfill_from='2026-12-06'))

    def test_healthy_and_active_workflows_do_not_dispatch(self):
        self.assertEqual(decide([run(result='success')],NOW,'main','collector')['status'],'healthy')
        self.assertEqual(decide([run(status='queued')],NOW,'main','collector')['status'],'running')
        self.assertEqual(decide([run(status='in_progress',hours=7)],NOW,'main','collector')['status'],'stuck')

    def test_daily_budget_and_cooldown_break_recursive_failure_loops(self):
        a=run(3,hours=2,title='Recovery #1');b=run(2,hours=4,title='Recovery #1')
        self.assertEqual(decide([a,b],NOW,'main','collector')['status'],'exhausted')
        self.assertEqual(decide([run(3,hours=.5,title='Recovery #1')],NOW,'main','collector')['status'],'cooldown')
        retry=decide([a],NOW,'main','consumer')
        self.assertEqual(retry['inputs'],dict(recovery_of='1',rebuild=True))
        pinned=decide([a],NOW,'main','consumer',source_run_id='42')
        self.assertEqual(pinned['inputs'],dict(recovery_of='1',rebuild=True,source_run_id='42'))

    def test_pr_and_other_branch_runs_cannot_trigger_privileged_recovery(self):
        other=run();other['head_branch']='feature'
        result=decide([run(event='pull_request'),other,run(9,'success')],NOW,'main','collector')
        self.assertEqual(result['status'],'healthy');self.assertEqual(result['latest_run_id'],9)

    def test_fresh_http_fetch_with_stale_periods_still_requires_recovery(self):
        receipt=dict(status='completed_with_gaps',finished_at=NOW.isoformat(),component_errors=[],research_access_failures=['known_403'])
        cfg=dict(series=[dict(id='eurusd',max_age_days=14)])
        manifest=dict(series=dict(eurusd=dict(status='ok',latest_observation_date='2026-11-23')))
        blockers=source_health(receipt,cfg,manifest,NOW)
        self.assertEqual(blockers,['macro_not_ready:eurusd'])
        self.assertEqual(decide([run(result='success')],NOW,'main','collector',blockers)['status'],'recover')
        manifest['series']['eurusd']['latest_observation_date']='2026-12-04'
        self.assertEqual(source_health(receipt,cfg,manifest,NOW),[])  # Known blocked research is not retried forever.

    def test_missing_or_old_runs_recover_even_without_a_failure_event(self):
        self.assertEqual(decide([],NOW,'main','collector')['status'],'recover')
        self.assertEqual(decide([run(result='success',hours=30)],NOW,'main','collector')['status'],'recover')

    def test_stale_source_period_extends_the_recovery_audit_up_to_fourteen_days(self):
        result=decide([run(result='success')],NOW,'main','collector',['macro_not_ready:eurusd'],date(2026,11,23))
        self.assertEqual(result['inputs']['backfill_from'],'2026-11-24')

    def test_midnight_resets_daily_budget_but_never_resets_cooldown(self):
        now=NOW.replace(hour=17,minute=10)  # 00:10 next day in Vietnam.
        recent=run(title='Recovery #1');recent['created_at']=(now-timedelta(minutes=20)).isoformat()
        result=decide([recent],now,'main','collector')
        self.assertEqual(result['automatic_recoveries_today'],0)
        self.assertEqual(result['status'],'cooldown')

    def test_recheck_prevents_dispatch_when_a_manual_run_starts_during_monitor(self):
        cutoffs = (
            NOW.replace(hour=16, minute=59),  # Vietnam 23:59.
            NOW.replace(hour=17, minute=1),   # Vietnam 00:01 next day.
            NOW.replace(hour=23, minute=59),
            NOW.replace(hour=0, minute=1) + timedelta(days=1),  # UTC next day.
            NOW + timedelta(days=31),
        )
        for cutoff in cutoffs:
            with self.subTest(cutoff=cutoff), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                inputs = {
                    'pipeline/run_status.json': dict(status='completed', finished_at=cutoff.isoformat()),
                    'macro_data/series.json': dict(series=[]),
                    'macro_data/data/fetch_manifest.json': dict(series={}),
                }
                for path, value in inputs.items():
                    target = root / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(json.dumps(value), encoding='utf-8')
                api = MagicMock()
                api.request.return_value = dict(default_branch='main')
                api.runs.side_effect = [[run(now=cutoff)], [run(status='queued', hours=0, now=cutoff)]]
                output = root / 'result.json'
                with patch('asset_stats.watchdog.ROOT', root), patch('asset_stats.watchdog.GitHub', return_value=api), patch.dict(
                    'os.environ', dict(GITHUB_REPOSITORY='owner/repo', GITHUB_TOKEN='test', GITHUB_STEP_SUMMARY='')
                ):
                    self.assertEqual(main(['--kind', 'collector', '--workflow', 'collect.yml', '--output', str(output)], now=cutoff), 0)
                result = json.loads(output.read_text(encoding='utf-8'))
                self.assertEqual(result['status'], 'running')
                self.assertEqual(result['checked_at'], cutoff.isoformat())
                api.request.assert_called_once_with('')


if __name__=='__main__':unittest.main()
