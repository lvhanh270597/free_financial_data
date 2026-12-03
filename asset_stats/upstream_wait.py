"""Wait for the matching collection receipt, then pin its upstream commit."""
import base64
import json
import os
import subprocess
import sys
import time
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo


def receipt_matches(receipt,day,slot,cron=None):
    return receipt.get('schema_version')==1 and receipt.get('as_of_date')==day and receipt.get('slot')==slot and receipt.get('status') in ('completed','completed_with_gaps') and bool(receipt.get('finished_at')) and (cron is None or receipt.get('scheduled_cron')==cron)


def api(path):
    # Read credentials only inside the child; they never occur in command arguments.
    code='''import json,os,sys
from urllib.request import Request,urlopen
request=Request('https://api.github.com/repos/'+sys.argv[1],headers={'Authorization':'Bearer '+os.environ['SOURCE_READ_TOKEN'],'Accept':'application/vnd.github+json','User-Agent':'financial-source-receipt/1'})
with urlopen(request,timeout=20) as response:sys.stdout.buffer.write(response.read(2000000))
'''
    try:result=subprocess.run([sys.executable,'-c',code,path],capture_output=True,timeout=25,check=False)
    except subprocess.TimeoutExpired:raise ValueError('Upstream receipt API request timed out') from None
    if result.returncode:raise ValueError('Upstream receipt API unavailable; verify read-token repository access')
    return json.loads(result.stdout)


def main():
    cfg=json.loads(Path('statistics_config.json').read_text(encoding='utf-8'))['upstream'];repo=cfg['repository'];ref=cfg['ref']
    event=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text(encoding='utf-8'))
    scheduled=os.environ.get('GITHUB_EVENT_NAME')=='schedule'
    slot={'15 1 * * *':'primary','15 16 * * *':'retry'}.get(event.get('schedule'))
    day=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat()
    deadline=time.monotonic()+(3000 if scheduled else 25)
    last=''
    while True:
        try:
            commit=api(repo+'/commits/'+ref)['sha']
            if scheduled:
                if slot is None:raise ValueError('Unrecognized scheduled collection slot')
                entry=api(repo+'/contents/pipeline/run_status.json?ref='+commit)
                receipt=json.loads(base64.b64decode(entry['content']))
                if not receipt_matches(receipt,day,slot,event.get('schedule')):raise ValueError('Matching source collection has not completed')
            with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf-8') as output:output.write('commit='+commit+'\n')
            print(json.dumps(dict(upstream_commit=commit,slot=slot or 'manual',date=day)))
            return 0
        except ValueError as exc:last=str(exc)
        if time.monotonic()+60>deadline:raise ValueError('Source collection receipt wait expired: '+last)
        print('Waiting for matching source completion receipt: '+last,flush=True);time.sleep(60)


if __name__=='__main__':raise SystemExit(main())
