from fnmatch import fnmatchcase
import json
import logging
import os
import time
from pathlib import Path
import github
import subprocess
import sys
import signal
import tempfile
import threading
from contextlib import contextmanager
from analysis_process import analysis_environment
from store import connect,event, transaction


def isolated_review(directory,base,head,config):
    payload=json.dumps(dict(repo=str(Path(directory).resolve()),base=base,head=head,config=config)).encode()
    env=analysis_environment()
    # Preserve only administrator-selected execution backend, not credentials.
    for name in ('BRANCHLENS_ANALYZER_BACKEND','BRANCHLENS_ANALYZER_IMAGE'):
        if name in os.environ: env[name]=os.environ[name]
    with tempfile.TemporaryFile() as output_file:
        return _run_review(payload,env,output_file)


def _run_review(payload,env,output_file):
    proc=subprocess.Popen([sys.executable,str(Path(__file__).with_name('isolated_review.py'))],
                          stdin=subprocess.PIPE,stdout=output_file,env=env,
                          start_new_session=(os.name=='posix'))
    try:
        proc.communicate(payload,timeout=300)
    except subprocess.TimeoutExpired:
        if os.name=='posix':
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
        else: proc.kill()
        proc.communicate()
        raise
    if proc.returncode:
        raise RuntimeError('Review subprocess failed')
    if output_file.tell()>32_000_000:
        raise ValueError('Review output exceeds limit')
    output_file.seek(0)
    return json.load(output_file)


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
        base,head=pr['base']['sha'],pr['head']['sha']
        backend=os.environ.get('BRANCHLENS_JOB_BACKEND','local')
        if backend=='container':
            from job_runner import run_isolated_job
            report=run_isolated_job(repo,num,branch,token,base,head,config)
        elif backend=='local':
            # Development compatibility only. Hosted V1 deployments must use
            # the full-job container backend before accepting untrusted repos.
            with tempfile.TemporaryDirectory(prefix='branchlens-fetch-',dir=root) as work:
                directory=github.checkout(Path(work),repo,num,branch,token)
                report=isolated_review(directory,base,head,config)
        else:
            raise RuntimeError('Unknown repository job backend')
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
        db.execute("update jobs set state=case when attempts>=5 then 'failed' else 'queued' end,error='Interrupted',available=0 where state='running'")


def run(root,stop=None):
    with worker_lock(root):
        run_locked(root,stop)


def run_locked(root,stop=None):
    stop=stop if stop is not None else threading.Event()
    recover_interrupted(root)
    while not stop.is_set():
        try:
            job=run_once(root)
        except Exception:
            logging.exception('Worker database operation failed')
            stop.wait(5)
            continue
        if not job:
            stop.wait(1)


def run_once(root):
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
    return bool(job)
