"""GitLab merge request CI adapter; no repository code is executed."""
import argparse,json,os,re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
from review import git
from agent_tools import query
from risk_gate import policy

def render(report):
    if 'summary' in report:
        return str(report['summary'])
    lines=['Decision: '+report['decision']]
    lines+=[f"{f['path']}:{f['line']} {f['message']}" for f in report['findings'][:30]]
    lines += [f"TS{d['code']} at {d['path']}:{d['line']} {d['message']}"
              for d in report.get('compiler_diagnostics', [])[:10]]
    lines+=['Analysis gap: '+gap for gap in report['analysis_gaps'][:10]]
    return '\n'.join(' '.join(line.splitlines()) for line in lines)


def gate(report,config):
    """True when an enforcing policy should fail the pipeline."""
    rules=policy((config or {}).get('risk_gate'))
    if rules['mode']!='enforce':
        return False
    return bool(report['findings']) or bool(rules['block_incomplete'] and
                                             (report['incomplete'] or report.get('compiler_diagnostics')))


def publish(api,project,iid,token,report):
    if urlsplit(api).scheme!='https' or not str(project).isdigit() or not str(iid).isdigit():
        raise ValueError('HTTPS API and numeric project/MR IDs required')
    # Prevent repository-controlled markdown and mentions from rendering.
    body='## BranchLens change impact\n\n'+'\n'.join('    '+line.replace('@','\uff20') for line in render(report)[:12000].splitlines())
    req=Request(f'{api.rstrip("/")}/projects/{project}/merge_requests/{iid}/notes',json.dumps({'body':body}).encode(),{'PRIVATE-TOKEN':token,'Content-Type':'application/json'},method='POST')
    with urlopen(req,timeout=25) as response:return json.load(response)

def main():
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,default=Path.cwd());p.add_argument('--cache',type=Path,default=Path.home()/'.cache/branchlens');p.add_argument('--publish',action='store_true');p.add_argument('--config',type=Path);a=p.parse_args()
    base=os.environ['CI_MERGE_REQUEST_DIFF_BASE_SHA'];head=os.environ.get('CI_MERGE_REQUEST_SOURCE_BRANCH_SHA') or os.environ['CI_COMMIT_SHA']
    if not all(re.fullmatch('[0-9a-f]{40,64}',v) for v in (base,head)):raise ValueError('Invalid commit SHA')
    config=json.loads(a.config.read_text()) if a.config else None
    report=query(a.repo.resolve(),a.cache,'impact_of_diff',{'base':base,'head':head})
    print(json.dumps(report,indent=2))
    if a.publish:publish(os.environ['CI_API_V4_URL'],os.environ['CI_MERGE_REQUEST_PROJECT_ID'],os.environ['CI_MERGE_REQUEST_IID'],os.environ['BRANCHLENS_GITLAB_TOKEN'],report)
    return 1 if gate(report,config) else 0
if __name__=='__main__':raise SystemExit(main())
