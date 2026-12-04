"""GitLab merge request CI adapter; no repository code is executed."""
import argparse,json,os,re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
from review import git
from agent_tools import query

def publish(api,project,iid,token,report):
    if urlsplit(api).scheme!='https' or not str(project).isdigit() or not str(iid).isdigit():
        raise ValueError('HTTPS API and numeric project/MR IDs required')
    from risk_gate import describe
    body='## BranchLens change impact\n\n'+((describe(report['risk_gate'])+'\n' if report.get('risk_gate') else '')+str(report.get('summary','Analysis completed.')))[:12000]
    # Prevent repository-controlled markdown and mentions from rendering.
    body='## BranchLens change impact\n\n'+ '\n'.join('    '+line.replace('@','＠') for line in body.splitlines()[2:])
    req=Request(f'{api.rstrip("/")}/projects/{project}/merge_requests/{iid}/notes',json.dumps({'body':body}).encode(),{'PRIVATE-TOKEN':token,'Content-Type':'application/json'},method='POST')
    with urlopen(req,timeout=25) as response:return json.load(response)

def main():
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,default=Path.cwd());p.add_argument('--cache',type=Path,default=Path.home()/'.cache/branchlens');p.add_argument('--publish',action='store_true');p.add_argument('--config',type=Path);a=p.parse_args()
    base=os.environ['CI_MERGE_REQUEST_DIFF_BASE_SHA'];head=os.environ.get('CI_MERGE_REQUEST_SOURCE_BRANCH_SHA') or os.environ['CI_COMMIT_SHA']
    if not all(re.fullmatch('[0-9a-f]{40,64}',v) for v in (base,head)):raise ValueError('Invalid commit SHA')
    report=query(a.repo.resolve(),a.cache,'impact_of_diff',{'base':base,'head':head},json.loads(a.config.read_text()) if a.config else None)
    print(json.dumps(report,indent=2))
    if a.publish:publish(os.environ['CI_API_V4_URL'],os.environ['CI_MERGE_REQUEST_PROJECT_ID'],os.environ['CI_MERGE_REQUEST_IID'],os.environ['BRANCHLENS_GITLAB_TOKEN'],report)
    return 1 if report['risk_gate']['blocked'] else 0
if __name__=='__main__':raise SystemExit(main())
