# Valita external client comparison

The six comparisons in pairs.json use the original src/index.ts blobs from
[Valita](https://github.com/badrap/valita) at pinned commits and their first
parents. Three consecutive removal commits exercise deprecated properties,
a default helper and an internal check method. Three later merged fixes
exercise tuples, objects and optional values. The clients are constructed
and stay unchanged in each comparison. No dependency install or upstream
build is needed. These are development controls, excluded from real PR
metrics and from the reserved human review pool.

The independent reference uses the pinned TypeScript 5.9.3 command line
in an isolated temporary directory with the same strict project options.
The initial reference was recorded before running the scanner. Each base
must compile cleanly. Unexpected diagnostic types, compiler failures and
errors in library code fail the check. The scanner must reproduce the exact
file, line, diagnostic number and removed-reference rule, with no extra
findings, other diagnostics or incomplete analyses. The CLI and scanner
share TypeScript, so this comparison cannot detect a shared compiler defect.

With the pinned compiler installed under vendor, run from the repository root.

```sh
git init --bare pool/valita
git -C pool/valita fetch --no-tags --depth=1 https://github.com/badrap/valita.git $(python -c 'import json; print(*sorted({r[k] for r in json.load(open("evaluation/valita/pairs.json")) for k in ("base","head")}))')
python evaluation/valita/check.py
```

Use `--reference` to print only the CLI observations. Never replace frozen
labels to match scanner output.
