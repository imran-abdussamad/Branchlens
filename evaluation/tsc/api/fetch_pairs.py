"""Fetch the pinned original PR objects into a disposable bare repository pool."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent))
from fetch import fetch

if __name__ == '__main__':
    fetch.SOURCES = {name: fetch.SOURCES[name] for name in ('pool/ky', 'pool/ofetch')}
    fetch.main(here/'sample.json')
