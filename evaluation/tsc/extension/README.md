# Additional compiler sample

Freeze the next four eligible PRs per repository in the same six local pools, in descending pull number order. Exclude the original 200 PRs and 23-pair compiler sample by URL and head. Require 1–350 changed TypeScript lines, changes beyond declarations, root tsconfig.json and package.json at both revisions, and both dependency input hashes already available in the original reference run. No substitutions. Fourteen pairs qualify. This convenience sample favors stable dependency sets and shares some base commits with the earlier sample.

Run the on-disk compiler and review diagnostic differences before any predictions. Use the same scoring rule and preserve every incomplete or unavailable result.

## Reproduce

From the same disposable project checkout used for the original reference and declaration replay, run the following commands. The compiler step verifies the matching lock hashes, reuses the existing installations and runs tsc with networking disabled. It writes the diagnostics comparison to tsc-work/extension/reference.json. Compare it with [the reviewed labels](labels.json) before continuing. The replay also checks for diagnostic drift.

```sh
python evaluation/tsc/extension/fetch_pairs.py
python evaluation/tsc/extension/reference.py
python evaluation/tsc/extension/replay.py > extension-results.json
```

## Results

[BranchLens reports](results.json) cover 14 PRs and 19 unique commits. Eight reviews were incomplete (57.14%). Four consola reviews lacked printj. Four others flagged new compiler diagnostics outside the broken-caller rule. The two ky reviews reported test diagnostics beyond the configured tsc comparison. The remaining six reviews completed.

Six pairs had usable reference labels. Eight had unresolved imports in the on-disk reference, including the four defu pairs. Keep those eight out of the precision calculation even when BranchLens completed. No predicted callers or confirmed broken pre-existing callers occurred in the six scored pairs. Precision and recall are undefined.

Across this extension and the previous 23 PRs, 17 of 37 reviews were incomplete (45.95%). Twenty PRs were scoreable, with just one labelled prediction. The 95% Wilson lower bound remains 20.65%. The precision gate fails. Neither these results nor the original replay establish production accuracy.
