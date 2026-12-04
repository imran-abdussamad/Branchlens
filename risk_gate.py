"""Deterministic review policy; scores are indicators, not probabilities."""
WEIGHTS={'API compatibility':45,'API contract':15,'Migration impact':20,'Call compatibility':45,'Public interface':20,'Route contract':15,'Execution boundary':20,'Dynamic execution':30,'Migration review':15,'Test coverage review':10,'Shared module':5}

def policy(value=None):
    if value is None:value={}
    if not isinstance(value,dict) or set(value)-{'mode','threshold','block_incomplete'}:raise ValueError('Invalid risk policy')
    p={'mode':'advisory','threshold':70,'block_incomplete':False,**value}
    if p['mode'] not in ('advisory','enforce') or type(p['threshold']) is not int or not 1<=p['threshold']<=100 or type(p['block_incomplete']) is not bool:raise ValueError('Invalid risk policy')
    return p

def evaluate(report,config=None):
    p=policy((config or {}).get('risk_gate'))
    from guidance import confidence
    reasons=[];seen=set()
    for f in report['findings']:
        if f['rule']=='Sensitive path':continue
        key=(f['rule'],f.get('path'),f.get('message'))
        if key in seen:continue
        seen.add(key);weight=WEIGHTS.get(f['rule'],10);msg=f.get('message','')
        if f['rule']=='Migration impact' and msg.startswith(('Destructive SQL detected','Migration removed','Existing migration edited')):weight=55
        if f['rule'] in ('API contract','Route contract') and ('was removed' in msg or 'disappeared' in msg):weight=45
        reasons.append(dict(confidence=confidence(f),points=weight,rule=f['rule'],message=msg,path=f.get('path'),line=f.get('line'),revision=f.get('revision'),finding_id=f.get('id')))
    reasons.sort(key=lambda r:(-r['points'],r['rule'],r['path'] or '',r['message']))
    score=min(100,sum(r['points'] for r in reasons))
    missing=sorted(set(report.get('changed_paths',report.get('changes',{})))-set(report.get('analyzed_paths',[])))
    incomplete=bool(missing or report.get('skipped') or report.get('unresolved') or not report.get('analyzed_paths'))
    threshold_hit=score>=p['threshold'];blocked=p['mode']=='enforce' and (threshold_hit or (incomplete and p['block_incomplete']))
    recommendation='block' if threshold_hit else 'review' if reasons or incomplete else 'pass'
    return dict(version=1,score=score,level='high' if score>=70 else 'medium' if score>=30 else 'low',recommendation=recommendation,blocked=blocked,policy=p,incomplete=incomplete,uncovered_paths=missing,reasons=reasons,conclusion='failure' if blocked else 'neutral' if recommendation!='pass' else 'success')

def describe(g):
    lines=[f"Risk score: {g['score']}/100 ({g['level']}); recommendation: {g['recommendation']}; policy: {g['policy']['mode']}; threshold: {g['policy']['threshold']}"]
    if g['incomplete']:lines.append('Static analysis coverage is incomplete; manual review required.')
    for r in g['reasons'][:12]:lines.append(f"+{r['points']} {r.get('confidence','Heuristic')} | {r['rule']}: {r['path']}:{r['line']} [{r['revision']}] — {r['message']}")
    return '\n'.join(lines)
