# Preview deployment

Supported runtime series: Python 3.11 and Node 22. The Dockerfile combines both
on Debian Bookworm, installs Git, pins the Python dependency and runs as a
non-root user. CI tests both the native runtime and the container.

## Local preview
```sh
docker build -t branchlens .
docker run --rm -p 127.0.0.1:10000:10000 branchlens
```
Open http://localhost:10000/playground. The /health endpoint is a liveness
check only, not a compiler readiness check.

## Render rollout (not performed)
The existing service uses the native Python runtime and auto-deploys main.
Do not merge until the deployment plan is approved. Verify whether the
existing service supports a runtime change; otherwise use a separate Docker
preview service only with owner approval. Use the Dockerfile, its default
command and /health as the health check. Do not configure GitHub App secrets
for the public preview. Confirm actual Python/Node versions, run a known
compiler example, and complete the bounded performance checks in #5.
Keep the existing service available until verification; rollback to the
previous successful deployment if a rollout fails.

## Reproducibility limits
Base images use maintained major/minor tags, not immutable digests; patch
versions and OS packages can change between builds. Record image digests
and actual runtime versions for a release. The Docker image is not an
OS-level sandbox for individual compiler requests. This container is scoped
to the read-only preview, not persistent GitHub App operation.
