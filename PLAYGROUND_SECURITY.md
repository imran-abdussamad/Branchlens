# Playground security review

Scope: unauthenticated preview HTTP routes and compiler subprocess in PR #1.
This is a source review, not a penetration test or production load test.

## Controls
- Fixed virtual filenames, no repository cloning, no execution of submitted code.
- 24,000-byte request and 6,000-byte per-source limits; reject ambiguous HTTP framing and malformed JSON.
- Eight preview HTTP workers; five-second socket inactivity timeout and five-second body deadline.
- One compiler process at a time; process-wide token bucket (burst three, refill one per five seconds).
- Node old-space limit 192 MB and subprocess timeout 30 seconds by default (trusted server configuration `PLAYGROUND_COMPILER_TIMEOUT`, clamped to 1–45 seconds); subprocess receives PATH only.
- Compiler filesystem fallback restricted to direct bundled standard library declarations.
- Results rendered as text, not HTML; sample report writes remain blocked.

## Residual risks / release gates
- Python HTTP server is not a hardened internet-facing server. An absolute five-second header deadline and one request per connection are now implemented (CI pending); connection rejection is not a guarantee of service availability.
- Global throttling is not per-user fairness; an attacker can exhaust the shared budget.
- Node heap limit is not a total process memory limit; the compiler is not an OS-level sandbox. Node permission mode now restricts filesystem reads to the application directory and does not grant filesystem writes or child process creation (CI pending). Node permissions are defense in depth, not a hostile-code sandbox or network isolation. Subprocess timeout cleanup relies on Python's subprocess implementation.
- No independent penetration test or proxy behavior verification yet. Three live synthetic requests averaged 18.906 seconds; sampled memory and CPU were within limits. See PORTFOLIO.md; these are not load-test results.
- Keep preview deployment gated until runtime alignment and bounded load testing are complete (#3, #5). Do not submit confidential source.

## Verification
Run `python -m unittest -v test_playground` and the core regression workflow.
Timeout response tests simulate subprocess failure and verify the configured deadline and slot release; they do not measure actual process termination. Timeout warnings record elapsed time and budget without submitted source. The increased wall-clock budget extends the maximum single-request occupancy; validate latency and availability on Render before release.
Issue #2 remains open pending review and verification of residual risks.

## Phase 1 verification gate

- Startup fixture corrected after Docker run 47697013526 failed; native tests passed.
- Absolute header deadline and external synthetic file denial tests added.
- Dependency advisory workflow checks Python requirements and the declared
  TypeScript 5.8.3 version. It does not establish vendor integrity, OS image
  vulnerability status, or the absence of undisclosed vulnerabilities.
- Latest regression run: https://github.com/imran-abdussamad/Branchlens/actions/runs/47697613009
- Advisory run: https://github.com/imran-abdussamad/Branchlens/actions/runs/47697589170
- Still required: successful CI, hardened serving architecture, stronger
  workload isolation, fair admission control, container/OS vulnerability
  review, controlled staging checks and independent security review.
- Scheduled GitHub Actions run only on the default branch; the audit schedule
  will not be active until an approved merge. No automatic production release.
