"""Inspect two committed Git revisions without importing project code."""
import argparse
import ast
from collections import defaultdict, deque
from html import escape
from pathlib import Path
import os
import selectors
import subprocess
import time


MAX_GIT_OUTPUT = 32_000_000
GIT_TIMEOUT = 60


class AnalysisLimitExceeded(RuntimeError):
    """Analysis cannot safely proceed within configured resource limits."""


def git(repo, *args):
    command = ['git', '-C', str(repo), *args]
    if os.name != 'posix':
        # Windows selectors cannot monitor subprocess pipes.
        return subprocess.check_output(command, timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL)
    deadline = time.monotonic() + GIT_TIMEOUT
    output = bytearray()
    with subprocess.Popen(command, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as child:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise subprocess.TimeoutExpired(command, GIT_TIMEOUT)
                    chunk = os.read(child.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    if len(output) + len(chunk) > MAX_GIT_OUTPUT:
                        raise AnalysisLimitExceeded('Git output exceeds byte limit')
                    output.extend(chunk)
            if child.wait(timeout=max(0, deadline - time.monotonic())):
                raise subprocess.CalledProcessError(child.returncode, command)
        finally:
            if child.poll() is None:
                child.kill()
    return bytes(output)


def paths(data):
    return data.decode('utf-8', 'replace').rstrip('\0').split('\0') if data else []


def graph(repo, revision):
    files = paths(git(repo, 'ls-tree', '-rz', '--name-only', revision))
    modules = {}
    for path in files:
        if path.endswith('.py'):
            key = path.removeprefix('src/').removesuffix('.py').replace('/', '.')
            modules[key.removesuffix('.__init__')] = path
    consumers = defaultdict(list)
    skipped = []
    for module, path in modules.items():
        try:
            tree = ast.parse(git(repo, 'show', revision + ':' + path))
        except (SyntaxError, ValueError, UnicodeError):
            skipped.append(path)
            continue
        package = module if path.endswith('/__init__.py') else module.rpartition('.')[0]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = package.split('.')[:len(package.split('.')) - node.level + 1] if node.level else []
                base = '.'.join(filter(None, [*prefix, node.module]))
                names = [base, *['.'.join(filter(None, [base, alias.name])) for alias in node.names]]
            else:
                continue
            for name in set(names).intersection(modules):
                if modules[name] != path:
                    consumers[modules[name]].append((path, node.lineno))
    return consumers, skipped


def trace(changed, consumers):
    queue = deque((p, []) for p in sorted(changed))
    seen = set(changed)
    result = {}
    while queue:
        target, chain = queue.popleft()
        for caller, line in sorted(consumers[target]):
            if caller in seen:
                continue
            seen.add(caller)
            evidence = [f'{caller}:{line} imports {target}', *chain]
            result[caller] = evidence
            queue.append((caller, evidence))
    return result


def analyze(repo, base, head):
    head = git(repo, 'rev-parse', '--verify', '--end-of-options', head + '^{commit}').decode().strip()
    base = git(repo, 'rev-parse', '--verify', '--end-of-options', base + '^{commit}').decode().strip()
    base = git(repo, 'merge-base', base, head).decode().strip()
    changed = paths(git(repo, 'diff', '--no-renames', '--name-only', '-z', base, head))
    current, skipped = graph(repo, head)
    previous, old_skipped = graph(repo, base)
    rows = trace(changed, current)
    prior = trace(changed, previous)
    tests = sorted(p for p in {*changed, *rows} if Path(p).name.startswith('test_') or p.endswith('_test.py'))
    existing = set(paths(git(repo, 'ls-tree', '-rz', '--name-only', head)))
    tests = [p for p in tests if p in existing]
    return base, head, changed, rows, {p:c for p,c in prior.items() if p not in rows}, tests, sorted(set(skipped + old_skipped))


def render(report):
    base, head, changed, rows, prior, tests, skipped = report
    def listing(items, empty):
        return '<ul>' + ''.join('<li><code>'+escape(p)+'</code></li>' for p in items) + '</ul>' if items else '<p>'+empty+'</p>'
    def evidence(rows):
        return ''.join('<details><summary>'+escape(p)+'</summary>'+listing(chain,'')+'</details>' for p,chain in sorted(rows.items())) or '<p>No local import path found.</p>'
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Change impact review</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f5f5ef;color:#19392f;font:16px/1.55 system-ui}}main{{max-width:900px;margin:auto;padding:5vw}}header{{border-top:6px solid #18523e;padding-top:20px}}h1{{font:clamp(36px,6vw,64px)/1.05 Georgia,serif;margin:14px 0}}section{{background:white;padding:18px 24px;border:1px solid #daded4;margin:16px 0;border-radius:8px}}h2{{font-size:19px;margin:0 0 8px}}summary{{cursor:pointer;padding:6px 0}}code,summary{{overflow-wrap:anywhere}}</style>
<main><header><small>REPOSITORY REVIEW</small><h1>Change impact</h1><code>{base[:10]} → {head[:10]}</code><p>{len(changed)} changed files · {len(rows)} downstream files at head · {len(tests)} suggested tests</p></header>
<section><h2>Changed files</h2>{listing(changed,'No changes since the merge base.')}</section>
<section><h2>Downstream importers</h2>{evidence(rows)}</section>
<section><h2>Base-only relationships</h2>{evidence(prior)}</section>
<section><h2>Tests to review or run</h2>{listing(tests,'No conventionally named Python tests were linked by imports. Review coverage manually.')}</section>
<section><h2>Analysis coverage</h2><p>Evidence uses static local Python imports. Open a downstream file above to inspect its shortest observed import chain. Dynamic imports and runtime calls require manual review.</p>{listing(skipped,'All indexed Python files parsed successfully.') if not skipped else '<p>Files skipped during parsing</p>'+listing(skipped,'')}</section></main></html>"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo')
    parser.add_argument('base')
    parser.add_argument('head')
    parser.add_argument('-o', '--output', default='impact.html')
    args = parser.parse_args()
    Path(args.output).write_text(render(analyze(args.repo, args.base, args.head)), encoding='utf-8')
