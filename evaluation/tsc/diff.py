"""Compare real tsc text output before running BranchLens. No scanner imports."""
from collections import Counter
import json
import re
from disk import SAMPLE, WORK

HEADER = re.compile(r'^(?:(.+?)\((\d+),(\d+)\): )?error TS(\d+): (.*)$')
UNRESOLVED = {2307, 2688, 2792, 6053, 6305, 7016}


def read_snapshot(sha):
    status = WORK/(sha+'.rc')
    if not status.exists():
        return None
    code = int(status.read_text())
    text = (WORK/(sha+'.txt')).read_text()
    rows = []
    for line in text.splitlines():
        match = HEADER.match(line)
        if match:
            path, number, col, diagnostic, message = match.groups()
            rows.append(dict(path=path, line=int(number or 0), column=int(col or 0),
                             code=int(diagnostic), message=message))
        elif line.startswith((' ', '\t')) and rows:
            rows[-1]['message'] += ' ' + line.strip()
        elif line.strip():
            return None
    if code not in (0, 1, 2) or bool(rows) != bool(code):
        return None
    return rows


def identity(row, sha):
    path = row['path']
    if not path:
        return (None, row['code'], row['message'])
    parts = path.split('/')
    if '..' in parts or path.startswith('/'):
        raise ValueError('Unexpected diagnostic path')
    root = WORK/'source'/sha
    if parts[0] == 'node_modules':
        root = WORK/'installs'/json.loads((WORK/'mapping.json').read_text())[sha]
    file = root/path
    lines = file.read_text(errors='replace').splitlines() if file.is_file() else []
    source = lines[row['line']-1].strip() if 0 < row['line'] <= len(lines) else row['line']
    return path, row['code'], row['column'], row['message'], source


def subtract(before, after, base, head):
    remaining = Counter(identity(d, base) for d in before)
    added = []
    for d in after:
        key = identity(d, head)
        if remaining[key]:
            remaining[key] -= 1
        else:
            added.append(d)
    return added


def compare(case):
    base, head = case['base'], case['head']
    before, after = read_snapshot(base), read_snapshot(head)
    if before is None or after is None:
        return dict(**case, status='unavailable')
    uncertain = any(not d['path'] or d['code'] in UNRESOLVED or d['path'].startswith('node_modules/')
                    for d in before+after)
    return dict(**case, status='review' if uncertain else 'compiled',
                before=len(before), after=len(after), added=subtract(before, after, base, head),
                removed=subtract(after, before, head, base))


if __name__ == '__main__':
    print(json.dumps(list(map(compare, SAMPLE)), indent=2))
