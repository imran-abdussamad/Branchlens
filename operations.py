"""Single-worker operations. Never log payloads, repository names or credentials."""
import http.client
import json
import logging
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

from database_snapshot import copy_snapshot
from store import transaction

DAY = 86400
logger = logging.getLogger('branchlens')
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())


def log(event, level=logging.INFO, **fields):
    logger.log(level, json.dumps(dict(at=time.time(), level=logging.getLevelName(level), event=event, **fields), separators=(',', ':')))


def scrape(db):
    now = time.time()
    counts = dict(db.execute('select state,count(*) from jobs group by state'))
    total, elapsed, failed, abstained = db.execute("""
        select count(*),sum(finished-queued_at),sum(state='failed'),
               sum(state='failed' or outcome='incomplete') from jobs
        where finished>=? and outcome in ('complete','incomplete','failed')
    """, (now-DAY,)).fetchone()
    oldest = db.execute("select min(queued_at) from jobs where state='queued'").fetchone()[0]
    stamps = dict(db.execute('select name,at from maintenance'))
    data = {
        'queue_depth': counts.get('queued',0),
        'oldest_queued_seconds': max(0, now-(oldest or now)),
        'running_jobs': counts.get('running',0),
        'failed_jobs': counts.get('failed',0),
        'pending_alerts': db.execute("select count(*) from jobs where state='failed' and alerted=0").fetchone()[0],
        'jobs_24h': total,
        'failures_24h': failed or 0,
        'abstentions_24h': abstained or 0,
        'abstention_rate_24h': abstained/total if total else 'NaN',
        'job_latency_seconds_mean_24h': elapsed/total if total else 'NaN',
        'last_backup_timestamp_seconds': stamps.get('backup',0),
        'last_prune_timestamp_seconds': stamps.get('prune',0),
        'last_vacuum_timestamp_seconds': stamps.get('vacuum',0),
        'database_bytes': db.execute('pragma page_count').fetchone()[0]*db.execute('pragma page_size').fetchone()[0],
    }
    return ''.join(f'# TYPE branchlens_{name} gauge\nbranchlens_{name} {value}\n'
                   for name,value in data.items()).encode()


def notify(url, job_id):
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError('Expected HTTPS alert receiver')
    client = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=5)
    try:
        path = (parts.path or '/') + ('?' + parts.query if parts.query else '')
        client.request('POST', path, json.dumps(dict(event='job_exhausted', job_id=job_id)),
                       {'Content-Type':'application/json'})
        if not 200 <= client.getresponse().status < 300:
            raise RuntimeError('Alert rejected')
    finally:
        client.close()


def alerts(root, now):
    with transaction(root) as db:
        rows = db.execute("""select id from jobs where state='failed' and alerted=0
                             and alert_after<=? order by id limit 10""", (now,)).fetchall()
        for row in rows:
            job_id = row['id']
            log('job_exhausted', logging.CRITICAL, job_id=job_id)
            try:
                if os.getenv('BRANCHLENS_ALERT_URL'):
                    notify(os.environ['BRANCHLENS_ALERT_URL'], job_id)
            except Exception:
                log('alert_delivery_failed', logging.ERROR, job_id=job_id)
                db.execute('update jobs set alert_after=? where id=?', (now+300, job_id))
                db.commit()
                break
            db.execute('update jobs set alerted=1 where id=?', (job_id,))
            db.commit()


def backup(root, now):
    folder = Path(os.getenv('BRANCHLENS_BACKUP_DIR') or root/'backups')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.stat().st_mode & 0o077 or folder.is_symlink():
        raise PermissionError('Backup directory must be private')
    dest = folder / f'branchlens-{int(now)}.sqlite'
    copy_snapshot(root/'impact.sqlite', dest)
    for file in folder.glob('branchlens-*.sqlite'):
        stamp = file.stem.removeprefix('branchlens-')
        if stamp.isdecimal() and int(stamp) < now-14*DAY and not file.is_symlink():
            file.unlink()


def maintain(root, now=None):
    now = time.time() if now is None else now
    with transaction(root) as db:
        stamps = dict(db.execute('select name,at from maintenance'))

        def record(name):
            db.execute('insert or replace into maintenance values(?,?)', (name,now))
            db.commit()
            log('maintenance_complete', task=name)

        if now-stamps.get('backup',0) >= DAY:
            try:
                backup(root, now)
                record('backup')
            except Exception as exc:
                log('backup_failed', logging.CRITICAL, error=type(exc).__name__)
                # Reclaim expired sessions even if the backup destination is down.
                db.execute('delete from sessions where expires<=?', (now,))
                return
        if now-stamps.get('prune',0) >= 3600:
            db.execute('delete from sessions where expires<=?', (now,))
            db.execute('delete from deliveries where received<?', (now-30*DAY,))
            db.execute('delete from events where at<?', (now-90*DAY,))
            db.execute("""delete from jobs where finished<? and
                          (state in ('done','superseded') or (state='failed' and alerted=1))""",
                       (now-30*DAY,))
            record('prune')
        if now-stamps.get('vacuum',0) >= 7*DAY:
            # Both caches are disposable and older versions have no timestamps.
            db.execute('delete from cache')
            db.execute('delete from graph_cache_v5')
            db.commit()
            db.execute('vacuum')
            record('vacuum')
