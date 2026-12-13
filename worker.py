from fnmatch import fnmatchcase
import json
import logging
import os
import time
from pathlib import Path
import github
from operations import alerts, log, maintain
from offline_job import hosted_review
import threading
from contextlib import contextmanager
from store import event, transaction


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
    current = pr['head']['sha']
    if job['head'] and job['head'] != current:
        # Deliveries may arrive out of order. GitHub is authoritative.
        db.execute('begin immediate')
        if db.execute("""select 1 from jobs where repo=? and num=? and id<>? and head=?
                          and (state='queued' or (state='done' and outcome in ('complete','incomplete')))""",
                      (repo,num,job['id'],current)).fetchone():
            db.commit()
            return 'superseded'
        db.execute('update jobs set head=? where id=?', (current,job['id']))
        db.commit()
    run_id=github.start_check(repo,num,pr['head']['sha'],token)
    if not any(fnmatchcase(branch,g) for g in config['branches']):
        github.finish_check(repo,run_id,token,'neutral','Neutral — outside configured branches',branch)
        return
    try:
        base,head=pr['base']['sha'],pr['head']['sha']
        read_token=github.installation_token(settings['installation'],repo,transfer=True)
        report=hosted_review(repo,base,head,read_token,config)
        from datetime import datetime
        report['opened_at']=datetime.fromisoformat(pr['created_at'].replace('Z','+00:00')).timestamp()
        row=db.execute('insert into reports(repo,num,title,head,data,created) values(?,?,?,?,?,?) on conflict(repo,num,head) do update set data=excluded.data,title=excluded.title returning id',(repo,num,pr['title'],head,json.dumps(report),time.time())).fetchone()
        db.commit()
        latest=github.api(endpoint,token)
        if latest['head']['sha']==head and latest['base']['sha']==base and latest['state']=='open':
            github.report_check(repo,run_id,token,report,os.environ['PUBLIC_URL'].rstrip('/')+'/report/'+str(row['id']),config)
            event(db,repo,row['id'],'app','check published')
            gate = report['risk_gate']
            if gate['recommendation'] == 'not_applicable':
                return 'outside'
            return 'incomplete' if gate['incomplete'] else 'complete'

        else:
            github.finish_check(repo,run_id,token,'cancelled','Superseded','The PR changed while analysis was running.')
            return 'superseded'
    except Exception:
        github.finish_check(repo,run_id,token,'action_required','Analysis incomplete','Check the analysis job in BranchLens and retry.')
        raise


@contextmanager
def worker_lock(root):
    # SQLite service is deliberately single-worker. Prevent overlapping recovery.
    import fcntl
    with (Path(root)/'worker.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(lock,fcntl.LOCK_UN)


def recover_interrupted(root):
    # Caller must hold worker_lock; never recover jobs owned by a live worker.
    with transaction(root) as db:
        db.execute("""update jobs set state='superseded',finished=? where state='running'
                      and head is not null and exists(select 1 from jobs j where j.repo=jobs.repo
                      and j.num=jobs.num and j.id>jobs.id and j.state='queued')""", (time.time(),))
        db.execute("""update jobs set state=case when attempts>=5 then 'failed' else 'queued' end,
                      outcome=case when attempts>=5 then 'failed' end,
                      finished=case when attempts>=5 then ? end,error='Interrupted',available=0
                      where state='running'""", (time.time(),))


def run(root,stop=None):
    with worker_lock(root):
        run_locked(root,stop)


def run_locked(root,stop=None):
    stop=stop if stop is not None else threading.Event()
    recover_interrupted(root)
    next_service = 0
    while not stop.is_set():
        if time.monotonic() >= next_service:
            for task in (alerts, maintain):
                try:
                    task(root, time.time())
                except Exception as exc:
                    log('maintenance_failed', logging.CRITICAL, task=task.__name__, error=type(exc).__name__)
            next_service = time.monotonic() + 60
        try:
            job=run_once(root)
        except Exception as exc:
            log('worker_error', logging.ERROR, error=type(exc).__name__)
            stop.wait(5)
            continue
        if not job:
            stop.wait(1)


def run_once(root):
    with transaction(root) as db:
        job=db.execute("update jobs set state='running',queued_at=coalesce(queued_at,?),attempts=attempts+1 where id=(select id from jobs where state='queued' and attempts<5 and available<=? order by id limit 1) returning *",(time.time(),time.time())).fetchone()
        db.commit()
        if job:
            error = None
            try:
                result = process(root,db,job)
                outcome = result if isinstance(result,str) else 'outside'
                state = 'superseded' if outcome=='superseded' else 'done'
                db.execute("update jobs set state=?,error=null,outcome=?,finished=? where id=?",
                           (state,outcome,time.time(),job['id']))
            except Exception as exc:
                error = type(exc).__name__
                db.rollback()
                db.execute('begin immediate')
                newer = job['head'] and db.execute("""select 1 from jobs where repo=? and num=?
                       and state='queued' and id>?""",(job['repo'],job['num'],job['id'])).fetchone()
                state = 'superseded' if newer else 'failed' if job['attempts']>=5 else 'queued'
                delay = max(5*2**job['attempts'], getattr(exc, 'retry_after', 0))
                db.execute("""update jobs set state=?,error=?,available=?,finished=?,outcome=? where id=?""",
                           (state,type(exc).__name__,time.time()+delay,
                            None if state=='queued' else time.time(),state,job['id']))
            db.commit()
            log('job_result', logging.WARNING if error else logging.INFO, error=error, job_id=job['id'], state=state, attempt=job['attempts'],
                elapsed_s=round(time.time()-job['queued_at'],3))
    if job and state=='failed':
        alerts(root,time.time())
    return bool(job)
