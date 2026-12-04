import json
import time


def metrics(db,repo):
    reports={row['id']:row for row in db.execute('select * from reports where repo=?',(repo,))}
    events=list(db.execute('select * from events where repo=? order by id',(repo,)))
    opened={e['report'] for e in events if e['kind']=='opened'}
    votes={}
    verdicts={}
    first={}
    runs=set()
    incidents=set()
    for e in events:
        rid=e['report']
        if rid not in reports:
            continue
        if e['kind'] in ('useful','dismissed'):
            votes[rid,e['actor'],e['target']]=e['kind']
        if e['kind'] in ('verified risk','false positive'):
            verdicts[rid,e['actor'],e['target']]=e['kind']
        if e['kind']=='test run':
            runs.add((rid,e['target']))
        if e['kind']=='regression reported':
            incidents.add(rid)
        if e['actor']!='app':
            first.setdefault(rid,e['at'])
    accepted={rid for (rid,_,_),vote in votes.items() if vote=='useful'}
    breaking=set()
    tests=0
    delays=[]
    weeks=set()
    for rid,r in reports.items():
        d=json.loads(r['data'])
        tests+=len(d['tests'])
        breaking.update((rid,f['id']) for f in d['findings'] if f['rule']=='Public interface')
        if rid in first and d.get('opened_at'):
            delays.append(max(0,first[rid]-d['opened_at'])/60)
        weeks.add(int((time.time()-r['created'])//604800))
    interface=[v for (rid,_,fid),v in votes.items() if (rid,fid) in breaking]
    return {'False positives among reviewed contract risk votes':f'{list(verdicts.values()).count("false positive")} / {len(verdicts)}','Reports opened':f'{len(opened)} / {len(reports)}','Opened with useful finding':f'{len(opened & accepted)} / {len(reports)}','Dismissed interface votes':f'{interface.count("dismissed")} / {len(interface)}','Suggested tests marked run':f'{len(runs)} / {tests}','Reports with reported regression':len(incidents),'Mean minutes from PR open to first review action':round(sum(delays)/len(delays),1) if delays else 'No observations','PRs analyzed in last 7 days':len({r['num'] for r in reports.values() if time.time()-r['created']<604800}),'Active in both last two 7-day periods':'Yes' if {0,1}<=weeks else 'No'}
