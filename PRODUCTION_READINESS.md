# Production readiness plan

Status: experimental preview, not production certified.

## Scope

First release: two virtual TypeScript files, no confidential code, no external
dependencies or execution. Full repository analysis is a separate milestone.
The previous 20-PR experiment returned 7 incomplete reports; accuracy is
not established.

## Proposed release gates

- Warm request p95 <= 5 seconds under a defined representative workload;
  report cold starts separately. Current three live samples average 18.906 s.
- Availability target 99.9% over 30 days, measured externally, not assumed.
  Free-tier sleep and CPU quota may prevent these targets.
- Independent exact-site precision >90%, report recall and abstentions;
  use frozen labels and revision ancestry per benchmarks/README.md.
- No unresolved critical/high security findings in the release scope.
  Independent security review, isolation, proxy request deadlines, fair
  admission control and dependency/container vulnerability review required.
- CI and bounded staging checks pass on the exact release commit.
- Verify rollback and operational ownership before public production launch.

## First hardening changes

Compiler report validation rejects malformed/inconsistent output with HTTP
502 instead of reporting a client error or clean analysis. Startup performs
a real synthetic TS2554 analysis before listening. /ready reflects successful
startup verification; /health is liveness. Readiness is not a continuous
compiler check. The startup probe increases cold-start duration and may
require tuning the hosting startup budget. CI uses the observed Render quota
of 0.15 CPU and 512 MiB for its local constrained probe; this is not an
identical production environment.

## Operational procedure

Inspect request status and elapsed_ms logs, compiler timeouts, memory and
CPU metrics. Do not log submitted source. Investigate sustained 5xx,
timeouts, memory pressure or latency regressions. Rate-limited 429s are
reported separately from backend failures. If a release regresses, stop
promotion and redeploy the last verified commit in the separate preview.
Do not merge main or change the original service until explicit release
approval. No paid plan changes without owner approval.

## Next work

Replace the development HTTP server with a hardened serving architecture;
verify isolation and abuse controls; profile compiler startup and indexing;
evaluate bounded worker reuse only with cross-request isolation tests.
Establish independent accuracy labels, external monitoring and load
verification before claiming production readiness. Full repository support
requires separate resource budgets and explicit incomplete-analysis behavior.
