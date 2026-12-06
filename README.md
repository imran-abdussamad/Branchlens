# BranchLens

**Find TypeScript call sites that may break when an API changes.**

BranchLens is an experimental static-analysis tool that compares two Git
revisions using the TypeScript compiler API. It aims to surface concrete
compiler evidence at downstream call sites, rather than generate a generic
risk score or an AI-written code review.

[Live sample dashboard](https://branchlens.onrender.com) ·
[Core documentation](CORE.md) · [Benchmark evidence](benchmarks/FEASIBILITY.md)

The deployed dashboard currently serves read-only sample reports. The
interactive compiler playground and improvements described here are in
development PR [#1](https://github.com/imran-abdussamad/Branchlens/pull/1).

## Example

Before:
```ts
export function formatPrice(amount: number) {
  return String(amount);
}
```

After:
```ts
export function formatPrice(amount: number, currency: string) {
  return currency + String(amount);
}
```

An unchanged caller, `formatPrice(10)`, now has a TypeScript arity error
(TS2554). BranchLens compares resolved calls across revisions and reports
the caller location, changed declaration and compiler diagnostic when
matching is unambiguous.

## Run locally

Requires Git, Python 3.11 and Node.js 22. The TypeScript 5.8.3 compiler and
matching standard libraries are bundled.

```sh
git clone https://github.com/imran-abdussamad/Branchlens.git
cd Branchlens
git switch fix/core-callsite-matching
python -m pip install -r requirements.txt
python branchlens.py --repo /path/to/typescript-repo preflight --base BASE_SHA --head HEAD_SHA
```

Replace the path and revisions with a real local repository and commit IDs.
For tracked working-tree changes, use `--base HEAD --working-tree` instead.

To try the interactive preview locally:
```sh
docker build -t branchlens .
docker run --rm -p 127.0.0.1:10000:10000 branchlens
```

Open http://localhost:10000/playground. The preview analyses two virtual
TypeScript files without executing submitted code. Do not submit secrets.

## Architecture

```text
Git revisions
    |
    v
Python snapshot adapter (symbol_core.py)
    |
    v
TypeScript virtual compiler host (core/compiler-index.cjs)
    |
    v
Symbol and call comparison (core/compare.cjs)
    |
    v
Structured JSON report (symbol_core.cjs)
```

The Python HTTP preview exposes the same compiler engine with request,
concurrency and execution limits. See [security review](PLAYGROUND_SECURITY.md).

## Scope and limitations

Start with small TypeScript projects whose local imports resolve without
generated build artifacts. This is a recommended starting point, not a
validated repository-size guarantee.

- Unique unchanged call expressions are matched conservatively.
- Missing dependencies, ambiguous matching and unsupported source changes
  can produce explicit analysis gaps.
- Test references are not measured runtime coverage.
- A report with no findings is not proof that a change is safe.
- Large multi-project repositories may exhaust memory or time out.
- Legacy language and framework tools are outside the TypeScript core claim.

## Evidence

The first external experiment attempted 20 historical PRs across date-fns,
Zod and TanStack Query. Seven analyses returned reports; thirteen failed.
The optimised experiment reduced mean date-fns execution time from 29.9s
to 16.1s, but completion remained 7/20 and all returned reports had gaps.
These are feasibility results, not precision or recall.

The resource-limited local container smoke test (512 MiB, 0.5 CPU) recorded
5.22s median response time and 144.2 MiB peak cgroup memory across five
sequential synthetic requests. These are not production Render measurements.

See [benchmark protocol](benchmarks/README.md) and
[release checklist](RELEASE_CHECKLIST.md) for outstanding validation.

## Tests

```sh
python -m unittest -v test_callsite_matching test_core_projects test_core_cli test_playground benchmarks.test_evaluate benchmarks.test_run_candidates
node --test core/compare.test.cjs
python benchmark_core.py
```

The supported regression suite runs in GitHub Actions on native and Docker
runtimes. The synthetic benchmark is a smoke test; legacy tests and independent
real-world accuracy validation remain outstanding.

[Deployment guide](DEPLOYMENT.md) · [Open issues](https://github.com/imran-abdussamad/Branchlens/issues)
