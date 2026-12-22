"""Bounded GitHub Actions recovery, using workflow history as the durable budget."""
import argparse
import base64
import json
import os
import re
import time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.error import HTTPError,URLError
from urllib.parse import quote
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo

from .upstream_wait import receipt_matches_run

VN=ZoneInfo('Asia/Ho_Chi_Minh')
ROOT=Path(__file__).resolve().parents[1]
ACTIVE={'queued','in_progress','waiting','requested','pending'}
PREFIX='Recovery #'


def moment(value):return datetime.fromisoformat(value.replace('Z','+00:00'))


def source_health(receipt,config,manifest,now):
    blockers=[]
    if receipt.get('component_errors'):blockers.append('component_errors:'+','.join(receipt['component_errors']))
    finished=receipt.get('finished_at')
    if not finished or (now-moment(finished)).total_seconds()>26*3600:blockers.append('collection_receipt_older_than_26_hours')
    if finished and (now-moment(finished)).total_seconds() < -300:blockers.append('collection_receipt_future_dated')
    if receipt.get('status') not in ('completed','completed_with_gaps'):blockers.append('collection_not_complete')
    for spec in config.get('series',[]):
        item=manifest.get('series',{}).get(spec['id'],{})
        latest=item.get('latest_observation_date')
        age=(now.astimezone(VN).date()-datetime.fromisoformat(latest).date()).days if latest else None
        status=item.get('status')
        if status=='retained':
            fetched=item.get('last_successful_fetch_at')
            try:
                fetched=moment(fetched)
                if fetched <= now and 0 <= (now.astimezone(VN).date()-fetched.astimezone(VN).date()).days <= 3:
                    status='ok'
            except (AttributeError, TypeError, ValueError):
                pass
        if status!='ok' or age is None or not 0<=age<=spec['max_age_days']:
            blockers.append('macro_not_ready:'+spec['id'])
    return blockers


def decide(runs,now,branch,kind,blockers=(),recovery_from=None,source_run_id=None):
    relevant=sorted((r for r in runs if r.get('head_branch')==branch and r.get('event') in ('schedule','workflow_dispatch')),key=lambda r:r['created_at'],reverse=True)
    current=relevant[0] if relevant else None
    info=dict(repository_branch=branch,kind=kind,checked_at=now.isoformat(),max_automatic_recoveries_per_day=2,cooldown_minutes=60,source_blockers=list(blockers))
    if current:info.update(latest_run_id=current['id'],latest_run_url=current.get('html_url'),latest_conclusion=current.get('conclusion'))
    active=[r for r in relevant if r.get('status') in ACTIVE]
    if active:
        stuck=any((now-moment(r['created_at'])).total_seconds()>6*3600 for r in active)
        return dict(info,status='stuck' if stuck else 'running',reason='Existing collection/build is active; never dispatch a duplicate')
    if current and current.get('conclusion')=='success' and (now-moment(current.get('updated_at',current['created_at']))).total_seconds()<=26*3600 and not blockers:
        return dict(info,status='healthy',reason='Latest workflow and data freshness checks passed')
    today=now.astimezone(VN).date()
    automatic=[r for r in relevant if r.get('display_title','').startswith(PREFIX)]
    recoveries=[r for r in automatic if moment(r['created_at']).astimezone(VN).date()==today]
    info['automatic_recoveries_today']=len(recoveries)
    if len(recoveries)>=2:return dict(info,status='exhausted',reason='Daily recovery budget exhausted; preserve the failure and diagnostics for investigation')
    if automatic and (now-moment(automatic[0]['created_at'])).total_seconds()<3600:
        return dict(info,status='cooldown',reason='Wait at least 60 minutes between automatic recovery starts')
    success=next((r for r in relevant if r.get('conclusion')=='success'),None)
    last_good=moment(success['created_at']).astimezone(VN).date() if success else today-timedelta(days=2)
    start=max(today-timedelta(days=14),min(last_good,today-timedelta(days=2),recovery_from or today))
    recovery_of=str(current['id']) if current else '0'
    if current:
        match=re.fullmatch(r'Recovery #(\d+)',current.get('display_title',''))
        if match:recovery_of=match[1]
    inputs=dict(recovery_of=recovery_of)
    if kind=='collector':inputs['backfill_from']=start.isoformat()
    else:inputs['rebuild']=True
    if kind=='consumer' and source_run_id:inputs['source_run_id']=source_run_id
    return dict(info,status='recover',reason='Latest workflow failed, is missing, or data failed freshness checks',inputs=inputs)


class GitHub:
    def __init__(self,repo,token):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo) or not token:raise ValueError('A valid repository and GitHub token are required')
        self.base='https://api.github.com/repos/'+repo;self.token=token

    def request(self,path,data=None):
        request=Request(self.base+path,data=json.dumps(data).encode() if data is not None else None,
            headers={'Authorization':'Bearer '+self.token,'Accept':'application/vnd.github+json','Content-Type':'application/json','User-Agent':'financial-workflow-watchdog/1'})
        # Do not retry POST: an ambiguous network response may already have dispatched.
        for attempt in range(1 if data is not None else 3):
            try:
                with urlopen(request,timeout=25) as response:raw=response.read(8_000_001)
                if len(raw)>8_000_000:raise ValueError('GitHub API response exceeds limit')
                return json.loads(raw) if raw else None
            except (HTTPError,URLError,OSError) as error:
                if data is not None or attempt==2:raise RuntimeError('GitHub API request failed for '+path.split('?')[0]+'; check Actions/contents permissions and network') from None
                time.sleep(2**attempt)

    def runs(self,workflow,branch):
        result=[]
        for page in range(1,4):
            entries=self.request('/actions/workflows/'+quote(workflow,safe='')+'/runs?branch='+quote(branch,safe='')+'&per_page=100&page='+str(page))['workflow_runs']
            result.extend(entries)
            if len(entries)<100:break
        return result

    def document(self,path,commit):
        result=self.request('/contents/'+path+'?ref='+quote(commit,safe=''))
        if result.get('encoding')!='base64':raise ValueError('Unsupported GitHub document response')
        return json.loads(base64.b64decode(result['content']))


def main(argv=None, *, now=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workflow',required=True)
    parser.add_argument('--kind',choices=['collector','consumer'],required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args(argv);now=now or datetime.now(timezone.utc)
    try:
        api=GitHub(os.environ['GITHUB_REPOSITORY'],os.environ['GITHUB_TOKEN'])
        repo=api.request('');branch=repo['default_branch'];blockers=[];recovery_from=None;source_run_id=None
        if args.kind=='collector':
            documents=[json.loads((ROOT/path).read_text(encoding='utf-8')) for path in ('pipeline/run_status.json','macro_data/series.json','macro_data/data/fetch_manifest.json')]
            blockers=source_health(*documents,now)
            stale_dates=[item['latest_observation_date'] for pid,item in documents[2].get('series',{}).items() if 'macro_not_ready:'+pid in blockers and item.get('latest_observation_date')]
            if stale_dates:recovery_from=datetime.fromisoformat(min(stale_dates)).date()
        else:
            config=json.loads((ROOT/'statistics_config.json').read_text(encoding='utf-8'))
            upstream=GitHub(config['upstream']['repository'],os.environ.get('SOURCE_READ_TOKEN') or os.environ['GITHUB_TOKEN'])
            commit=upstream.request('/commits/'+quote(config['upstream']['ref'],safe=''))['sha']
            documents=[upstream.document(path,commit) for path in ('pipeline/run_status.json','macro_data/series.json','macro_data/data/fetch_manifest.json')]
            upstream_blockers=source_health(*documents,now)
            source_run_id=str(documents[0].get('run_id') or '')
            day=now.astimezone(VN).date().isoformat()
            if not source_run_id.isascii() or not source_run_id.isdecimal() or int(source_run_id)==0 or not receipt_matches_run(documents[0],day,source_run_id):
                upstream_blockers.append('missing_successful_collection_for_today')
            if upstream_blockers:
                result=dict(status='waiting_for_upstream',checked_at=now.isoformat(),reason='Upstream watchdog must recover the source before rebuilding consumers',source_blockers=upstream_blockers)
            else:
                report=json.loads((ROOT/'reports/build_report.json').read_text(encoding='utf-8'))
                blockers=report.get('errors',[])
        if args.kind=='collector' or not upstream_blockers:
            result=decide(api.runs(args.workflow,branch),now,branch,args.kind,blockers,recovery_from,source_run_id)
            if result['status']=='recover' and not args.dry_run:
                result=decide(api.runs(args.workflow,branch),now,branch,args.kind,blockers,recovery_from,source_run_id)
                if result['status']=='recover':
                    api.request('/actions/workflows/'+quote(args.workflow,safe='')+'/dispatches',dict(ref=branch,inputs=result['inputs']))
                    result['status']='recovery_requested'
        result['dry_run']=args.dry_run
        result['known_research_source_gaps']=len(documents[0].get('research_access_failures',[]))
    except Exception as error:result=dict(status='error',checked_at=now.isoformat(),reason=str(error))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result),flush=True)
    summary=os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary,'a',encoding='utf-8') as handle:
            handle.write('## Workflow watchdog\n\n```json\n'+json.dumps(result,indent=2)+'\n```\n')
    return 1 if result['status'] in ('error','exhausted','stuck') else 0


if __name__=='__main__':raise SystemExit(main())
