# Preview release checklist

This is a draft release plan, not a production readiness claim.

- [x] Core regression and Docker startup workflow passed at bf953c0ebd3067a9bb2c8cefeec37a2ee3ee803f (run 47569529912).
- [x] Initial external feasibility baseline recorded (7/20 completed, not accuracy).
- [x] Resource-limited local probe and UI CI passed (run 47635276960); telemetry changes require fresh CI.
- [x] Review corrected upstream feasibility results: 7/20 completion, documented limitations.
- [ ] Freeze independent labels and verify historical merge-base ancestry before accuracy scoring.
- [ ] Review residual public playground risks in PLAYGROUND_SECURITY.md.
- [x] Owner approved separate Docker preview; deployed and browser verified. Do not merge automatically.
- [ ] Verify actual Render runtime, resource consumption, proxy behavior and bounded request handling.
- [ ] Review rollback procedure and approve release explicitly.

## Live evidence

See [PORTFOLIO.md](PORTFOLIO.md) for observed Render metrics and browser verification. The live-preview-check workflow sends three sequential synthetic requests to the separate preview; it is not a load test. Request telemetry is pending CI and deployment. Independent labels remain outstanding.

## Local performance probe

```sh
docker build -t branchlens .
docker run --rm --memory=512m --memory-swap=512m --cpus=0.5 branchlens python benchmarks/preview_smoke.py
```

The resource limits are illustrative, not verified Render plan specifications.
The probe sends five sequential synthetic requests, paced to respect the
token bucket, and checks for the expected TS2554 diagnostic. It records
median and maximum request latency and cgroup peak memory where available.
It is not a concurrency stress test, a percentile benchmark or production
measurement. Existing HTTP regression tests cover busy and rate-limit responses.
No public service is contacted.

## Release scope

The preview is an experimental TypeScript change-impact tool. Do not claim
validated precision, broad repository support, or production readiness until
the corresponding evidence exists. Keep GitHub App integration out of this
preview release. The existing main branch and Render service remain unchanged.
