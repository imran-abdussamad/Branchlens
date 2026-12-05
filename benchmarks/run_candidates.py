"""Exploratory execution only: do not infer accuracy from unreviewed cases."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {"date-fns/date-fns", "colinhacks/zod", "TanStack/query"}


def command(args, timeout=90, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, check=True,
                          timeout=timeout, **kwargs).stdout.strip()


def run(case):
    start = time.monotonic()
    result = dict(case, report=None, execution="failed")
    stage = "validation"
    try:
        repo, base, head = (case[k] for k in ("repo", "base", "head"))
        if repo not in ALLOWED or not all(re.fullmatch("[0-9a-f]{40}", s) for s in (base, head)):
            raise ValueError("Invalid repository or revision")
        with tempfile.TemporaryDirectory() as directory:
            command(["git", "init", "-q", directory])
            def git(*args):
                return command(["git", "-C", directory, *args])
            git("remote", "add", "origin", "https://github.com/" + repo + ".git")
            stage = "fetch"
            git("fetch", "--no-tags", "--depth=1", "origin", base, head)
            # Exact snapshot comparison, not a claim about historical merge-base ancestry.
            stage = "revision verification"
            for sha in (base, head):
                if git("rev-parse", sha + "^{commit}") != sha:
                    raise ValueError("Revision mismatch")
            env = os.environ.copy()
            env.pop("BRANCHLENS_DEPENDENCY_ROOT", None)
            env["NODE_OPTIONS"] = "--max-old-space-size=1024"
            stage = "analysis"
            raw = command([sys.executable, str(ROOT / "branchlens.py"), "--repo", directory,
                           "preflight", "--base", base, "--head", head],
                          timeout=150, env=env)
            stage = "report validation"
            report = json.loads(raw)
            if (report["base"], report["head"]) != (base, head):
                raise ValueError("Report revision mismatch")
            result.update(report=report, execution="completed")
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        result["failure_stage"] = stage
        result["error_type"] = type(exc).__name__
        result["error"] = str(exc)[:1000]
        if isinstance(exc, subprocess.CalledProcessError):
            result["stderr"] = (exc.stderr or "")[-2000:]
    result["elapsed_seconds"] = round(time.monotonic() - start, 3)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "benchmarks/candidates.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--case-id", action="append", default=[])
    args = parser.parse_args()
    if not 1 <= args.limit <= 20:
        parser.error("limit must be 1–20")
    cases = json.loads(args.manifest.read_text())
    if args.case_id:
        selected = set(args.case_id)
        cases = [case for case in cases if case["id"] in selected]
        if {case["id"] for case in cases} != selected:
            parser.error("unknown case ID")
    results = []
    for case in cases[:args.limit]:
        result = run(case)
        results.append(result)
        args.output.write_text(json.dumps(results, indent=2) + "\n")
        print(case["id"], result["execution"], result["elapsed_seconds"],
              result.get("failure_stage", ""), result.get("error_type", ""), flush=True)
    print("Exploratory runs only; no accuracy claim.")


if __name__ == "__main__":
    main()
