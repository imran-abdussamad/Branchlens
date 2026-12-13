import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
from urllib.error import HTTPError
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import server
import github
from demo import sample
from engine import analyze
from store import DEFAULT,connect,init
from worker import process


class ReviewFlow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.repo=self.root/'repo'
        self.repo.mkdir()
        self.base,self.head=sample(self.repo)
        init(self.root)
        self.db=connect(self.root)
        self.addCleanup(self.db.close)

    def test_review_evidence(self):
        report=analyze(self.repo,self.base,self.head,DEFAULT,self.db)
        self.assertEqual(report['tests'],[])
        self.assertEqual(report['test_coverage'][0]['status'],'no_reference')
        chain=report['downstream']['tests/test_checkout.py']
        self.assertEqual([e[2] for e in chain],['references checkout','references total'])
        self.assertEqual(report['changes']['billing/invoice.py']['ranges'][0],[1,2,1,2])
        self.assertIn('Public interface',[f['rule'] for f in report['findings']])
        count=self.db.execute('select count(*) from cache').fetchone()[0]
        config=dict(DEFAULT,exclude_edges=[['api/checkout.py','billing/invoice.py']])
        self.assertFalse(analyze(self.repo,self.base,self.head,config,self.db)['downstream'])
        self.assertEqual(count,self.db.execute('select count(*) from cache').fetchone()[0])

    def test_delivery_review_comment_feedback(self):
        service=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        threading.Thread(target=service.serve_forever,daemon=True).start()
        self.addCleanup(service.server_close)
        self.addCleanup(service.shutdown)
        url='http://127.0.0.1:'+str(service.server_port)
        payload=json.dumps(dict(action='opened',installation=dict(id=5),repository=dict(full_name='shop/api'),number=7)).encode()
        calls=[]
        pr=dict(title='Require currency',created_at='2026-01-01T00:00:00Z',state='open',head=dict(sha=self.head),base=dict(sha=self.base,ref='main'))
        def fake_api(path,token,data=None,method=None):
            if path.endswith('pulls/7'):
                return pr
            if '/check-runs?' in path:
                runs=[] if not calls else [dict(id=99,app=dict(id=123),external_id=calls[0][2]['external_id'])]
                return {'check_runs':runs}
            calls.append((path,method,data))
            return {"id":99}
        with patch.object(server,'ROOT',self.root),patch.dict(os.environ,dict(WEBHOOK_SECRET='secret',GITHUB_APP_ID='123',GITHUB_APP_SLUG='impact',PUBLIC_URL=url)):
            signature=hmac.new(b'secret',payload,hashlib.sha256).hexdigest()
            def deliver(sig):
                req=urllib.request.Request(url+'/webhook',payload,{'X-Hub-Signature-256':'sha256='+sig,'Content-Type':'application/json','X-GitHub-Delivery':'delivery123','X-GitHub-Event':'pull_request'})
                with urllib.request.urlopen(req) as res:
                    return res.status
            with self.assertRaises(HTTPError) as error:
                deliver('invalid')
            self.assertEqual(error.exception.code,403)
            for _ in range(2):
                self.assertEqual(deliver(signature),202)
            jobs=self.db.execute('select * from jobs').fetchall()
            self.assertEqual(len(jobs),1)
            with patch.object(github,'api',fake_api),patch.object(github,'installation_token',return_value='token'),patch('worker.hosted_review',return_value=analyze(self.repo,self.base,self.head,DEFAULT,self.db)):
                for _ in range(2):
                    process(self.root,self.db,jobs[0])
                    self.db.commit()
            self.assertEqual(calls[-1][:2],('/repos/shop/api/check-runs/99','PATCH'))
            self.assertEqual(calls[-1][2]['conclusion'],'neutral')
            self.assertEqual(sum(path.endswith('/check-runs') for path,_,_ in calls),1)
            with self.assertRaises(HTTPError) as error:
                urllib.request.urlopen(url+'/api/report/1')
            self.assertEqual(error.exception.code,401)
            with patch.object(server,'DEMO',True):
                with urllib.request.urlopen(url+'/api/report/1') as res:
                    report=json.load(res)
                target=report['report']['findings'][0]['id']
                req=urllib.request.Request(url+'/api/report/1',json.dumps(dict(kind='useful',target=target)).encode(),{'Content-Type':'application/json','X-Impact-Request':'review'})
                with urllib.request.urlopen(req) as res:
                    self.assertTrue(json.load(res)['saved'])
                with urllib.request.urlopen(url+'/api/report/1') as res:
                    self.assertEqual(json.load(res)['feedback'][target],'useful')


if __name__=='__main__':
    unittest.main()
