import json
from pathlib import Path
import tempfile
import unittest
from engine import analyze
from review import git
from store import init,connect,DEFAULT


class FrameworkReview(unittest.TestCase):
    def review(self,sources,changed):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        repo=root/'repo'
        repo.mkdir()
        git(repo,'init','-q')
        git(repo,'config','user.name','Fixture')
        git(repo,'config','user.email','fixture@example.invalid')
        for path,content in sources.items():
            dest=repo/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(content)
        git(repo,'add','.')
        git(repo,'commit','-qm','Baseline')
        for path in changed:
            with (repo/path).open('a') as dest:
                dest.write('\n// Review edit\n')
        git(repo,'commit','-qam','Review')
        init(root)
        with connect(root) as db:
            first=analyze(repo,'HEAD~1','HEAD',DEFAULT,db)
            self.assertEqual(first,analyze(repo,'HEAD~1','HEAD',DEFAULT,db))
            return first

    def test_next_routers_and_implicit_edges(self):
        sources={'package.json':'{"dependencies":{"next":"*"}}',
            'src/app/layout.tsx':'export default function Layout({children}){return children}',
            'src/app/(store)/orders/page.tsx':"export default async function Orders(){return (await fetch('/api/orders/12')).json()}",
            'src/app/api/orders/[id]/route.ts':'export function GET(){return Response.json({})}',
            'src/app/_draft/page.tsx':'export default function Draft(){}',
            'src/app/help/page.tsx':'export default function Help(){}',
            'src/proxy.ts':"export const config={matcher:'/orders/:path*'}; export function proxy(){}",
            'src/pages/_app.tsx':'export default function App(){}',
            'src/pages/profile.tsx':'export default function Profile(){}',
            'src/pages/api/users.ts':'export default function handler(){}',
            'src/client.ts':"fetch('/api/users'); fetch('/api/orders/12',{method:'POST'})",
            'src/menu.tsx':"import Go from 'next/link'; export const item=<Go href='/orders'>Orders</Go>",
            'other/package.json':'{"name":"other"}','other/page.ts':"fetch('/api/orders/12')"}
        changes=['src/app/layout.tsx','src/proxy.ts','src/app/api/orders/[id]/route.ts','src/pages/_app.tsx','src/pages/api/users.ts']
        result=self.review(sources,changes)
        pairs={(a,b) for a,_,_,b in result['impact_edges']}
        page='src/app/(store)/orders/page.tsx'
        for pair in [(page,changes[0]),(page,changes[1]),(page,changes[2]),('src/menu.tsx',page),('src/pages/profile.tsx',changes[3]),('src/client.ts',changes[4])]:
            self.assertIn(pair,pairs)
        for pair in [('other/page.ts',changes[2]),('src/client.ts',changes[2]),('src/app/help/page.tsx',changes[1]),('src/app/_draft/page.tsx',changes[0]),(changes[2],changes[0])]:
            self.assertNotIn(pair,pairs)

    def test_node_server_mounts_and_conditional_packages(self):
        sources={'package.json':'{"name":"api"}',
          'router.cjs':"const express=require('express'); const router=express.Router(); router.get('/orders/:id',()=>{}); module.exports=router;",
          'server.cjs':"const express=require('express'); const app=express(); const orders=require('./router.cjs'); app.use('/v1',orders);",
          'http.cjs':"const http=require('http'); http.createServer((req,res)=>{if(req.url==='/health' && req.method==='GET')res.end()});",
          'app.js':"fetch('/v1/orders/22');fetch('/health');",
          'bad.js':"fetch('/orders/22'); fetch('/health',{method:'POST'});",
          'pkg/package.json':'{"name":"dual","exports":{".":{"import":"./esm.mjs","require":"./common.cjs"}}}',
          'pkg/esm.mjs':'export function cost(a){return a}',
          'pkg/common.cjs':'exports.cost=function(a){return a}',
          'use.cjs':"const {cost}=require('dual');cost(1)",
          'use.mjs':"import {cost} from 'dual';cost(1)",
          'test/check.cjs':"require('../use.cjs')"}
        changed=['router.cjs','http.cjs','pkg/common.cjs','pkg/esm.mjs']
        result=self.review(sources,changed)
        pairs={(a,b) for a,_,_,b in result['impact_edges']}
        for a,b in [('app.js',changed[0]),('app.js',changed[1]),('use.cjs',changed[2]),('use.mjs',changed[3])]:
            self.assertIn((a,b),pairs)
        for a,b in [('bad.js',changed[0]),('bad.js',changed[1]),('use.cjs',changed[3]),('use.mjs',changed[2])]:
            self.assertNotIn((a,b),pairs)
        self.assertNotIn('test/check.cjs',result['tests'])
