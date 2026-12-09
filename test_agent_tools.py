import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler,HTTPServer
from unittest.mock import patch

from agent_tools import query
from engine import analyze
from store import DEFAULT, init, transaction
from demo import sample
from summary import explain
from ci.selected import run
from ci.comment import status
from review import git

ROOT=Path(__file__).resolve().parent


class Agents(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.repo=self.root/'project'
        self.repo.mkdir()
        self.base,self.head=sample(self.repo)
        self.cmd=[sys.executable,str(ROOT/'branchlens.py'),'--repo',str(self.repo),'--cache',str(self.root/'cache')]

    def test_cli_patch_mcp_queries(self):
        patchtext=git(self.repo,'diff',self.base,self.head).decode()
        report=query(self.repo,self.root/'cache','impact_of_diff',{'base':self.base,'patch':patchtext})
        self.assertEqual(report['version'],2)
        self.assertEqual(report['decision'],'incomplete')
        self.assertTrue(report['incomplete'])
        self.assertTrue(any('billing/invoice.py' in gap for gap in report['analysis_gaps']))
        self.assertEqual(report['findings'],[])
        self.assertEqual(git(self.repo,'status','--porcelain'),b'')
        requests=[{'id':1,'method':'initialize'}, {'id':2,'method':'tools/list'},
                  {'id':3,'method':'tools/call','params':{'name':'tests_for','arguments':{'path':'billing/invoice.py'}}}]
        data=''.join(json.dumps(dict(r,jsonrpc='2.0'))+'\n' for r in requests)
        res=[json.loads(line)['result'] for line in subprocess.check_output([*self.cmd,'mcp'],input=data,text=True).splitlines()]
        self.assertEqual(len(res[1]['tools']),4)
        self.assertIn('tests/test_checkout.py',json.loads(res[2]['content'][0]['text'])['results'])
        callers=json.loads(subprocess.check_output([*self.cmd,'callers_of','billing/invoice.py']))
        self.assertIn('api/checkout.py',callers['results'])

    def test_customer_model_and_invalid_citation_fallback(self):
        delivered=[]
        class Model(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                records=json.loads(body['messages'][1]['content'])
                delivered.append(records)
                ranking=[]
                for row in reversed(records):
                    e=row['evidence'][0]
                    ref={k:e[k] for k in ('path','line','revision')}
                    if len(delivered)>1:ref['line']=-1
                    ranking.append(dict(id=row['id'],explanation='Review this recorded '+row['rule']+' signal.',citations=[ref]))
                payload=json.dumps({'choices':[{'message':{'content':json.dumps({'ranking':ranking})}}]}).encode()
                self.send_response(200);self.end_headers();self.wfile.write(payload)
        server=HTTPServer(('127.0.0.1',0),Model)
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        cache=self.root/'cache'
        init(cache)
        with transaction(cache) as db:
            report=analyze(self.repo,self.base,self.head,DEFAULT,db)
        self.assertTrue(report['findings'])
        with patch.dict(os.environ,TRIAGE_ENDPOINT=f'http://127.0.0.1:{server.server_port}/v1/chat/completions'):
            self.assertIn('Reviewer priority',explain(report));self.assertEqual(report['triage']['source'],'model')
            self.assertEqual(explain(report),report['summary']);self.assertEqual(report['triage']['source'],'deterministic')
        self.assertEqual(set(delivered[0][0]),{'id','rule','evidence'})

    def test_run_real_recommendation_and_outcomes(self):
        lib=self.repo/'calc.cjs';lib.write_text('exports.sum=()=>1')
        test=self.repo/'calc.test.cjs'
        test.write_text("const {test}=require('node:test');const assert=require('node:assert/strict');const {sum}=require('./calc.cjs');test('sum',()=>assert.equal(sum(),2));")
        git(self.repo,'add','.');git(self.repo,'commit','-qm','Add node test')
        lib.write_text('exports.sum=()=>2');git(self.repo,'commit','-qam','Update total')
        r=query(self.repo,self.root/'cache','impact_of_diff',{'base':'HEAD~1'})
        self.assertEqual(r['version'],2)
        selected=query(self.repo,self.root/'cache','tests_for',{'path':lib.name})
        self.assertIn(test.name,selected['results'])
        self.assertEqual(run(self.repo,test.name),0)
        lib.write_text('exports.sum=()=>3');self.assertEqual(run(self.repo,test.name),1)
        test.write_text("require('node:test').skip('skipped',()=>{})");self.assertEqual(run(self.repo,test.name),3)
        self.assertEqual(status({'conclusion':'success','steps':[{'name':'No executed tests','conclusion':'success'}]}),'Skipped / empty')
