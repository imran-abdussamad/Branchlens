from fnmatch import fnmatchcase
import json
import logging
import os
import time
from pathlib import Path
import github
from engine import analyze
from store import connect,event, transaction


def process(root,db,job):
    repo,num = job['repo'],job['num']
    settings=db.execute('select * from repos where name=?',(repo,)).fetchone()
    if not settings:
        return
    config=json.loads(settings['config'])
    token=github.installation_token(settings['installation'],repo)
    endpoint=f'/repos/{repo}/pulls/{num}'
    pr=github.api(endpoint,token)
    branch=pr['base']['ref']
    if pr['state']!='open':
        return
    run_id=github.start_check(repo,num,pr['head']['sha'],token)
    if not any(fnmatchcase(branch,g) for g in config['branches']):
        github.finish_check(repo,run_id,token,'neutral','Neutral — outside configured branches',branch)
        return
    try:
        directory=github.checkout(root/'repos',repo,num,branch,token)
        base,head=pr['base']['sha'],pr['head']['sha']
        report=analyze(directory,base,head,config,db)
        from datetime import datetime
        report['opened_at']=datetime.fromisoformat(pr['created_at'].replace('Z','+00:00')).timestamp()
        from summary import explain
        report['summary']=explain(report)
        row=db.execute('insert into reports(repo,num,title,head,data,created) values(?,?,?,?,?,?) on conflict(repo,num,head) do update set data=excluded.data,title=excluded.title returning id',(repo,num,pr['title'],head,json.dumps(report),time.time())).fetchone()
        db.commit()
        latest=github.api(endpoint,token)
        if latest['head']['sha']==head and latest['base']['sha']==base and latest['state']=='open':
            github.report_check(repo,run_id,token,report,os.environ['PUBLIC_URL'].rstrip('/')+'/report/'+str(row['id']))
            event(db,repo,row['id'],'app','check published')

        else:
            github.finish_check(repo,run_id,token,'cancelled','Superseded','The PR changed while analysis was running.')
    except Exception:
        github.finish_check(repo,run_id,token,'action_required','Analysis incomplete','Check the analysis job in BranchLens and retry.')
        raise


def run(root):
    with transaction(root) as db:
        db.execute("update jobs set state=case when attempts>=5 then 'failed' else 'queued' end where state='running'")
    while True:
        with transaction(root) as db:
            job=db.execute("update jobs set state='running',attempts=attempts+1 where id=(select id from jobs where state='queued' and attempts<5 and available<=? order by id limit 1) returning *",(time.time(),)).fetchone()
            db.commit()
            if job:
                try:
                    process(root,db,job)
                    db.execute("update jobs set state='done',error=null where id=?",(job['id'],))
                except Exception as exc:
                    db.rollback()
                    logging.warning('Job %s failed: %s',job['id'],type(exc).__name__)
                    db.execute('update jobs set state=?,error=?,available=? where id=?',('failed' if job['attempts']>=5 else 'queued',type(exc).__name__,time.time()+5*2**job['attempts'],job['id']))
        if not job:
            time.sleep(1)
