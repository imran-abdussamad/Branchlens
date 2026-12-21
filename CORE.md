# TypeScript-first core (experimental)

Use the [read-only GitHub Action](ci/branchlens.yml) for PRs. The analyzer runs in the Docker image with Node 22.13 or newer. Node 20 only supports the earlier experimental permission flag. For a trusted local checkout run `python branchlens.py --repo /path preflight --base HEAD --working-tree` for tracked changes or use `--base BASE --head HEAD`. The Action, CLI, MCP preflight and GitLab adapter use the TypeScript checker.

## Hosted checks

The hosted report stores the complete compiler output in `caller_review`. The GitHub check uses only those findings and gaps. Legacy signals and file graphs remain available as context and are excluded from precision measurement. Old saved reports can still display their historical scores.

| TypeScript result | Advisory | Enforce |
| --- | --- | --- |
| No changed TypeScript source or tsconfig | Neutral | Neutral |
| Complete, no detected breakage | Success | Success |
| One or more compiler findings | Neutral | Failure |
| Classified compiler diagnostic only | Neutral, review required | Failure if `block_incomplete` is set, otherwise neutral |
| Incomplete without findings | Neutral | Failure if `block_incomplete` is set, otherwise neutral |

Existing `threshold` values remain accepted for configuration compatibility and have no effect. Enforcing repositories should review this change before rollout. The GitHub Action remains advisory.

## Detection and validation

The checker compares resolved call symbols across Git snapshots and reports newly introduced argument/arity/overload diagnostics at unchanged calls to changed declarations. Test references are direct resolved calls, not runtime coverage. No-reference is not proof of no coverage. Removed/renamed declarations are checked against prior resolved identifier references and newly introduced checker diagnostics on unchanged source lines. A unique same-file declaration with matching name-normalized text is offered only as a possible replacement. Safe coordinated renames do not produce findings. Nested tsconfig.json and tsconfig.*.json files are evaluated independently using compiler include/exclude and extends parsing; duplicate findings are removed. Cross-project build outputs, external dependencies, custom-named configs, standard library availability, declaration identity collisions, and changed reference lines remain limitations. No project code is executed. The bundled compiler includes matching standard libraries. Compiler option diagnostics surface as gaps.

Every call and `new` expression to a project declaration is compared, including when only a type the declaration depends on has changed. An explicit type argument that newly violates its constraint at a matched, unchanged call (TS2344) can produce a caller finding. The separate `compiler_diagnostics` list records return-statement type errors, unused test error expectations and argument type errors inside provably inserted test calls. These diagnostics require review and preserve the previous strict blocking behavior. They do not count as broken callers. Unexplained errors such as a typed assignment remain analysis gaps. A review may also have incomplete coverage. npm lockfiles are skipped; other JSON files over the file limit are reported as gaps. Commit ranges are compared from the merge base. Test selection lists TypeScript tests that call a changed symbol directly, plus changed TypeScript tests.

Run `python benchmark_core.py` for six synthetic cases. This is a smoke test, not independent validation. Release gate: independently labelled real PRs, exact call-site matching, at least 20 labelled predictions and a two-sided 95% Wilson lower precision bound above 90%, report recall and abstentions, and no expansion until validated. CI runs the full regression suite with `python -m unittest discover -v`, including the legacy report tests. The suite passed on the preceding offline-review branch. The container smoke job separately exercises the built image.

Run `python -m unittest test_core_projects` for removal, safe rename and multi-project regression tests.

### Dependency and project resolution update
The bundled compiler and standard libraries are both TypeScript 5.9.3 from the pinned vendor install. Project references are passed to the compiler with source redirects enabled. Missing generated declarations remain explicit analysis gaps. For installed dependency declarations, set `BRANCHLENS_DEPENDENCY_ROOT` to the trusted checkout root; no package code is executed and no install is performed. The same declarations are used for both revisions, so dependency-version changes are not verified. Symlinked packages are not traversed. Rename candidates can cross files but must be unique and declaration-text equivalent after name normalization. Changed call text is matched conservatively when there is a single call per symbol/file; removed references with changed lines require unambiguous prior symbol binding. These are not general AST edit tracking.

### Member resolution and configuration

The compiler uses the bundled TypeScript 5.9.3 default library entry point for ES5 projects. The optional trusted dependency root also supplies package tsconfig.json and tsconfig.*.json files for extends resolution. Dependency configs are not scanned as application projects. Use an isolated directory of reviewed declarations and package metadata. The analyzer never installs dependencies. A shared declaration set cannot establish version parity between revisions.

A missing property diagnostic (TS2339 or TS2551) can identify a broken inherited member if the base resolves a declaration and the same access or call occurs uniquely in the same file and lexical context. Repeated expressions, changed receivers and unresolved base symbols are insufficient evidence. Unexplained diagnostics remain gaps. This matching is conservative and can miss real changes across overlapping tsconfigs.

### Step 2 consumer coverage

Run `npm ci --prefix vendor --ignore-scripts --no-audit --no-fund` in the trusted BranchLens checkout. CI and Docker install the pinned TypeScript 5.9.3 compiler there for projects using TypeScript’s Node20 module setting. This compiler setting does not select the runtime. All production adapters require the same installed compiler and fail closed if the pin is missing or mismatched. The compiler version is in the detailed result. No install runs in a scanned project.

Tests outside build configurations are analysed in separate programs using the nearest project settings without output-only directory constraints. Recognized JavaScript tests are parsed with `allowJs` enabled and `checkJs` disabled so their API references can be indexed without treating them as part of the project's typecheck. Fixtures, arbitrary excluded non-test files and generated outputs are not automatically added. JavaScript build outputs mapped unambiguously to included TypeScript sources by the compiler are treated as generated artifacts; unrelated JavaScript changes remain analysis gaps. A unique unchanged call can be matched even if another call to the same function has an existing error. Identical property accesses in different callbacks can be distinguished by a literal registration name. Ambiguous matches still require review. Non-resolution diagnostics from these supplemental test programs are reported separately as `supplemental_diagnostics`; they do not mark the configured project incomplete because those files are outside its declared typecheck. If a root package script explicitly runs `tsc` over test-file globs or a test-specific tsconfig, those test diagnostics remain ordinary analysis gaps. Unresolved imports remain analysis gaps because their dependencies cannot be verified. Supplemental program-setup warnings are listed in `supplemental_gaps`. Test references remain indexed for consumer coverage, and recognizable call or removed-member findings remain visible. Diagnostics from tests included in a configured project remain ordinary analysis evidence.

For unresolved package imports, `unresolved_imports` records the compiler diagnostic, file, line, specifier, affected revisions and nearest package manifest in the snapshot. The state describes that manifest only. An unlisted name may be a path alias or a workspace dependency. Verify the mapping or provide trusted declarations for the exact revisions. BranchLens leaves both pre-existing and newly missing imports incomplete. It never selects a package version from an import string. A changed diagnostic message on an unchanged source line also counts as new evidence, even when the TypeScript error number is unchanged.

To compare dependency updates, supply `BRANCHLENS_TYPES_BY_REVISION` pointing to an operator-controlled directory. Put trusted declarations and package metadata for each Git snapshot under `<directory>/<full-commit-SHA>/node_modules/`. A missing, empty or symlinked snapshot is a gap. Provenance and matching these files to a commit are the operator's responsibility. Never point this directory at untrusted PR contents. Do not combine it with `BRANCHLENS_DEPENDENCY_ROOT`. The shared-root mode continues to mark the result incomplete because dependency drift cannot be checked.

### Import resolution and missing build output

The virtual compiler host accepts directory probes with or without a trailing slash. Ordinary TypeScript resolution wins. When TypeScript implicitly chooses Classic resolution and cannot resolve an import, BranchLens retries with TypeScript's Node10 resolver against the same snapshot. Explicit Classic settings stay in force. No dependency is downloaded during analysis.

For relative directory references such as `..` within a package, a missing declaration entry can fall back to the package's explicit `source` file under Node10 or implicit Classic resolution. This requires a local TypeScript file, a declared `types` or `typings` entry, and no `exports` or `typesVersions` field. BranchLens does not infer entry points from filenames or follow a source path outside that package.

Inspect `resolution_fallbacks` in the report for the first 100 fallback bindings across both revisions. Each records the revision, importer, specifier, target and reason. A source-level review can resolve references that a project build cannot. A clean result does not certify that generated declarations exist or that the project's own compiler settings are valid. Missing dependencies still count as gaps. Use separate trusted declaration snapshots per revision for those projects.

## Action dependency coverage

For public GitHub Actions, the planner reads the merge base and PR head independently. It supports a single root package with npm lock v2/v3 or pnpm lock v9. It checks the root specifiers and takes exact versions from the lock. The planner follows pinned transitive dependencies, optional dependencies and resolved peer edges. npm preserves nested package placement. pnpm follows snapshot references including peer variants, placing different versions under their consumers. The planner stops cycles by checking ancestors. It does not implement workspaces, custom registries, symlinked installs or arbitrary build steps.

For a direct download, inspect `dependency_preparation.graph` for each revision. `full` means the reachable lock graph fit the planner limits. `imported` means only recognized imports, ambient types and configuration packages plus their dependencies were selected. `bounded` uses the previous shallow selection when both larger plans exceed the safety limits. A partial plan cannot establish full graph coverage. Use approved snapshots for large graphs. A complete plan still depends on the packages shipping usable declarations.

Generated declarations can resolve to source when an explicit declaration-emitting project with rootDir and an output directory maps an import to one included source through the compiler’s normal resolution rules. This uses TypeScript's output filenames. Existing modules win. No guess is made for ambiguous outputs or undeclared package exports.

The artifact records dependency_preparation with the selected counts and status. A direct result indicates verified package inputs. Check analysis_gaps separately for unresolved imports. An unavailable result keeps findings and forces incomplete coverage, including for missing locks with declared dependencies, unsupported layouts, failed downloads or invalid archives. A root with no declared dependencies needs no downloads. Disabled mode uses the original offline review.

## Trusted declaration snapshots

Use an approved dependency tree from a trusted build. For each supported root package.json, run this in the trusted vendored action directory with Python 3.12.

```sh
python trusted_snapshot.py /approved/project/package.json /approved/project
```

The second argument is a directory containing node_modules. Use a clean staging directory containing the dependency tree only if the project also contains nested installations. The exporter includes declaration files, package metadata and TypeScript configs. It skips symlinks. It never installs or runs packages. Review the generated trusted-snapshots/<sha256>.json.gz file before committing it with the vendored Action on the protected default branch. Protect these files like the workflow. The exporter refuses to overwrite existing approvals.

The public Action prefers matching approvals for both revisions before contacting npm. To use approved snapshots without contacting npm, set the following input on the Action step, including for private repositories.

```yaml
- uses: ./.branchlens
  with:
    dependencies: snapshots
```

Both revisions need a single root package.json. With package-lock.json or pnpm-lock.yaml beside it, the key binds the exact manifest and lock bytes and the lock filename. Generate the approved tree from that same lock in an isolated environment with lifecycle scripts disabled. Use a real, hoisted tree for pnpm. Nested node_modules are retained. The exporter trusts the operator to pair the install with the correct inputs. Without a lock, the key is the exact manifest hash. Regenerate approvals when dependency inputs change.

The CLI also accepts a trusted directory of these archives through BRANCHLENS_DEPENDENCY_ROOT. It verifies base and head independently. Missing approvals leave a gap. A legacy shared node_modules tree cannot prove parity and still marks coverage incomplete.

Reports with status snapshot include base_manifest and head_manifest. The base and head package download counts are zero in this mode. Missing inputs, mismatched manifest hashes or malformed snapshots leave coverage incomplete. Existing findings remain visible.

## Repeated calls

The compiler keeps each call's source offset during indexing. When several calls to the same symbol have identical text, an unchanged caller file can disambiguate them by line. A reported line must identify one such call in each revision. Identical calls on one line or an edited file can still be ambiguous. New diagnostics without a reliable match remain analysis gaps.
