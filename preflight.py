"""Small deterministic agent response; full reports remain available for PR review."""
def compact(report):
    gate=report['risk_gate']
    findings=[{k:f[k] for k in ('rule','confidence','path','line','revision','message')} for f in report['findings']]
    return dict(version=1,base=report['base'],head=report['head'],decision=gate['recommendation'],incomplete=gate['incomplete'],uncovered_paths=gate['uncovered_paths'],skipped=report['skipped'],findings=findings,test_coverage=report['test_coverage'],next_actions=[*(['Review findings before committing'] if findings else []),*(['Run referenced tests'] if report['tests'] else []),*(['Add or identify tests for symbols with no_reference'] if any(r['status']=='no_reference' for r in report['test_coverage']) else []),*(['Review analysis gaps manually'] if gate['incomplete'] else [])])
