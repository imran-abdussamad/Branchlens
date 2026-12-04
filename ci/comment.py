"""Publish from a trusted reporting job. Reads GitHub job metadata only."""
import json
import os
import subprocess
from html import escape

def gh(path,data=None,method=None):
    args=['gh','api',path]
    if method:args+=['--method',method]
    if data is not None:args+=['--input','-']
    return json.loads(subprocess.check_output(args,input=json.dumps(data).encode() if data is not None else None))

def paged(path,key=None):
    page=1
    while True:
        batch=gh(path+f'?page={page}&per_page=100')
        if key:batch=batch[key]
        yield from batch
        if len(batch)<100:break
        page+=1

def status(job):
    if not job:return 'Not run'
    step=next((s for s in job.get('steps',[]) if s['name']=='Execute selected test'),{})
    markers={s['name'] for s in job.get('steps',[]) if s.get('conclusion')=='success'}
    if 'No executed tests' in markers:return 'Skipped / empty'
    if 'Passed with skips' in markers:return 'Partial — passed with skips'
    outcome=step.get('conclusion')
    if outcome=='success' and job.get('conclusion')=='success':return 'Pass'
    if outcome=='failure':return 'Failed command'
    return 'Incomplete ('+str(job.get('conclusion') or 'unknown')+')'

def main():
    env=os.environ;repo=env['GITHUB_REPOSITORY'];num=int(env['PR_NUMBER']);head=env['PR_HEAD']
    endpoint=f'repos/{repo}'
    if gh(f'{endpoint}/pulls/{num}')['head']['sha']!=head:return
    run=int(env['GITHUB_RUN_ID']);attempt=int(env['GITHUB_RUN_ATTEMPT'])
    jobs={j['name']:j for j in paged(f'{endpoint}/actions/runs/{run}/attempts/{attempt}/jobs','jobs')}
    marker='<!-- branchlens-selected-tests -->'
    lines=[marker,'## BranchLens test results',f'Commit `{head}` · [CI run](https://github.com/{repo}/actions/runs/{run}/attempts/{attempt})','']
    selected=json.loads(env.get('MATRIX') or '{"include":[]}')['include']
    count=int(env.get('COUNT') or 0)
    if env['PLAN_RESULT']!='success':lines.append('Analysis did not complete. No verified test result.')
    elif not count:lines.append('No tests recommended. No tests ran.')
    else:
        for entry in selected:
            result=status(jobs.get('BranchLens test '+str(entry['id'])))
            path=escape(entry['path']).replace('\n',' ').replace('\r',' ').replace('@','&#64;')
            lines.append(f'- **{result}** <code>{path}</code>')
        if count>len(selected):lines.append(f'{count-len(selected)} additional recommendations did not run (matrix limit).')
    body={'body':'\n'.join(lines)}
    comments=f'{endpoint}/issues/{num}/comments'
    prior=next((c for c in paged(comments) if c['user']['login']=='github-actions[bot]' and c['body'].startswith(marker)),None)
    if prior:gh(f"{endpoint}/issues/comments/{prior['id']}",body,'PATCH')
    else:gh(comments,body,'POST')

if __name__=='__main__':main()
