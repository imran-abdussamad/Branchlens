"""Entrypoint used only inside disposable BranchLens job containers."""
import json
import re
import sys
import tempfile
from pathlib import Path

MAX_REQUEST_BYTES = 1_000_000
MAX_REPORT_BYTES = 32_000_000
REPO_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", re.ASCII)
SHA_PATTERN = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", re.ASCII)


def request():
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        raise ValueError("Job request exceeds the input limit")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Invalid job request")
    return value


def repository_path(repo, number):
    if not isinstance(repo, str) or not REPO_PATTERN.fullmatch(repo):
        raise ValueError("Invalid repository identifier")
    if any(part in (".", "..") for part in repo.split("/")):
        raise ValueError("Invalid repository identifier")
    if isinstance(number, bool) or not isinstance(number, int) or not 0 < number < 2**31:
        raise ValueError("Invalid pull request number")
    return Path("/workspace") / (repo.replace("/", "@") + ".git")


def fetch():
    data = request()
    repo = data.get("repo")
    number = data.get("number")
    branch = data.get("branch")
    token = data.get("token")
    if not isinstance(branch, str) or not 0 < len(branch) <= 255:
        raise ValueError("Invalid base branch")
    if not isinstance(token, str) or not 0 < len(token) <= 4096:
        raise ValueError("Invalid installation token")
    destination = repository_path(repo, number)
    from github import checkout
    checkout(destination.parent, repo, number, branch, token)
    if not destination.is_dir():
        raise RuntimeError("Repository fetch did not produce the expected repository")
    sys.stdout.write('{"ok":true}')


def analyze():
    data = request()
    repo = data.get("repo")
    number = data.get("number")
    base = data.get("base")
    head = data.get("head")
    config = data.get("config")
    path = repository_path(repo, number)
    if not path.is_dir():
        raise ValueError("Fetched repository is unavailable")
    if not isinstance(base, str) or not SHA_PATTERN.fullmatch(base):
        raise ValueError("Invalid base commit")
    if not isinstance(head, str) or not SHA_PATTERN.fullmatch(head):
        raise ValueError("Invalid head commit")
    if not isinstance(config, dict):
        raise ValueError("Invalid analysis configuration")

    from engine import analyze
    from store import init, transaction
    with tempfile.TemporaryDirectory(prefix="branchlens-analysis-", dir="/tmp") as tmp:
        root = Path(tmp)
        init(root)
        with transaction(root) as db:
            report = analyze(path, base, head, config, db)
    encoded = json.dumps(report, separators=(",", ":"))
    if len(encoded.encode()) > MAX_REPORT_BYTES:
        raise ValueError("Analysis report exceeds the output limit")
    sys.stdout.write(encoded)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("fetch", "analyze"):
        raise SystemExit("Expected fetch or analyze mode")
    if sys.argv[1] == "fetch":
        fetch()
    else:
        if sys.platform.startswith("linux"):
            import resource
            resource.setrlimit(resource.RLIMIT_FSIZE, (64_000_000, 64_000_000))
            resource.setrlimit(resource.RLIMIT_CPU, (240, 250))
        analyze()


if __name__ == "__main__":
    main()
