"""Build reviewer guidance directly from the recorded source evidence."""

def confidence(f):
    rule, msg = f['rule'], f.get('message', '')
    if rule in {'API compatibility', 'API contract', 'Public interface', 'Route contract', 'Execution boundary'}:
        return 'Evidence'
    if rule == 'Migration impact' and msg.startswith(('Destructive SQL detected', 'Migration removed', 'Existing migration edited', 'Migration changes schema objects')):
        return 'Evidence'
    return 'Heuristic'


def enrich(report):
    findings=report['findings']
    priority=['Public interface','Call compatibility','Route contract','Dynamic execution','Migration review','Shared module','Test coverage review']
    findings.sort(key=lambda item:priority.index(item['rule']) if item['rule'] in priority else len(priority))
    questions=[]
    for f in findings:
        path=f['path']
        rule=f['rule']
        callers=[caller for caller,_,_,target in report['impact_edges'] if target==path]
        consumer=min(callers) if callers else 'existing callers'
        prompts={
            'Call compatibility':f'Which argument should the caller at {path} line {f["line"]} supply?',
            'Public interface':f'How does {consumer} handle the changed declaration in {path}?',
            'Execution boundary':f'Can the consumers of {path} run across the updated server/client boundary?',
            'Route contract':f'Which clients still depend on the route previously declared in {path}?',
            'Test coverage review':f'Which test exercises the changed behavior in {path}?',
            'Migration review':f'How can the change in {path} be rolled back?',
            'Shared module':f'Which consumers of {path} need a compatibility check?',
            'Dynamic execution':f'Where is the input validated before the changed call in {path}?',
        }
        question=prompts.get(rule)
        if question and not any(q['text']==question for q in questions):
            questions.append(dict(text=question,path=path,line=f['line'],revision=f['revision']))
        f['confidence']=confidence(f)
    findings.sort(key=lambda f: f['confidence'] != 'Evidence')
    report['questions']=questions
    changed=list(report['changes'])
    if changed:
        path=next((f['path'] for f in findings if f['path'] in changed),changed[0])
        names=report['symbols'].get(path,[])
        scope=path+(' ('+', '.join(names[:3])+')' if names else '')
        sentences=[f'This PR changes {scope}'+(f' and {len(changed)-1} other files.' if len(changed)>1 else '.')]
        if findings:
            lead=next((f for f in findings if f['rule']=='Call compatibility'),findings[0])
            sentences.append(lead['message'])
        if report['tests']:
            sentences.append('Suggested check: '+report['tests'][0]+'.')
        report['summary']=' '.join(sentences)
    return report
