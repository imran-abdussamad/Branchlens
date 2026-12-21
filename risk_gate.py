"""Hosted GitHub policy. Only compiler evidence can change the check."""
def policy(value=None):
    if value is None:value={}
    if not isinstance(value,dict) or set(value)-{'mode','threshold','block_incomplete'}:raise ValueError('Invalid risk policy')
    p={'mode':'advisory','threshold':70,'block_incomplete':False,**value}
    if p['mode'] not in ('advisory','enforce') or type(p['threshold']) is not int or not 1<=p['threshold']<=100 or type(p['block_incomplete']) is not bool:raise ValueError('Invalid risk policy')
    return p


def evaluate(report, config=None):
    rules = policy((config or {}).get('risk_gate'))
    # Older configurations can contain a legacy score threshold.
    rules.pop('threshold')
    core = report.get('caller_review')
    if core is None:
        return dict(source='typescript', policy=rules, recommendation='not_applicable',
                    incomplete=False, blocked=False, conclusion='neutral')
    findings = core['findings']
    diagnostics = core.get('compiler_diagnostics', [])
    gaps = core['analysis_gaps']
    if not isinstance(diagnostics, list) or not isinstance(findings, list) or not isinstance(gaps, list):
        raise ValueError('Invalid compiler evidence')
    incomplete = bool(gaps or core['incomplete'] is not False or
                      (not findings and not diagnostics and core['decision'] != 'no_detected_breakage'))
    blocked = rules['mode'] == 'enforce' and bool(findings or ((incomplete or diagnostics) and rules['block_incomplete']))
    result = 'review' if findings or diagnostics else 'incomplete' if incomplete else 'pass'
    return dict(source='typescript', policy=rules, recommendation=result,
                incomplete=incomplete, blocked=blocked,
                conclusion='failure' if blocked else 'success' if result == 'pass' else 'neutral')


def describe(core):
    if core is None:
        return 'No TypeScript sources or project configurations changed. Other languages are outside this check.'
    lines = [f"{len(core['findings'])} compiler findings. {len(core['analysis_gaps'])} analysis gaps."]
    if core.get('resolution_fallbacks'):
        lines.append('Some imports used fallback resolution. Check the report before relying on build compatibility.')
    for item in core['findings'][:12]:
        lines.append(f"{item['rule']} at {item['path']}:{item['line']} — {item['message']}")
    for item in core.get('compiler_diagnostics', [])[:10]:
        lines.append(f"TS{item['code']} at {item['path']}:{item['line']} — {item['message']}")
    for gap in core['analysis_gaps'][:10]:
        lines.append('Analysis gap: ' + gap)
    return '\n'.join(lines)
