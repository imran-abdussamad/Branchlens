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

## Additional hardening candidate

- Previous regression run 47697613009 passed native and Docker tests.
  At 0.15 CPU and 512 MiB, the local five-request probe measured median
  19.908 s, maximum 20.5 s, cgroup peak 168923136 bytes.
- Linux compiler launcher applies CPU, file-size, file-descriptor and core
  dump limits before exec. Node permissions remain enabled. Neither is a
  complete OS sandbox; network isolation is still absent.
- Waitress 3.0.2 WSGI candidate (preview_wsgi.py) uses four threads,
  bounded connections and request sizes, strips untrusted proxy headers,
  and exposes only read-only sample routes plus the analysis endpoint.
  Its idle channel timeout is not an absolute header deadline. Do not
  replace the existing preview until proxy behavior is verified.
- CI tests the candidate with a read-only root filesystem, temporary
  writable /tmp, dropped Linux capabilities and no-new-privileges.
  These Docker flags are local CI controls, not verified Render settings.
- Container advisory scan uses Anchore/Grype; high/critical findings block
  that workflow. Review results and remediation before promotion.
- Dependency audit including Waitress passed in run 47698238575.
- Per-user rate limits require a verified trusted identity or proxy
  contract. Do not trust arbitrary forwarded IP headers; current global
  token bucket remains. Independent security assessment is outstanding.
- No deployment or default branch merge performed.

## Container scan remediation

Run 47698239068 failed the high-severity gate with 129 high/critical
CVE/package rows (not 129 unique vulnerabilities). Findings include Git,
libcurl, Kerberos, LDAP and base OS libraries; some were marked won't fix.
These are scanner findings, not evidence of exploitability or compromise.

Dockerfile.preview now uses Debian Trixie slim, updates OS packages and
omits Git installation. It starts the read-only Waitress candidate.
The original Dockerfile remains for CLI/integration tests. The scan
now targets the dedicated preview image with the same high-severity gate;
the original image remains unapproved for production. New CI checks the
preview image's default entrypoint and constrained operation with no
external network, read-only root, dropped capabilities and no-new-privileges.
Network-disabled CI is not equivalent to network isolation on Render.
Base tags remain mutable; image digest pinning and exact artifact promotion
are outstanding. Do not suppress findings to obtain a passing scan.
