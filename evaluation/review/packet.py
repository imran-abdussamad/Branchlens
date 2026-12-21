"""Generate a blinded form. Do not include predictions, trigger categories or labels."""
from pathlib import Path
import csv
import hashlib
import json

HERE = Path(__file__).resolve().parent
rows = json.loads((HERE/'candidates.json').read_text())
for row in json.loads((HERE.parent/'tsc/api/sample.json').read_text()):
    slug = row['pr'].split('/pull/')[0]
    rows.append(dict(row, compare=slug+'/compare/'+row['base']+'...'+row['head']))
with (HERE/'review.csv').open('w', newline='') as stream:
    out = csv.writer(stream, lineterminator='\n')
    out.writerow(['case','comparison','base','head','decision','path','line','rule','reason','reviewer'])
    for row in sorted(rows, key=lambda r: hashlib.sha256(r['head'].encode()).digest()):
        out.writerow(['case-'+row['head'][:12], row['compare'], row['base'], row['head'], '', '', '', '', '', ''])
