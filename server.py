"""Single-instance GitHub review service."""
import argparse
import ipaddress
from collections import OrderedDict
from operations import log, scrape
import hashlib
import hmac
from http import HTTPStatus
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import signal
import threading
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urlparse
import urllib.request
import github
from store import connect, init, receive, event, transaction
from worker import run
from session_crypto import session_cipher

ROOT=Path(os.getenv('IMPACT_DATA','data'))
DEMO=False
WORKER=None
STOP=threading.Event()


def cookie(name,value,ttl):
    secure='' if DEMO else '; Secure'
    return f'{name}={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={ttl}'+secure


class Limiter:
    def __init__(self):
        self.buckets = OrderedDict()
        self.lock = threading.Lock()

    def allow(self, key, limit):
        with self.lock:
            now = time.monotonic()
            start, count = self.buckets.get(key, (now,0))
            if now-start >= 60:
                start,count = now,0
            self.buckets[key] = start, count+1
            self.buckets.move_to_end(key)
            if len(self.buckets)>8192:
                self.buckets.popitem(last=False)
            return count < limit


limits = Limiter()
ROUTES = {'/','/login','/callback','/overview','/api/home','/api/config',
          '/healthz','/readyz','/metrics','/webhook'}


def route_label(path):
    # Only fixed route names are safe to log, even on malformed requests.
    path = path.partition('?')[0]
    for prefix in ('/report/', '/api/report/'):
        if path.startswith(prefix):
            return prefix+':id'
    return path if path in ROUTES else 'unknown'


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    server_version = 'BranchLens'
    sys_version = ''

    def handle_one_request(self):
        self.started = time.monotonic()
        self.nonce = secrets.token_urlsafe(24)
        self.status = None
        try:
            super().handle_one_request()
        finally:
            if self.status is not None:
                method = self.command if self.command in ('GET','POST','HEAD') else 'other'
                log('access', route=route_label(getattr(self,'path','')), method=method,
                    status=self.status, duration_ms=round((time.monotonic()-self.started)*1000,2))

    def log_request(self, code='-', size='-'):
        self.status = int(code)

    def log_message(self,*args):
        # BaseHTTPRequestHandler formats raw request lines, including OAuth codes.
        log('http_protocol_error', logging.WARNING)

    def end_headers(self):
        nonce = self.nonce
        self.send_header('Content-Security-Policy',
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
            "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if not DEMO or os.getenv('RENDER_EXTERNAL_URL','').startswith('https://'):
            self.send_header('Strict-Transport-Security','max-age=31536000')
        super().end_headers()

    def reply(self,status,body=b'',mime='text/plain',headers=()):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        for key,value in headers:
            self.send_header(key,value)
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_one(self):
        if self.command=='GET' and urlparse(self.path).path in ('/healthz','/readyz'):
            return self.health(urlparse(self.path).path)
        try:
            with transaction(ROOT) as db:
                self.route(db)
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except PermissionError:
            self.reply(403,b'Access denied. Sign in again if your session expired.')
        except (ValueError,KeyError,TypeError,CookieError):
            self.reply(400,b'Invalid request')
        except github.RateLimited as exc:
            self.reply(503,b'GitHub requested backoff',headers=[('Retry-After',str(exc.retry_after))])
        except HTTPError as exc:
            self.reply(403 if exc.code in (401,403,404) else 502,b'GitHub request unsuccessful')
        except Exception as exc:
            log('request_failed', logging.ERROR, error=type(exc).__name__)
            self.reply(500,b'Request failed')

    def health(self,path):
        ready=True
        if path=='/readyz':
            try:
                from contextlib import closing
                with closing(sqlite3.connect(f'{(ROOT / "impact.sqlite").resolve().as_uri()}?mode=ro', uri=True, timeout=1)) as db:
                    db.execute('select 1 from jobs limit 1').fetchone()
                ready=not STOP.is_set() and (DEMO or (WORKER is not None and WORKER.is_alive()))
            except (sqlite3.Error,OSError):
                ready=False
        self.reply(200 if ready else 503,json.dumps({'status':'ok' if ready else 'unavailable','mode':'preview' if DEMO else 'live'}).encode(),'application/json')

    do_GET=do_POST=handle_one

    def client_key(self):
        peer = self.client_address[0]
        # Forwarding headers are untrusted unless the operator pins the proxy network.
        proxies = os.getenv('BRANCHLENS_TRUSTED_PROXIES','')
        if not proxies:
            return peer
        networks = [ipaddress.ip_network(c.strip()) for c in proxies.split(',')]
        try:
            candidate = ipaddress.ip_address(peer)
            chain = ','.join(self.headers.get_all('X-Forwarded-For',[]))
            for hop in reversed(chain.split(',')):
                if not any(candidate in network for network in networks):
                    break
                candidate = ipaddress.ip_address(hop.strip())
            return str(candidate)
        except ValueError:
            return peer

    def route(self,db):
        url=urlparse(self.path)
        path=url.path
        if path=='/metrics' and self.command=='GET':
            token = os.getenv('BRANCHLENS_METRICS_TOKEN','')
            if not token or not hmac.compare_digest(self.headers.get('Authorization','').encode(),
                                                     ('Bearer '+token).encode()):
                return self.reply(403)
            return self.reply(200,scrape(db),'text/plain; version=0.0.4; charset=utf-8')
        auth = path in ('/login','/callback')
        if auth or path.startswith('/api/'):
            key = (self.client_key(), 'login' if auth else 'api')
            if not limits.allow(key, 20 if auth else 180):
                self.close_connection=True
                return self.reply(429,b'Too many requests',headers=[('Retry-After','60')])
        cookies=SimpleCookie()
        cookies.load(self.headers.get('Cookie',''))
        def value(name):
            return cookies[name].value if name in cookies else ''
        def redirect(location,headers=()):
            self.reply(302,headers=[('Location',location),*headers])
        def output(data):
            self.reply(200,json.dumps(data).encode(),'application/json')
        body=b''
        if self.command=='POST':
            lengths = self.headers.get_all('Content-Length', [])
            if self.headers.get_all('Transfer-Encoding') or len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal() or len(lengths[0]) > 10:
                self.close_connection = True
                return self.reply(400,b'Invalid request framing')
            size=int(lengths[0])
            limit=4_000_000 if path=='/webhook' else 65_536
            if not 0<size<=limit:
                self.close_connection = True
                return self.reply(413)
            if self.headers.get_content_type() != 'application/json':
                self.close_connection = True
                return self.reply(415)
            body=self.rfile.read(size)
            if len(body)!=size:
                self.close_connection = True
                return self.reply(400,b'Incomplete request body')
        if path=='/webhook' and self.command=='POST' and not DEMO:
            signature='sha256='+hmac.new(os.environ['WEBHOOK_SECRET'].encode(),body,'sha256').hexdigest()
            if not hmac.compare_digest(signature,self.headers.get('X-Hub-Signature-256','')):
                raise PermissionError()
            receive(db,self.headers['X-GitHub-Delivery'],self.headers['X-GitHub-Event'],json.loads(body))
            db.commit()
            return self.reply(202)
        if self.command=='POST' and not path.startswith('/api/'):
            return self.reply(405,headers=[('Allow','GET')])
        if path=='/login' and not DEMO:
            state=secrets.token_urlsafe(32)
            return redirect('https://github.com/login/oauth/authorize?'+urlencode(dict(client_id=os.environ['GITHUB_CLIENT_ID'],state=state,redirect_uri=os.environ['PUBLIC_URL']+'/callback')),[('Set-Cookie',cookie('state',state,600))])
        if path=='/callback' and not DEMO:
            qs=parse_qs(url.query)
            if not value('state') or not hmac.compare_digest(value('state'),qs['state'][0]):
                raise PermissionError()
            request=urllib.request.Request('https://github.com/login/oauth/access_token',urlencode(dict(client_id=os.environ['GITHUB_CLIENT_ID'],client_secret=os.environ['GITHUB_CLIENT_SECRET'],code=qs['code'][0],redirect_uri=os.environ['PUBLIC_URL']+'/callback')).encode(),headers={'Accept':'application/json'})
            with urllib.request.urlopen(request,timeout=20) as result:
                token=json.load(result)['access_token']
            actor=github.api('/user',token)['login']
            session=secrets.token_urlsafe(32)
            db.execute('delete from sessions where expires<?',(time.time(),))
            db.execute('insert into sessions values(?,?,?,?)',(hashlib.sha256(session.encode()).hexdigest(),session_cipher().encrypt(token.encode()).decode(),actor,time.time()+3600))
            db.commit()
            return redirect('/overview',[('Set-Cookie',cookie('sid',session,3600)),('Set-Cookie',cookie('state','',0))])
        if path=='/' and 'demo' in parse_qs(url.query, keep_blank_values=True):
            return redirect('/overview')
        if path in ('/', '/overview') or path.startswith('/report/'):
            page = Path(__file__).with_name('index.html').read_text()
            for tag in ('script','style'):
                page = page.replace(f'<{tag}>',f'<{tag} nonce="{self.nonce}">')
            return self.reply(200,page.encode(),'text/html; charset=utf-8')
        if not path.startswith('/api/'):
            return self.reply(404)
        if self.command=='POST' and self.headers.get('X-Impact-Request')!='review':
            raise PermissionError()
        session=db.execute('select * from sessions where key=? and expires>?',(hashlib.sha256(value('sid').encode()).hexdigest(),time.time())).fetchone()
        if not DEMO and not session:
            return self.reply(401)
        actor='demo-reviewer' if DEMO else session['actor']
        def allowed(repo,admin=False):
            if DEMO:
                return True
            try:
                perms=github.api('/repos/'+repo,session_cipher().decrypt(session['token'].encode()).decode()).get('permissions',{})
                return perms.get('admin' if admin else 'pull',False)
            except HTTPError as exc:
                if exc.code in (403,404):
                    return False
                raise
        if path=='/api/home' and self.command!='GET':
            return self.reply(405,headers=[('Allow','GET')])
        if path=='/api/config' and self.command!='POST':
            return self.reply(405,headers=[('Allow','POST')])
        if path=='/api/home':
            repos=[]
            visible = None if DEMO else github.visible_repositories(
                session['key'],session_cipher().decrypt(session['token'].encode()).decode())
            for row in db.execute('select * from repos order by name'):
                repo=row['name']
                if DEMO or repo.casefold() in visible:
                    reports=[dict(r) for r in db.execute('select id,num,title,created,head from reports where repo=? order by created desc limit 50',(repo,))]
                    actions=[dict(r) for r in db.execute('select kind,count(*) as count from events where repo=? group by kind',(repo,))]
                    audit=[dict(r) for r in db.execute('select actor,kind,target,at from events where repo=? order by id desc limit 20',(repo,))]
                    jobs=[dict(r) for r in db.execute('select num,state,error from jobs where repo=? order by id desc limit 10',(repo,))]
                    from metrics import metrics
                    repos.append(dict(metrics=metrics(db,repo),name=repo,config=json.loads(row['config']),reports=reports,actions=actions,audit=audit,jobs=jobs))
            return output(dict(actor=actor,repos=repos,install=None if DEMO else 'https://github.com/apps/'+os.environ['GITHUB_APP_SLUG']+'/installations/new'))
        if path=='/api/config' and self.command=='POST':
            req=json.loads(body)
            repo=req['repo']
            if not db.execute('select 1 from repos where name=?',(repo,)).fetchone() or not allowed(repo,True):
                raise PermissionError()
            cfg=req['config']
            if not isinstance(cfg,dict) or set(cfg)-{'ignore','services','branches','exclude_edges','service_hosts','risk_gate'} or not {'ignore','services','branches'}.issubset(cfg) or not isinstance(cfg.get('service_hosts',{}),dict) or not all(isinstance(v,str) for v in cfg.get('service_hosts',{}).values()) or not isinstance(cfg.get('exclude_edges',[]),list) or not all(isinstance(pair,list) and len(pair)==2 and all(isinstance(p,str) for p in pair) for pair in cfg.get('exclude_edges',[])) or not all(isinstance(cfg[k],list) and all(isinstance(v,str) and 0<len(v)<300 for v in cfg[k]) for k in ('branches','ignore')) or not cfg['branches'] or not isinstance(cfg['services'],dict) or not all(isinstance(v,str) for v in cfg['services'].values()):
                raise ValueError()
            from risk_gate import policy
            policy(cfg.get('risk_gate'))
            db.execute('update repos set config=? where name=?',(json.dumps(cfg),repo))
            event(db,repo,None,actor,'settings saved')
            db.commit()
            return output({'saved':True})
        if path.startswith('/api/report/'):
            rid=int(path.rsplit('/',1)[1])
            row=db.execute('select r.* from reports r join repos on name=r.repo where r.id=?',(rid,)).fetchone()
            if not row or not allowed(row['repo']):
                raise PermissionError()
            data=json.loads(row['data'])
            if self.command=='POST':
                req=json.loads(body)
                kind,target=req['kind'],req.get('target','')
                if kind in ('suggest correction','apply correction'):
                    pair=req.get('edge')
                    if not isinstance(pair,list) or len(pair)!=2 or not all(isinstance(v,str) for v in pair):
                        raise ValueError()
                    evidence=data.get('impact_edges',[])+data.get('base_edges',[])
                    if not any((e[0],e[3])==tuple(pair) for e in evidence):
                        raise ValueError()
                    if kind=='apply correction' and not allowed(row['repo'],True):
                        raise PermissionError()
                    db.execute('begin immediate')
                    if kind=='apply correction':
                        cfg=json.loads(db.execute('select config from repos where name=?',(row['repo'],)).fetchone()[0])
                        exclusions=cfg.setdefault('exclude_edges',[])
                        if pair not in exclusions:
                            exclusions.append(pair)
                            db.execute('update repos set config=? where name=?',(json.dumps(cfg),row['repo']))
                    target=json.dumps(pair)
                    if not db.execute('select 1 from events where report=? and actor=? and kind=? and target=?',(rid,actor,kind,target)).fetchone():
                        event(db,row['repo'],rid,actor,kind,target)
                    db.commit()
                    return output({'saved':True})
                if kind in ('useful','dismissed','finding opened','false positive','verified risk'):
                    if kind in ('false positive','verified risk') and not any(f['id']==target and f['rule'] in ('Public interface','Call compatibility','Route contract') for f in data['findings']):
                        raise ValueError()
                    if target not in {f['id'] for f in data['findings']}:
                        raise ValueError()
                elif kind=='test run':
                    if target not in data['tests']:
                        raise ValueError()
                elif kind not in ('opened','regression reported') or target:
                    raise ValueError()
                event(db,row['repo'],rid,actor,kind,target)
                db.commit()
                return output({'saved':True})
            feedback={r['target']:r['kind'] for r in db.execute("select target,kind from events where report=? and actor=? and kind in ('useful','dismissed','test run') order by id",(rid,actor))}
            verdicts={r['target']:r['kind'] for r in db.execute("select target,kind from events where report=? and actor=? and kind in ('false positive','verified risk') order by id",(rid,actor))}
            proposals=[json.loads(item[0]) for item in db.execute("select distinct target from events where report=? and kind='suggest correction'",(rid,))]
            cfg=json.loads(db.execute('select config from repos where name=?',(row['repo'],)).fetchone()[0])
            return output(dict(verdicts=verdicts,can_correct=allowed(row['repo'],True),proposals=proposals,excluded=cfg.get('exclude_edges',[]),report=data,repo=row['repo'],num=row['num'],title=row['title'],feedback=feedback))
        self.reply(404)


def serve_until_stopped(httpd,worker=None,stop=None,grace=20):
    stop=STOP if stop is None else stop
    def request_stop(signum,frame):
        stop.set()
        # shutdown must run outside the serve_forever thread.
        threading.Thread(target=httpd.shutdown,daemon=True).start()
    previous={sig:signal.signal(sig,request_stop) for sig in (signal.SIGTERM,signal.SIGINT)}
    try:
        httpd.serve_forever()
    finally:
        stop.set()
        httpd.server_close()
        if worker is not None:
            worker.join(timeout=grace)
            if worker.is_alive():
                logging.warning('Worker did not drain within shutdown grace; interrupted job will be recovered on restart')
        for sig,handler in previous.items():
            signal.signal(sig,handler)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--demo',action='store_true')
    parser.add_argument('--port',type=int,default=8080)
    args=parser.parse_args()
    DEMO=args.demo
    if DEMO:
        ROOT=ROOT/'demo'
    init(ROOT)
    if DEMO:
        from demo import seed
        seed(ROOT)
    else:
        for key in ('PUBLIC_URL','GITHUB_APP_SLUG','GITHUB_APP_ID','GITHUB_PRIVATE_KEY','GITHUB_CLIENT_ID','GITHUB_CLIENT_SECRET','WEBHOOK_SECRET'):
            if not os.environ.get(key):
                parser.error('Missing '+key)
        if not os.environ['PUBLIC_URL'].startswith('https://'):
            parser.error('PUBLIC_URL must use HTTPS')
        from offline_job import remote_command
        remote_command()  # Refuse live mode without a pinned execution host.
        session_cipher()  # Fail closed if the encryption key is missing or invalid.
        with transaction(ROOT) as db:
            db.execute("delete from sessions where token not like 'gAAAA%'")
        WORKER=threading.Thread(target=run,args=(ROOT,STOP),daemon=True)
        WORKER.start()
    address='127.0.0.1' if DEMO else os.getenv('BIND_ADDRESS','127.0.0.1')
    print(f'Listening on http://{address}:{args.port}',flush=True)
    serve_until_stopped(ThreadingHTTPServer((address,args.port),Handler),WORKER)
