"""Fetch only the additional frozen Git objects."""
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent))
from fetch import fetch

if __name__ == '__main__':
    manifest = here/'sample.json'
    repos = {row['repo'] for row in json.loads(manifest.read_text())}
    fetch.SOURCES = {name: fetch.SOURCES[name] for name in sorted(repos)}
    fetch.main(manifest)
