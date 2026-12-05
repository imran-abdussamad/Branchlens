# Upstream feasibility baseline

Run: https://github.com/imran-abdussamad/Branchlens/actions/runs/47542142889
Engine revision: 8a4dd155f95a7127b23b087c48a4084e8563720b

| Repository | Completed | Failed | Mean elapsed seconds |
| --- | ---: | ---: | ---: |
| date-fns | 7 | 0 | 29.9 |
| Zod | 0 | 7 | 48.1 |
| TanStack Query | 0 | 6 | 130.6 |
| Total | 7 | 13 | |

Source: workflow job logs. Completion is 35%, not detection accuracy.
Elapsed time includes fetch and analysis. The workflow succeeded because it
records failures rather than dropping them. No finding labels were inspected.
The logs alone do not establish root causes for individual failures.

## Follow-up experiment

Keep the same candidate revisions and limits. Batch Git blob reads, index
virtual directories once, reuse source lines and call diagnostic filters,
and log failure stages and exception classes. These address identifiable
inefficiencies in source code, not yet proven causes of the failed runs.
Compare completion and elapsed times after regression verification.
No upstream dependencies are installed; results may be incomplete.
Independent labels and merge-base verification remain outstanding.
