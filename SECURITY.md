# BranchLens security and deployment boundaries

BranchLens statically inspects repository content. Treat every repository, Git object, configuration and analysis result as untrusted. Do not install dependencies or run repository code in the hosted review service.

## Implemented controls

- HMAC-SHA256 webhook verification and delivery-ID deduplication.
- GitHub repository permission checks for report and configuration access.
- Authenticated encryption of OAuth tokens using Fernet.
- Owner-only database file permissions on POSIX; newly created data directories use mode 0700.
- Bounded API request bodies, socket inactivity timeouts and explicit HTTP framing validation.
- On POSIX, the shared Git inspection helper enforces a 32 MB stdout limit while reading and a 60-second deadline per invocation. Network fetch and aggregate job storage are separate limits.
- Compiler snapshots bounded to 2,000,000 bytes per file, 32,000,000 bytes and 10,000 files per revision.
- Node adapters run with an allowlisted environment, restricted filesystem permissions, a V8 old-generation heap limit and wall-clock timeout.
- GitHub Actions workflows pin third-party actions to verified immutable commit SHAs; Dependabot is configured to monitor Actions, Python and Docker dependencies weekly.

These controls are defense in depth, not proof of sandboxing. The local job backend and legacy analysis paths do not provide a unified OS-level boundary for untrusted repository processing. The full-job container backend described below adds bounded fetch storage and job-wide resource controls, but still requires a dedicated runner, enforced egress policy and hostile-input validation. Node permissions alone do not isolate network access or guarantee resistance to hostile input. The V8 heap limit does not cap total process memory.

## Deployment requirements

Use Python 3.12, Node.js 22.13 or newer, Git and OpenSSL. Install requirements.txt. Live mode requires the existing GitHub App settings, an HTTPS PUBLIC_URL, and BRANCHLENS_SESSION_KEY. Generate the latter in a trusted terminal:

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Store the key in the hosting provider's secret configuration, not Git, logs or chat. Keep it separate from database backups. Changing it invalidates existing encrypted sessions; plan session invalidation before rotation. Legacy plaintext sessions are removed at startup, but deleted SQLite pages, WAL files and old backups can retain sensitive material. Revoke affected credentials and handle historical backups under your retention policy.

Use a dedicated persistent private data directory owned by the service user. Verify existing directory permissions, backups and restore procedures. Run one service instance and one worker only. Preview mode is sample data, not evidence of live GitHub integration.

## Optional container analyzer backend

On a trusted Docker host, build the reviewed image with `docker build -t branchlens-analyzer:local .` and set `BRANCHLENS_ANALYZER_BACKEND=container` and `BRANCHLENS_ANALYZER_IMAGE=branchlens-analyzer:local`. The launcher uses no host mounts, no forwarded application environment, no network, a read-only root filesystem, a non-root user, dropped capabilities, no-new-privileges, 1 GiB memory, one CPU, 64 PIDs and a 50-second in-container timeout. Image pulling is disabled during analysis. Build and update the trusted image separately. Docker daemon access is privileged; do not expose its socket to an internet-facing service. This backend requires a trusted external execution host and is not a supported assumption for Render. It isolates the three Node adapters only; Git fetch, Python parsing and other legacy paths remain outside this boundary. The local backend remains the default. Container lifecycle cleanup under daemon/client failure requires operational validation.

## Release gates (not yet satisfied)

- Full regression suite and dependency advisory audit pass; review vendored TypeScript separately.
- Isolate all repository processing from application credentials at OS/container level. Enforce network restrictions, read-only filesystem, hard memory/CPU/PID quotas, bounded Git fetch/storage and job-wide deadlines.
- Test hostile inputs, resource exhaustion, authorization boundaries, webhook ordering and recovery.
- Verify deployment runtime, secrets, persistence, monitoring and backup restore in staging.
- Validate compiler accuracy on independently labelled real PRs per CORE.md.

Do not expose live scanning to arbitrary repositories until isolation and resource controls have been validated. Do not treat a green targeted CI job as production certification.

## Reporting

Report suspected vulnerabilities privately to the repository maintainer. Do not include access tokens, private repository contents or other secrets in public issues.

### Database backup and restore (Linux)

Use the service account and an existing private backup directory on a durable volume. From the BranchLens checkout, run `python database_snapshot.py /data/impact.sqlite /backups/branchlens-YYYYMMDD.sqlite` with a fresh filename. The SQLite backup includes committed WAL transactions and checks integrity before publishing. Protect backups like the original database and keep the session encryption key separately.

For a restore drill, create a fresh private directory with `mkdir -m 700 /restore/branchlens`. Run `python database_snapshot.py /backups/branchlens-YYYYMMDD.sqlite /restore/branchlens/impact.sqlite`. Verify known report IDs and repository counts against your recovery records. For an actual cutover, stop the old worker first, point IMPACT_DATA at the restored directory, start a single instance with its original secrets and check /readyz. Reconcile deliveries received since the snapshot before resuming work. Preserve the original data directory for rollback.
