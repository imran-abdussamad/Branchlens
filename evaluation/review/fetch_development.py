"""Fetch only frozen development inputs. The held-out set stays sealed."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'tsc'))
from fetch import fetch

if __name__ == '__main__':
    path = HERE/'development.json'
    rows = json.loads(path.read_text())
    allowed = [c for c in json.loads((HERE/'candidates.json').read_text()) if c['split']=='development']
    if not all(row in allowed for row in rows):
        raise ValueError('Expected only frozen development pairs')
    fetch.SOURCES = {row['repo']: fetch.SOURCES[row['repo']] for row in rows}
    fetch.main(path)
