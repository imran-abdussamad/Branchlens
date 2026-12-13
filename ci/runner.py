"""Runner-only PR backstop. No external service or repository code execution."""
import os,sys,json,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agent_tools import query
from outcomes import measure,sites
from comment import gh,paged
from html import escape

def main():
    event=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text()); pr=event['pull_request']; head=pr['head']['sha']; base=pr['base']['sha']; repo=Path(os.environ['SOURCE']); endpoint='repos/'+os.environ['GITHUB_REPOSITORY']; num=pr['number']
    if gh(f'{endpoint}/pulls/{num}')['head']['sha']!=head:return
    report=query(repo,Path(os.environ['RUNNER_TEMP'])/'branchlens-cache','impact_of_diff',dict(base=base,head=head))
    marker='<!-- branchlens-runner-v1:'; url=f'{endpoint}/issues/{num}/comments'
    prior=next((c for c in paged(url) if c['user']['login']=='github-actions[bot]' and c['body'].startswith(marker)),None)
    state=dict(head=head,sites=sites({**report,'findings':report['findings'][:30]}),observations=[],published_sites=0)
    if prior:
        old=json.loads(base64.b64decode(prior['body'].split('-->',1)[0][len(marker):]))
        state['observations']=old['observations'];state['published_sites']=old['published_sites']
        if old['head']!=head:
            # Only attribute the synchronize event to the PR author when the actor matches.
            if event.get('action')=='synchronize' and event['sender']['login']==pr['user']['login']:
                for site in measure(repo,old,head):
                    state['observations'].append(dict(previous_head=old['head'],head=head,**site))
    if not prior or old['head']!=head:state['published_sites']+=len(state['sites'])
    gate=report; lines=['## BranchLens PR backstop',f"Decision: **{gate['decision']}**",f"Author follow-up edits at flagged call sites: {len(state['observations'])} / {state['published_sites']} published site observations (not verified fixes)."]
    for f in report['findings'][:30]:lines.append('- '+escape(f"{f['confidence']} | {f['path']}:{f['line']} — {f['message']}").replace('@','&#64;').replace('\n',' '))
    if len(report['findings'])>30:lines.append('Additional findings in runner JSON.')
    for gap in report['analysis_gaps'][:10]:lines.append('- Gap: '+escape(gap[:500]).replace('@','&#64;').replace('\n',' '))
    Path(os.environ['RUNNER_TEMP'],'branchlens-report.json').write_text(json.dumps(report))
    if gh(f'{endpoint}/pulls/{num}')['head']['sha']!=head:return
    body={'body':marker+base64.b64encode(json.dumps(state).encode()).decode()+'-->\n'+'\n'.join(lines)}
    if prior:gh(f"{endpoint}/issues/comments/{prior['id']}",body,'PATCH')
    else:gh(url,body,'POST')
if __name__=='__main__':main()
