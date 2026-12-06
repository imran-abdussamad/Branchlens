# BranchLens portfolio and verification notes

## Demonstration

Live experimental playground: https://branchlens-preview.onrender.com/playground
Original sample dashboard: https://branchlens.onrender.com
Development PR: https://github.com/imran-abdussamad/Branchlens/pull/1

Record a 60–90 second screen capture: introduce the problem of API changes
breaking unchanged callers; run the default example; show TS2554 and the
before/after signatures; make the currency parameter optional and rerun;
show zero findings; expand raw JSON; explain the two-file scope and that
no detected breakage does not prove safety. Do not present this as a
production-ready GitHub integration.

## Evidence as of 2026-12-06

- CI run 47635276960 passed native and Docker regression checks.
- Render preview deployment dep-dcak1ch7lnhs73bqjln0 is live at commit
  4b9735086db44151061dc83efe46803a0c0ebd6e.
- Owner browser screenshots show the redesigned report, TS2554 at
  caller.ts:2, one finding, zero analysis gaps and expandable JSON.
- Earlier live examples returned zero findings for a default parameter
  and one finding for an incompatible argument type; the latter screenshot
  did not expose the diagnostic code.
- Render metrics sampled from 11:04 UTC: maximum observed memory 81.4 MiB
  against 512 MiB; typical idle memory about 19 MiB; highest one-minute
  average CPU 0.0557 cores against 0.15 cores (37.1%). These samples can
  miss spikes. HTTP latency and count metrics were unavailable.
- Local constrained container smoke test: median 5.22 s, peak cgroup
  memory 144.2 MiB. Not a Render measurement.
- External feasibility: 7/20 reports returned; broad repository support
  and independent accuracy remain unvalidated. See benchmarks/FEASIBILITY.md.

## CV wording (adapt to your actual contribution)

BranchLens — experimental TypeScript change-impact analysis tool using
Git snapshots, TypeScript compiler API, Python HTTP service, Docker and
GitHub Actions. Demonstrates compiler-backed call compatibility findings,
conservative matching, explicit analysis gaps and a live interactive preview.

Be prepared to disclose AI assistance and distinguish work you personally
understand, reviewed or tested from generated implementation.

## Interview practice

1. Why use the compiler rather than an LLM? Resolved symbols and diagnostics
   provide reproducible evidence, but depend on compiler inputs and resolution.
2. How do revisions enter the engine? Python reads Git trees and blobs;
   Node constructs virtual compiler programs for each snapshot.
3. How are calls matched? Unique identical expressions per resolved symbol
   and file; ambiguous matches abstain. Not general AST edit tracking.
4. Why can zero findings be misleading? Unsupported cases, missing
   dependencies and runtime behavior are outside the guarantee.
5. How is public input bounded? Body/source limits, one compiler slot,
   token bucket, timeout and heap limit. Not an OS-level sandbox.
6. What failed in real repositories? Zod allocation-related crashes and
   TanStack timeouts; faster date-fns execution did not improve completion.
7. How would you establish accuracy? Freeze independent labels and verify
   revisions before scoring exact sites; report precision, recall and gaps.
8. How would you deploy safely? Separate preview, CI gate, manual deployment,
   bounded verification, rollback, no production credentials.

## Remaining gates

Independent real-world labels, bounded live request measurements after
telemetry deployment, residual security review, and explicit merge approval.
No claim of validated precision or production readiness.

## Automated live verification

Run https://github.com/imran-abdussamad/Branchlens/actions/runs/47650396710
passed on 2026-12-06 against the existing preview, before request telemetry
redeployment. Three sequential synthetic requests returned expected diagnostics
(TS2554, none, TS2345) with no analysis gaps. Client-observed durations were
19.017, 18.199 and 19.501 seconds (mean 18.906 s). These include network and
server time, not isolated compiler timings. This small sample is not a load
test or a latency percentile estimate. Interactive latency remains a limitation.
Telemetry CI run 47650396655 passed native and container jobs.
