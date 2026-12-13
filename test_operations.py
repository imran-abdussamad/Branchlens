import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError

from cryptography.fernet import Fernet
import github
import operations as ops
import server
import worker
from store import init, receive, transaction


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        init(self.root)
        settings = patch.dict(os.environ, BRANCHLENS_ALERT_URL='', BRANCHLENS_BACKUP_DIR='')
        settings.start()
        self.addCleanup(settings.stop)

    def push(self, delivery, sha, num=1):
        with transaction(self.root) as db:
            receive(db,delivery,'pull_request',dict(action='synchronize',installation=dict(id=1),
                    repository=dict(full_name='org/repo'), number=num,
                    pull_request=dict(head=dict(sha=sha*40))))

    def test_existing_queue_schema_upgrades_without_losing_jobs(self):
        with transaction(self.root) as db:
            db.execute('drop table jobs')
            db.execute("""create table jobs(id integer primary key,delivery text unique,
                         repo text,num integer,state text,attempts integer default 0,
                         available real default 0,error text)""")
            db.execute("insert into jobs(delivery,state) values('existing','queued')")
        init(self.root)
        with transaction(self.root) as db:
            row = db.execute('select * from jobs').fetchone()
            self.assertEqual(row['delivery'],'existing')
            self.assertIsNone(row['head'])
            self.assertGreater(row['queued_at'],0)

    def test_pending_coalescing_and_migration(self):
        self.push('a','a')
        self.push('b','b')
        self.push('repeat','b')
        self.push('other','b',2)
        init(self.root)
        with transaction(self.root) as db:
            self.assertEqual(db.execute('select count(*) from deliveries').fetchone()[0],4)
            self.assertEqual([tuple(r) for r in db.execute('select delivery,state from jobs order by id')],
                             [('a','superseded'),('b','queued'),('other','queued')])

    def test_new_push_during_failed_run(self):
        self.push('a','a')
        def fail(*args):
            self.push('b','b')
            raise RuntimeError('sensitive')
        with patch.object(worker,'process',side_effect=fail):
            worker.run_once(self.root)
        with transaction(self.root) as db:
            self.assertEqual([r[0] for r in db.execute('select state from jobs order by id')],
                             ['superseded','queued'])

    def test_late_delivery_does_not_reanalyze_completed_head(self):
        self.push('b','b')
        with patch.object(worker,'process',return_value='complete'):
            worker.run_once(self.root)
        self.push('a','a')
        pr = dict(state='open',base=dict(ref='main'),head=dict(sha='b'*40))
        with patch.object(github,'installation_token',return_value='token'), \
             patch.object(github,'api',return_value=pr), patch.object(worker,'hosted_review') as run:
            worker.run_once(self.root)
            run.assert_not_called()
        with transaction(self.root) as db:
            self.assertEqual(db.execute('select state from jobs where delivery="a"').fetchone()[0],'superseded')

    def test_metrics_and_durable_alert(self):
        for i,outcome in enumerate(('complete','incomplete','outside')):
            self.push(str(i),'a',i)
            with patch.object(worker,'process',return_value=outcome):
                worker.run_once(self.root)
        self.push('fail','f',10)
        with transaction(self.root) as db:
            db.execute("update jobs set attempts=4 where delivery='fail'")
        with patch.dict(os.environ, BRANCHLENS_ALERT_URL='https://example.invalid/hook'), \
             patch.object(ops,'notify',side_effect=[OSError(),None]) as sent, \
             patch.object(worker,'process',side_effect=RuntimeError('secret')), \
             self.assertLogs('branchlens') as logs:
            worker.run_once(self.root)
            ops.alerts(self.root,time.time())
            self.assertEqual(sent.call_count,1)
            ops.alerts(self.root,time.time()+301)
            self.assertEqual(sent.call_count,2)
            self.assertNotIn('secret',str(logs.output))
        with transaction(self.root) as db:
            result = ops.scrape(db).decode()
            self.assertIn('branchlens_pending_alerts 0',result)
            self.assertIn('branchlens_failures_24h 1',result)
            self.assertIn('branchlens_abstention_rate_24h 0.666',result)
            self.assertIn('branchlens_jobs_24h 3',result)

    def test_retention_and_vacuum(self):
        now = time.time()
        with transaction(self.root) as db:
            for table in ('cache','graph_cache_v5'):
                db.execute(f"insert into {table} values('key','value')")
            db.execute("insert into deliveries values('old',1),('new',?)",(now,))
            db.execute("insert into events(at) values(1),(?)",(now,))
            db.execute("insert into sessions(key,expires) values('old',1),('new',?)",(now+3600,))
        ops.maintain(self.root,now)
        ops.maintain(self.root,now+30)
        with transaction(self.root) as db:
            for table, expected in [('cache',0),('graph_cache_v5',0),('events',1),
                                    ('deliveries',1),('sessions',1),('maintenance',3)]:
                self.assertEqual(db.execute(f'select count(*) from {table}').fetchone()[0],expected)
        self.assertEqual(len(list((self.root/'backups').glob('*.sqlite'))),1)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        init(self.root)
        settings = patch.multiple(server,ROOT=self.root,DEMO=False,limits=server.Limiter())
        settings.start()
        self.addCleanup(settings.stop)
        svc = ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        threading.Thread(target=svc.serve_forever,daemon=True).start()
        self.addCleanup(svc.server_close)
        self.addCleanup(svc.shutdown)
        self.port=svc.server_port

    def get(self, path, **headers):
        conn = http.client.HTTPConnection('127.0.0.1',self.port,timeout=3)
        try:
            conn.request('GET',path,headers=headers)
            res=conn.getresponse()
            return res.status,res.headers,res.read()
        finally:
            conn.close()

    def test_private_metrics_headers_logs_and_limits(self):
        with patch.dict(os.environ,BRANCHLENS_METRICS_TOKEN='metrics-secret'), self.assertLogs('branchlens') as logs:
            self.assertEqual(self.get('/metrics')[0],403)
            self.assertIn(b'queue_depth',self.get('/metrics',Authorization='Bearer metrics-secret')[2])
            _,headers,body=self.get('/')
            nonce=body.split(b'<script nonce="')[1].split(b'"')[0].decode()
            self.assertIn('nonce-'+nonce,headers['Content-Security-Policy'])
            self.assertIn('max-age=',headers['Strict-Transport-Security'])
            self.assertNotIn(nonce,self.get('/')[1]['Content-Security-Policy'])
            self.get('/callback?code=oauth-secret&state=private-value')
            for path,category,maximum in [('/login','login',20),('/api/home','api',180)]:
                for _ in range(maximum):
                    server.limits.allow(('127.0.0.1',category),maximum)
                status,headers,_=self.get(path)
                self.assertEqual(status,429)
                self.assertIn('Retry-After',headers)
        self.assertIn('/callback',str(logs.output))
        for value in ('oauth-secret','private-value','metrics-secret'):
            self.assertNotIn(value,str(logs.output))

    def test_forwarding_header_requires_trusted_proxy(self):
        with patch.dict(os.environ,BRANCHLENS_TRUSTED_PROXIES=''):
            self.get('/api/home', **{'X-Forwarded-For':'192.0.2.1'})
            self.assertIn(('127.0.0.1','api'), server.limits.buckets)
        with patch.dict(os.environ,BRANCHLENS_TRUSTED_PROXIES='127.0.0.1/32'):
            self.get('/api/home', **{'X-Forwarded-For':'192.0.2.1, 192.0.2.2'})
            self.assertIn(('192.0.2.2','api'),server.limits.buckets)
            self.assertNotIn(('192.0.2.1','api'),server.limits.buckets)

    def test_dashboard_uses_one_cached_listing(self):
        key=Fernet.generate_key()
        with transaction(self.root) as db:
            db.execute('insert into sessions values(?,?,?,?)',
                       (hashlib.sha256(b'sid').hexdigest(),Fernet(key).encrypt(b'token').decode(),'user',time.time()+60))
            db.executemany('insert into repos values(?,1,?)', [('org/'+name,'{}') for name in ('x','y','private')])
        with patch.dict(os.environ,BRANCHLENS_SESSION_KEY=key.decode(),GITHUB_APP_SLUG='app'), \
             patch.object(github,'api',return_value=[dict(full_name='org/x',permissions=dict(pull=True))]) as call:
            for _ in range(2):
                result=json.loads(self.get('/api/home',Cookie='sid=sid')[2])
                self.assertEqual([r['name'] for r in result['repos']],['org/x'])
            self.assertEqual(call.call_count,1)


class GitHubBackoff(unittest.TestCase):
    def test_paginated_session_cache(self):
        rows=[dict(full_name=f'org/{i}',permissions=dict(pull=True)) for i in range(100)]
        with patch.dict(github._access,clear=True), patch.object(github,'api',side_effect=[rows,[],[],[]]) as fetch:
            self.assertEqual(len(github.visible_repositories('first','a')),100)
            self.assertFalse(github.visible_repositories('second','b'))
            with patch.object(github.time,'monotonic',return_value=time.monotonic()+31):
                self.assertFalse(github.visible_repositories('first','a'))
            self.assertEqual(fetch.call_count,4)

    def test_retry_reads_and_back_off(self):
        def error(code,headers=None,body=b''):
            return HTTPError('https://api.github.com',code,'error',headers or {},io.BytesIO(body))
        with patch.object(github.urllib.request,'urlopen',side_effect=[error(503),io.BytesIO(b'[]')]), \
             patch.object(github.time,'sleep') as wait:
            self.assertEqual(github.api('/user/repos','a'),[])
            wait.assert_called_once()
        with patch.dict(github._cooldowns,clear=True), patch.object(github.urllib.request,'urlopen',
                side_effect=error(403,body=b'secondary rate limit')) as fetch:
            for _ in range(2):
                with self.assertRaises(github.RateLimited):
                    github.api('/user/repos','b')
            self.assertEqual(fetch.call_count,1)
