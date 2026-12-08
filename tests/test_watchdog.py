import json
import tempfile
import unittest
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import MagicMock,patch

from asset_stats.watchdog import decide,source_health,main

NOW=datetime(2026,12,8,13,tzinfo=timezone.utc)


def run(rid=1,result='failure',hours=2,title='Collect',event='schedule',status='completed'):
    return dict(id=rid,head_branch='main',event=event,status=status,conclusion=result,created_at=(NOW-timedelta(hours=hours)).isoformat(),display_title=title,html_url='https://example.com/'+str(rid))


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
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for path,value in [('pipeline/run_status.json',dict(status='completed',finished_at=datetime.now(timezone.utc).isoformat())),('macro_data/series.json',dict(series=[])),('macro_data/data/fetch_manifest.json',dict(series={}))]:
                target=root/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(value))
            api=MagicMock();api.request.return_value=dict(default_branch='main');api.runs.side_effect=[[run()],[run(status='queued')]]
            with patch('asset_stats.watchdog.ROOT',root),patch('asset_stats.watchdog.GitHub',return_value=api),patch.dict('os.environ',dict(GITHUB_REPOSITORY='owner/repo',GITHUB_TOKEN='test',GITHUB_STEP_SUMMARY='')):
                self.assertEqual(main(['--kind','collector','--workflow','collect.yml','--output',str(root/'result.json')]),0)
            self.assertEqual(json.loads((root/'result.json').read_text())['status'],'running')
            api.request.assert_called_once_with('')


if __name__=='__main__':unittest.main()
