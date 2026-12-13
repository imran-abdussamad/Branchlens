"""Read-only Action. The runner never checks out or executes PR files."""
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from offline_job import container, payload


def main():
    pr = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())['pull_request']
    base, head = pr['base']['sha'], pr['head']['sha']
    image = Path(sys.argv[1]).read_text().strip()
    data = payload(os.environ['GITHUB_REPOSITORY'], base, head, os.environ.pop('GH_TOKEN'))
    report = json.loads(container(data, image, action=True))
    if report['head'] != head or report['decision'] not in ('no_detected_breakage', 'review', 'incomplete'):
        raise ValueError('Unexpected review result')
    # Only trusted labels and counts enter workflow Markdown.
    Path(os.environ['RUNNER_TEMP'], 'branchlens-report.json').write_text(json.dumps(report))
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
        print('## BranchLens', report['decision'], file=summary)
        print(f"{len(report['findings'])} findings · {len(report['analysis_gaps'])} gaps · "
              f"{len(report['tests'])} candidate tests", file=summary)
        if report.get('resolution_fallbacks'):
            print('Some imports used fallback resolution. See resolution_fallbacks in the artifact.', file=summary)
        print('See the report artifact for locations and suggested tests.', file=summary)


if __name__ == '__main__':
    main()
