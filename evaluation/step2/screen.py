"""Screen additional snapshots with standalone TypeScript, outside BranchLens."""
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent


def snapshot(repo, sha):
    data = subprocess.check_output(['git', '-C', repo, 'archive', sha])
    with tarfile.open(fileobj=BytesIO(data)) as archive:
        return {'/src/' + m.name: archive.extractfile(m).read().decode(errors='replace')
                for m in archive if m.isfile() and 'node_modules/' not in m.name
                and m.name.endswith(('.ts', '.tsx', '.mts', '.cts', 'package.json'))}


def main():
    cases = json.loads((HERE / 'manifest.json').read_text())[21:]
    command = ['node', '--permission', '--allow-fs-read=./screen.cjs',
               '--allow-fs-read=./reference/*', 'screen.cjs']
    with subprocess.Popen(command, cwd=HERE, text=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        try:
            for case in cases:
                data = [snapshot(case['repo'], case[key]) for key in ('base', 'head')]
                proc.stdin.write(json.dumps(data) + '\n')
                proc.stdin.flush()
                delta = json.loads(proc.stdout.readline())
                print(json.dumps({'pr': case['pr'], 'added': delta,
                                  'counts_match': Counter(str(d['code']) for d in delta) == case['screen']}))
        finally:
            proc.stdin.close()


if __name__ == '__main__':
    main()
