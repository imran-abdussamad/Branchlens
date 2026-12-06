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
- Python HTTP server is not a hardened internet-facing server. Slow header trickling can occupy all eight workers; connection rejection is not a guarantee of service availability.
- Global throttling is not per-user fairness; an attacker can exhaust the shared budget.
- Node heap limit is not a total process memory limit; the compiler is not an OS-level sandbox. Subprocess timeout cleanup relies on Python's subprocess implementation.
- No independent penetration test, real Render memory/latency measurement, or proxy behavior verification yet.
- Keep preview deployment gated until runtime alignment and bounded load testing are complete (#3, #5). Do not submit confidential source.

## Verification
Run `python -m unittest -v test_playground` and the core regression workflow.
Timeout response tests simulate subprocess failure and verify the configured deadline and slot release; they do not measure actual process termination. Timeout warnings record elapsed time and budget without submitted source. The increased wall-clock budget extends the maximum single-request occupancy; validate latency and availability on Render before release.
Issue #2 remains open pending review and verification of residual risks.
