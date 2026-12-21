"""Frozen external clients. Run tsc on disk before any BranchLens invocation."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OPTIONS = dict(strict=True, target="ES2022", module="NodeNext", types=[], noEmit=True)
CONFIG = json.dumps(dict(compilerOptions=OPTIONS, files=["index.ts", "client.ts"]))
CASES = json.loads((HERE/"pairs.json").read_text())


def snapshot(sha, client):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Expected pinned Git object")
    source = subprocess.check_output(["git", "-C", "pool/valita", "show", sha+":src/index.ts"])
    return {"index.ts": source.decode(), "client.ts": client, "tsconfig.json": CONFIG}


def reference(files):
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            (Path(tmp)/name).write_text(text)
        result = subprocess.run(["node", ROOT/"vendor/node_modules/typescript/bin/tsc",
                                 "--pretty", "false"], cwd=tmp, text=True, capture_output=True, timeout=60)
    sites = []
    for line in result.stdout.splitlines():
        match = re.fullmatch(r"client.ts\((\d+),\d+\): error TS(2339|2551): .*", line)
        if not match:
            raise RuntimeError(line)
        sites.append([int(match[1]), int(match[2])])
    if result.stderr or result.returncode not in ((1, 2) if sites else (0,)):
        raise RuntimeError(result.stderr or "Unexpected tsc exit")
    return sites


def main():
    pairs = [(snapshot(row["base"], row["client"]), snapshot(row["head"], row["client"]))
             for row in CASES]
    labels = []
    for base, head in pairs:
        if reference(base):
            raise ValueError("Base client must compile cleanly")
        labels.append(reference(head))
    if sys.argv[1:] == ["--reference"]:
        print(json.dumps(labels))
        return
    if labels != json.loads((HERE/"reference.json").read_text()):
        raise ValueError("Independent CLI diagnostics changed")
    for row, (base, head), expected in zip(CASES, pairs, labels, strict=True):
        payload = dict(base=base, head=head, changed=["index.ts"], gaps=[],
                       base_sha=row["base"], head_sha=row["head"])
        report = json.loads(subprocess.check_output(["node", ROOT/"symbol_core.cjs"],
                            input=json.dumps(payload).encode(), timeout=90))
        actual = sorted((f["path"], f["line"], f["code"], f["rule"]) for f in report["findings"])
        wanted = sorted(("client.ts", line, code, "Removed symbol reference") for line, code in expected)
        if actual != wanted or report["incomplete"] or report.get("compiler_diagnostics"):
            raise ValueError((row["head"], wanted, actual, report["analysis_gaps"]))
        print(row["head"], len(actual), "matched")


if __name__ == "__main__":
    main()
