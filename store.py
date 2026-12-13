import json
import os
from contextlib import contextmanager
import sqlite3
import time
from pathlib import Path

DEFAULT = dict(branches=['*'],ignore=['vendor/*','node_modules/*','.venv/*'],services={},exclude_edges=[])


def connect(root):
    root = Path(root)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    path = root / 'impact.sqlite'
    if os.name == 'posix':
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
    db = sqlite3.connect(path,timeout=30)
    db.row_factory=sqlite3.Row
    return db


@contextmanager
def transaction(root):
    db = connect(root)
    try:
        with db:
            yield db
    finally:
        db.close()


def init(root):
    with transaction(root) as db:
        db.executescript("""
        pragma journal_mode=WAL;
        create table if not exists maintenance(name text primary key,at real not null);
        create table if not exists graph_cache_v5(key text primary key,data text);

        create table if not exists cache(key text primary key,data text);
        create table if not exists repos(name text primary key,installation integer,config text);
        create table if not exists jobs(id integer primary key,delivery text unique,repo text,num integer,state text,attempts integer default 0,available real default 0,error text);
        create table if not exists reports(id integer primary key,repo text,num integer,title text,head text,data text,created real,unique(repo,num,head));
        create table if not exists events(id integer primary key,repo text,report integer,actor text,kind text,target text,at real);
        create table if not exists deliveries(id text primary key, received real not null);
        create index if not exists jobs_ready on jobs(state,available,id);
        create index if not exists reports_repo_created on reports(repo,created);
        create table if not exists sessions(key text primary key,token text,actor text,expires real);
        create index if not exists deliveries_age on deliveries(received);
        create index if not exists events_age on events(at);
        create index if not exists jobs_pr on jobs(repo,num,id);
        create index if not exists sessions_expires on sessions(expires);
        """)

        db.execute('begin immediate')
        columns = {row['name'] for row in db.execute('pragma table_info(jobs)')}
        for name, kind in dict(head='text', queued_at='real', finished='real', outcome='text',
                               alerted='integer default 0', alert_after='real default 0').items():
            if name not in columns:
                db.execute(f'alter table jobs add column {name} {kind}')
        db.execute('create index if not exists jobs_finished on jobs(finished)')
        db.execute("update jobs set queued_at=? where queued_at is null", (time.time(),))
        db.execute("update jobs set finished=? where finished is null and state in ('done','failed')", (time.time(),))


def event(db,repo,report,actor,kind,target=''):
    db.execute('insert into events(repo,report,actor,kind,target,at) values(?,?,?,?,?,?)',(repo,report,actor,kind,target,time.time()))


def receive(db, delivery, kind, payload):
    if not isinstance(delivery, str) or not 0 < len(delivery) <= 128:
        raise ValueError('Invalid webhook delivery identifier')
    if not db.execute('insert or ignore into deliveries values(?,?)',(delivery,time.time())).rowcount:
        return
    action = payload.get('action')
    install = payload.get('installation',{}).get('id')
    if not install:
        return
    added = payload.get('repositories_added',[]) if kind=='installation_repositories' else payload.get('repositories',[]) if kind=='installation' and action in ('created','unsuspend') else []
    removed = payload.get('repositories_removed',[]) if kind=='installation_repositories' else []
    if kind=='installation' and action in ('deleted','suspend'):
        db.execute('delete from repos where installation=?',(install,))
    for item in removed:
        db.execute('delete from repos where name=? and installation=?',(item['full_name'],install))
    if kind=='pull_request' and action in ('opened','synchronize','reopened'):
        added = [payload['repository']]
    for item in added:
        db.execute('insert into repos values(?,?,?) on conflict(name) do update set installation=excluded.installation',(item['full_name'],install,json.dumps(DEFAULT)))
    if kind=='pull_request' and added:
        repo, num = payload['repository']['full_name'], int(payload['number'])
        head = payload.get('pull_request', {}).get('head', {}).get('sha')
        now = time.time()
        if head:
            # The delivery insert already holds the SQLite write lock.
            latest = db.execute("select head,state from jobs where repo=? and num=? order by id desc limit 1",
                                (repo,num)).fetchone()
            if latest and latest['head'] == head and (latest['state'] in ('queued','running') or
                                                     (action=='synchronize' and latest['state']=='done')):
                return
            db.execute("""update jobs set state='superseded',finished=?
                          where repo=? and num=? and state='queued'""", (now,repo,num))
        db.execute("insert or ignore into jobs(delivery,repo,num,state,head,queued_at) values(?,?,?,'queued',?,?)",
                   (delivery,repo,num,head,now))
