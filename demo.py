import json
import subprocess
import tempfile
import time
from pathlib import Path
from engine import analyze
from store import connect,DEFAULT, transaction


def sample(directory, frontend=False, framework=False):
    def git(*args):
        return subprocess.check_output(['git','-C',str(directory),*args]).decode().strip()
    git('init','-q')
    git('config','user.name','Demo')
    git('config','user.email','demo@example.invalid')
    files={'billing/invoice.py':'def total(amount):\n    return amount\n','api/checkout.py':'from billing.invoice import total\n\ndef checkout(amount):\n    return total(amount)\n','tests/test_checkout.py':'from api.checkout import checkout\n\ndef test_total():\n    assert checkout(2) == 2\n'}
    if frontend:
        files={
            'src/price.ts':'export function formatPrice(amount: number) { return String(amount); }',
            'src/PriceTag.tsx':"import { formatPrice } from './price.js';\nexport default function PriceTag() { return <span>{formatPrice(10)}</span>; }",
            'src/PriceTag.test.tsx':"import PriceTag from './PriceTag';\nimport { render } from '@testing-library/react';\ntest('renders price', () => render(<PriceTag />));"
        }
    if framework:
        files={
            'package.json':'{"name":"storefront","dependencies":{"next":"*"}}',
            'app/orders/page.tsx':"export default async function Orders(){const res=await fetch('/api/orders');return <p>{(await res.json()).total}</p>}",
            'app/api/orders/route.ts':"export async function GET(){return fetch('https://orders.internal/orders')}",
            'service/package.json':'{"name":"orders-service","dependencies":{"express":"*"}}',
            'service/server.cjs':"const express=require('express');const app=express();app.get('/orders',(req,res)=>res.json({total:4}));module.exports=app;",
            'service/test/orders.test.cjs':"const {test}=require('node:test');const assert=require('node:assert/strict');const app=require('../server.cjs');test('app is callable',()=>assert.equal(typeof app,'function'));"
        }
    for p,source in files.items():
        path=directory/p
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(source)
    git('add','.')
    git('commit','-qm','Initial checkout')
    base=git('rev-parse','HEAD')
    if framework:
        path=directory/'service/server.cjs'
        path.write_text(path.read_text().replace('total:4','count:4'))
    elif frontend:
        (directory/'src/price.ts').write_text('export function formatPrice(amount: number, currency: string) { return currency + amount; }')
    else:
        (directory/'billing/invoice.py').write_text('def total(amount, currency):\n    return round(amount, 2)\n')
    git('commit','-qam','Require invoice currency')
    return base,git('rev-parse','HEAD')


def seed(root):
    with transaction(root) as db:
        cfg=dict(DEFAULT,services={'Billing':'billing/*','Checkout':'api/*','Storefront':'src/*'})
        repo='example/checkout'
        db.execute('insert or ignore into repos values(?,?,?)',(repo,0,json.dumps(cfg)))
        for number,title in [(18,'Require a currency when calculating invoice totals'),(19,'Require a currency in storefront prices'),(20,'Rename the order count returned to the storefront')]:
            existing=db.execute('select id,data from reports where repo=? and num=?',(repo,number)).fetchone()
            if existing and 'questions' in json.loads(existing['data']):
                continue
            with tempfile.TemporaryDirectory() as tmp:
                directory=Path(tmp)
                base,head=sample(directory, frontend=number==19,framework=number==20)
                if number==20:
                    cfg=dict(cfg,services={**cfg['services'],'Order service':'service/*','Web':'app/*'},service_hosts={'orders.internal':'Order service'})
                report=analyze(directory,base,head,cfg,db)
            if existing:
                db.execute('update reports set head=?,data=? where id=?',(head,json.dumps(report),existing['id']))
                continue
            db.execute('insert into reports(repo,num,title,head,data,created) values(?,?,?,?,?,?)',(repo,number,title,head,json.dumps(report),time.time()))
