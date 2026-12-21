"""Verify the rebuilt compiler inputs against the frozen reference before replay."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = Path("tsc-work").resolve()
sys.path.insert(0, str(HERE))
from diff import read_snapshot


def canonical(rows):
    return sorted(json.dumps(row, sort_keys=True, separators=(",", ":")) for row in rows)


reference = json.loads((HERE / "compiler.json").read_text())
mapping = json.loads((WORK / "mapping.json").read_text())
if set(mapping) != set(reference):
    raise SystemExit(f"Snapshot set drift: expected {len(reference)}, got {len(mapping)}")

for sha, record in reference.items():
    if mapping[sha] != record["inputs"]:
        raise SystemExit(f"Dependency input drift for {sha}")
    install = WORK / "installs" / record["inputs"]
    lock = install / record["lock"]
    if not lock.is_file():
        raise SystemExit(f"Missing frozen lock for {sha}")
    digest = hashlib.sha256(lock.read_bytes()).hexdigest()
    if digest != record["lock_sha256"]:
        raise SystemExit(
            f"Lock hash drift for {sha}; path={lock}; "
            f"expected={record['lock_sha256']}; actual={digest}; "
            f"bytes={lock.stat().st_size}"
        )
    status = WORK / (sha + ".rc")
    if not status.is_file() or int(status.read_text()) != record["returncode"]:
        raise SystemExit(f"Compiler exit-code drift for {sha}")
    actual = read_snapshot(sha)
    if actual is None or canonical(actual) != canonical(record["diagnostics"]):
        raise SystemExit(f"Compiler diagnostic drift for {sha}")

print(f"Verified {len(reference)} frozen compiler snapshots and all dependency lock hashes.")
