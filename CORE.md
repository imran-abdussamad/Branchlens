# TypeScript-first core (experimental)
Primary CLI: `python branchlens.py --repo /path preflight --base HEAD --working-tree` (tracked changes only), or `--base BASE --head HEAD`. MCP preflight and runner PR backstop use the same checker. No risk score or heuristic findings in core output. Existing file-level tools, dashboard, Go, Python, framework and GitLab implementations are legacy, not part of the core precision claim.

The checker compares resolved call symbols across Git snapshots and reports newly introduced argument/arity/overload diagnostics at unchanged calls to changed declarations. Test references are direct resolved calls, not runtime coverage. No-reference is not proof of no coverage. Removed/renamed declarations are checked against prior resolved identifier references and newly introduced checker diagnostics on unchanged source lines. A unique same-file declaration with matching name-normalized text is offered only as a possible replacement. Safe coordinated renames do not produce findings. Nested tsconfig.json and tsconfig.*.json files are evaluated independently using compiler include/exclude and extends parsing; duplicate findings are removed. Cross-project build outputs, external dependencies, custom-named configs, standard library availability, declaration identity collisions, and changed reference lines remain limitations. No project code is executed. Compiler option diagnostics are surfaced as gaps. The workflow is advisory.

Run `python benchmark_core.py` for six synthetic cases. This is a smoke test, not independent validation. Release gate: independently labelled real PRs, exact call-site matching, >90% precision, report recall and abstentions, and no expansion until validated. Existing legacy tests targeting the former preflight schema need migration; no claim of full suite passing.

Run `python -m unittest test_core_projects` for removal, safe rename and multi-project regression tests.

### Dependency and project resolution update
The bundled compiler and standard libraries are both TypeScript 5.8.3 (chosen to match the available complete distribution). Project references are passed to the compiler with source redirects enabled. Missing generated declarations remain explicit analysis gaps. For installed dependency declarations, set `BRANCHLENS_DEPENDENCY_ROOT` to the trusted checkout root; no package code is executed and no install is performed. The same declarations are used for both revisions, so dependency-version changes are not verified. Symlinked packages are not traversed. Rename candidates can cross files but must be unique and declaration-text equivalent after name normalization. Call compatibility findings require a unique identical call expression for the resolved symbol in the same file in both revisions; ambiguous or changed expressions with errors are reported as analysis gaps; removed references with changed lines require unambiguous prior symbol binding. These are not general AST edit tracking.

### Core architecture

- `symbol_core.py`: loads committed Git snapshots and invokes Node.
- `core/compiler-index.cjs`: constructs virtual compiler programs and indexes symbols, calls, references and diagnostics.
- `core/compare.cjs`: compares two indexes and returns findings, test references and matching gaps without mutating the indexes.
- `symbol_core.cjs`: orchestrates the pipeline and serializes the version 2 report.

Run `node --test core/compare.test.cjs` for isolated comparison tests and `python -m unittest -v test_callsite_matching test_core_projects test_core_cli` for compiler and CLI regression tests. These checks are not an independent accuracy benchmark.
