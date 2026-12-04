"""CLI, HTTP JSON API and stdio MCP adapter for the same repository queries."""
import argparse
from http.server import BaseHTTPRequestHandler,HTTPServer
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
from agent_tools import TOOLS,query,schema
from review import git

def serve_mcp(call):
    initialized=False
    for raw in sys.stdin:
        req={}
        try:
            req=json.loads(raw)
            if not isinstance(req,dict) or req.get('jsonrpc')!='2.0':raise ValueError()
            if 'id' not in req:continue
            method=req.get('method');p=req.get('params',{})
            if method=='initialize':
                result={'protocolVersion':'2025-06-18','capabilities':{'tools':{}},'serverInfo':{'name':'branchlens','version':'1.0'}}
                initialized=True
            elif method=='ping':result={}
            elif not initialized:raise ValueError()
            elif method=='tools/list':
                result={'tools':[{'name':k,'description':v,'inputSchema':schema(k)} for k,v in TOOLS.items()]}
            elif method=='tools/call':
                try:
                    value=call(p['name'],p.get('arguments',{}))
                    result={'content':[{'type':'text','text':json.dumps(value)}]}
                except (KeyError,ValueError,OSError,subprocess.SubprocessError) as e:
                    result={'isError':True,'content':[{'type':'text','text':str(e)}]}
            else:raise LookupError()
            reply={'result':result}
        except Exception as e:
            code=-32700 if isinstance(e,json.JSONDecodeError) else -32601 if isinstance(e,LookupError) else -32600
            reply={'error':{'code':code,'message':'Invalid or unsupported request'}}
        reply.update(jsonrpc='2.0',id=req.get('id') if isinstance(req,dict) else None)
        print(json.dumps(reply),flush=True)

def serve_http(call,port):
    token=os.environ.get('BRANCHLENS_API_TOKEN')
    if not token:raise SystemExit('Set BRANCHLENS_API_TOKEN before starting the API')
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            def reply(code,data):
                body=json.dumps(data).encode()
                self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            if not hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+token).encode()):
                return reply(401,{'error':'Unauthorized'})
            tool=self.path.removeprefix('/v1/tools/')
            if self.path!='/v1/tools/'+tool or tool not in TOOLS:return reply(404,{'error':'Unknown route'})
            try:
                size=int(self.headers.get('Content-Length',0))
                if not 0<size<=5_000_000:return reply(413,{'error':'Invalid size'})
                reply(200,call(tool,json.loads(self.rfile.read(size))))
            except (ValueError,KeyError,OSError,subprocess.SubprocessError) as e:reply(400,{'error':str(e)})
    HTTPServer(('127.0.0.1',port),Handler).serve_forever()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,default=Path.cwd());p.add_argument('--cache',type=Path,default=Path.home()/'.cache'/'branchlens')
    p.add_argument('--config',type=Path)
    sub=p.add_subparsers(dest='cmd',required=True)
    for name in TOOLS:
        s=sub.add_parser(name)
        if name in ('impact_of_diff','preflight'):
            s.add_argument('--base',required=True)
            g=s.add_mutually_exclusive_group();g.add_argument('--head');g.add_argument('--patch',type=Path);g.add_argument('--working-tree',action='store_true')
        else:s.add_argument('path');s.add_argument('--head',default='HEAD')
    sub.add_parser('mcp');sub.add_parser('api').add_argument('--port',type=int,default=8765)
    a=p.parse_args();repo=a.repo.resolve()
    config=json.loads(a.config.read_text()) if a.config else None
    def call(name,args):return query(repo,a.cache,name,args,config)
    if a.cmd=='mcp':return serve_mcp(call)
    if a.cmd=='api':return serve_http(call,a.port)
    if a.cmd in ('impact_of_diff','preflight'):
        args={'base':a.base}
        if a.patch:args['patch']=a.patch.read_text()
        elif a.working_tree:
            from agent_tools import revision
            args['patch']=git(repo,'diff','--no-ext-diff','--no-textconv','--binary',revision(repo,a.base),'--').decode()
        elif a.head:args['head']=a.head
    else:args={'path':a.path,'head':a.head}
    print(json.dumps(call(a.cmd,args),indent=2))
if __name__=='__main__':main()
