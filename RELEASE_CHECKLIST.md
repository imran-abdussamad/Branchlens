# Preview release checklist

This is a draft release plan, not a production readiness claim.

- [x] Core regression and Docker startup workflow passed at bf953c0ebd3067a9bb2c8cefeec37a2ee3ee803f (run 47569529912).
- [x] Initial external feasibility baseline recorded (7/20 completed, not accuracy).
- [ ] Verify latest CI including resource-limited local preview probe.
- [ ] Review corrected upstream feasibility results and document unresolved failures.
- [ ] Freeze independent labels and verify historical merge-base ancestry before accuracy scoring.
- [ ] Review residual public playground risks in PLAYGROUND_SECURITY.md.
- [ ] Obtain owner approval for a separate Docker preview or supported runtime migration; do not merge automatically.
- [ ] Verify actual Render runtime, resource consumption, proxy behavior and bounded request handling.
- [ ] Review rollback procedure and approve release explicitly.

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
