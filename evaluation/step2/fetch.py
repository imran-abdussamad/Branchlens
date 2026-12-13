"""Fetch the fixed evaluation snapshots into bare repositories without checking out code."""
import json
from pathlib import Path
import subprocess

SOURCES = {
    "corpus/mitt": "developit/mitt",
    "corpus/p-queue": "sindresorhus/p-queue",
    "corpus/tiny-invariant": "alexreardon/tiny-invariant",
    "pool/consola": "unjs/consola",
    "pool/defu": "unjs/defu",
    "pool/ky": "sindresorhus/ky",
    "pool/mitt": "developit/mitt",
    "pool/ofetch": "unjs/ofetch",
    "pool/p-queue": "sindresorhus/p-queue",
    "pool/tiny-invariant": "alexreardon/tiny-invariant",
    "pool/tinybench": "tinylibs/tinybench",
    "pool/tinyspy": "tinylibs/tinyspy",
    "pool/ufo": "unjs/ufo",
    "pool/valtio": "pmndrs/valtio",
    "pool/zustand": "pmndrs/zustand"
}


def main(manifest=None):
    cases = json.loads((manifest or Path(__file__).with_name("manifest.json")).read_text())
    for directory, slug in SOURCES.items():
        commits = sorted({case[key] for case in cases if case["repo"] == directory
                          for key in ("base", "head")})
        for sha in commits:
            if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
                raise ValueError("Invalid commit ID")
        if not Path(directory).exists():
            subprocess.run(["git", "init", "--bare", directory], check=True)
        git = ["git", "-C", directory]
        if subprocess.check_output(git + ["rev-parse", "--is-bare-repository"]).strip() != b"true":
            raise ValueError(f"Expected a bare repository at {directory}")
        subprocess.run(git + ["fetch", "--no-tags", "--depth=1",
                              f"https://github.com/{slug}.git",
                              *(f"{sha}:refs/step2/{sha}" for sha in commits)], check=True)
        for sha in commits:
            subprocess.run(git + ["cat-file", "-e", sha + "^{commit}"], check=True)


if __name__ == "__main__":
    main()
