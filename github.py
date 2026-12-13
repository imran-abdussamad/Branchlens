import base64
import json
import os
import re
import subprocess
import time
import urllib.request
from analysis_process import analysis_environment

API = 'https://api.github.com'


def api(path, token, data=None, method=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(API+path,body,{'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','Content-Type':'application/json','User-Agent':'PR-Impact'},method=method)
    with urllib.request.urlopen(req,timeout=25) as response:
        return json.load(response)


def installation_token(installation, repo, *, transfer=False):
    if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo,re.ASCII) or any(part in ('.','..') for part in repo.split('/')):
        raise ValueError('Invalid repository')
    def encode(value):
        return base64.urlsafe_b64encode(value).rstrip(b'=')
    now = int(time.time())
    payload = encode(b'{"alg":"RS256","typ":"JWT"}')+b'.'+encode(json.dumps(dict(iat=now-60,exp=now+480,iss=os.environ['GITHUB_APP_ID'])).encode())
    signature = subprocess.check_output(['openssl','dgst','-sha256','-sign',os.environ['GITHUB_PRIVATE_KEY']],input=payload,timeout=15,env=analysis_environment())
    jwt = (payload+b'.'+encode(signature)).decode()
    permissions = {'contents':'read'} if transfer else {'pull_requests':'read','checks':'write'}
    return api(f'/app/installations/{int(installation)}/access_tokens',jwt,{'repositories':[repo.split('/')[1]],'permissions':permissions})['token']


CHECK_NAME='BranchLens / Change impact'


def start_check(repo,number,head,token):
    from urllib.parse import urlencode
    external=f'branchlens:{repo}:{number}:{head}'
    app=os.environ['GITHUB_APP_ID']
    page=1
    while True:
        query=urlencode(dict(check_name=CHECK_NAME,app_id=app,filter='all',per_page=100,page=page))
        batch=api(f'/repos/{repo}/commits/{head}/check-runs?{query}',token)['check_runs']
        for run in batch:
            if str(run['app']['id'])==app and run.get('external_id')==external:
                return run['id']
        if len(batch)<100:break
        page+=1
    data=dict(name=CHECK_NAME,head_sha=head,external_id=external,status='in_progress')
    return api(f'/repos/{repo}/check-runs',token,data)['id']


def finish_check(repo,run,token,conclusion,title,summary,address=None):
    from html import escape
    # Render repository-controlled text literally inside the GitHub markdown output.
    text=escape(summary[:12000]).replace('@','&#64;')
    data=dict(status='completed',conclusion=conclusion,output=dict(title=title,summary='<pre>'+text+'</pre>'))
    if address:data['details_url']=address
    api(f'/repos/{repo}/check-runs/{run}',token,data,'PATCH')


def report_check(repo,run,token,report,address,config=None):
    from risk_gate import evaluate, describe
    # Never publish a cached legacy score or trust a sandbox-supplied conclusion.
    gate = evaluate(report, config)
    title = {'pass': 'TypeScript — no detected breakage',
             'not_applicable': 'TypeScript — outside scope',
             'review': 'TypeScript — findings require review',
             'incomplete': 'TypeScript — analysis incomplete'}[gate['recommendation']]
    finish_check(repo,run,token,gate['conclusion'],title,describe(report.get('caller_review')),address)
