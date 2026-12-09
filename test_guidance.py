import json
import os
from cryptography.fernet import Fernet
import tempfile
from pathlib import Path
import threading
import unittest
import urllib.request
from urllib.error import HTTPError
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from demo import sample
from engine import analyze
from frontend import configured_targets
from store import DEFAULT,connect,init
import server


class ReviewGuidance(unittest.TestCase):
    def test_configured_frontend_imports(self):
        configs={'tsconfig.json':'{"extends":"./tsconfig.base.json"}',
                 'tsconfig.base.json':'{ // shared\n "compilerOptions":{"paths":{"@/*":["./src/*"]},},}',
                 'packages/ui/package.json':'{"name":"@shop/ui","exports":{"./card":"./src/card.tsx"}}'}
        names=['src/price.ts','packages/ui/src/card.tsx',*configs]
        files=dict.fromkeys(names)
        files['src/page.tsx']={'modules':[(p,1,'imports',[]) for p in ('@/price','@shop/ui/card','other')]}
        targets=configured_targets(files,configs)
        self.assertEqual(list(targets.values()),['src/price.ts','packages/ui/src/card.tsx',None])

    def test_correction_permissions_and_future_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            repo=root/'repo'
            repo.mkdir()
            base,head=sample(repo)
            init(root)
            key=Fernet.generate_key()
            with connect(root) as db:
                r=analyze(repo,base,head,DEFAULT,db)
                self.assertIn('total',r['summary'])
                self.assertIn('Call compatibility',[f['rule'] for f in r['findings']])
                self.assertIn('api/checkout.py',r['questions'][0]['text'])
                db.execute('insert into repos values(?,?,?)',('shop/api',1,json.dumps(DEFAULT)))
                db.execute('insert into reports(repo,num,title,head,data,created) values(?,?,?,?,?,0)',('shop/api',1,'Review',head,json.dumps(r)))
                import hashlib
                db.execute('insert into sessions values(?,?,?,?)',(hashlib.sha256(b'session').hexdigest(),Fernet(key).encrypt(b'token').decode(),'reviewer',9999999999))
            svc=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            threading.Thread(target=svc.serve_forever,daemon=True).start()
            url=f'http://127.0.0.1:{svc.server_port}/api/report/1'
            edge=['api/checkout.py','billing/invoice.py']
            def send(kind,edge=edge):
                req=urllib.request.Request(url,json.dumps(dict(kind=kind,edge=edge)).encode(),{'Content-Type':'application/json','Cookie':'sid=session','X-Impact-Request':'review'})
                with urllib.request.urlopen(req) as res:
                    return json.load(res)
            perms={'pull':True,'admin':False}
            try:
                with patch.dict(os.environ,BRANCHLENS_SESSION_KEY=key.decode()),patch.object(server,'ROOT',root),patch.object(server.github,'api',return_value={'permissions':perms}):
                    self.assertTrue(send('suggest correction')['saved'])
                    with self.assertRaises(HTTPError) as err:
                        send('apply correction')
                    self.assertEqual(err.exception.code,403)
                    perms['admin']=True
                    with self.assertRaises(HTTPError) as err:
                        send('apply correction',['unknown',edge[1]])
                    self.assertEqual(err.exception.code,400)
                    self.assertTrue(send('apply correction')['saved'])
                    self.assertTrue(send('apply correction')['saved'])
            finally:
                svc.shutdown()
                svc.server_close()
            with connect(root) as db:
                cfg=json.loads(db.execute('select config from repos').fetchone()[0])
                self.assertEqual(cfg['exclude_edges'],[edge])
                self.assertFalse(analyze(repo,base,head,cfg,db)['downstream'])
