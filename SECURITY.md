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

## Full-job container backend (V1 target)

Set `BRANCHLENS_JOB_BACKEND=container` to run both Git fetch and analysis in disposable job containers. The application process obtains the short-lived GitHub installation token and passes it only to the fetch container over standard input. The fetch container uses the fixed GitHub repository URL, disables redirects and submodules, and writes the bare repository to a uniquely named disposable Docker volume. The analysis container receives that volume read-only, has no network, runs as UID 1000, and receives no GitHub token or application secrets. The volume is removed after the job, including error paths.

Build the trusted job image from this repository and preload it on the runner daemon:

    docker build -t branchlens-job:release .
    docker image inspect branchlens-job:release

### Preferred connection: SSH with pinned host identity

Configure the application with:

- `BRANCHLENS_JOB_BACKEND=container`
- `BRANCHLENS_JOB_IMAGE=branchlens-job:release` (prefer an immutable digest reference)
- `DOCKER_HOST=ssh://branchlens-runner@runner.example.com`
- `BRANCHLENS_RUNNER_SSH_KEY_FILE=/etc/secrets/branchlens-runner-key`
- `BRANCHLENS_RUNNER_SSH_KNOWN_HOSTS_FILE=/etc/secrets/branchlens-runner-known-hosts`

Store the private key and the independently verified SSH host key in Render Secret Files (or the equivalent secret-file facility on the application host). The client writes temporary SSH configuration with strict host-key checking, batch mode, agent forwarding disabled and a private temporary identity. Do not disable host-key checking or generate trusted fingerprints from an unauthenticated network scan.

On the dedicated Linux runner, create a dedicated SSH account and install only the application's public key. Restrict that key in `authorized_keys` to the Docker API transport command (`docker system dial-stdio`), with port forwarding, agent forwarding, PTY and X11 disabled. The account needs Docker daemon access; membership in the Docker group is effectively root-equivalent. Treat the key as a privileged production credential, use a single-tenant runner, and never run unrelated workloads or secrets on that host. Restrict inbound SSH to the application's known outbound IP ranges or a private VPN path. Do not expose TCP port 2375/2376 publicly.

### Alternative connection: mutual TLS

If SSH transport is unavailable, configure:

- `DOCKER_HOST=tcp://runner.internal:2376`
- `DOCKER_TLS_VERIFY=1`
- `DOCKER_CERT_PATH=/run/secrets/docker-client`

The client certificate directory must contain `ca.pem`, `cert.pem` and `key.pem`. The firewall must restrict the listener to the application's known source IPs or a private network. Plain TCP Docker endpoints and local Unix Docker sockets are rejected by the job runner.

The Docker CLI and SSH client are included in the application image. The remote runner must already have the exact trusted image because job execution uses `--pull=never`. Use a dedicated runner host, enforced egress policy and network ACLs. Docker's default bridge network is not itself an egress allowlist; use a controlled egress proxy or host firewall policy for the fetch stage. Do not mount a shared Docker socket into an internet-facing application or share this daemon with unrelated workloads: access to the Docker API is highly privileged.

A networkless, minimal keeper process holds the tmpfs volume mount across stages; it runs only `sleep` and receives no repository input. The fetch container has bridge networking and a writable 512 MiB tmpfs-backed repository volume owned by the unprivileged fetch UID; the analysis container has `--network=none` and a read-only repository volume. Both use a read-only root filesystem, dropped Linux capabilities, no-new-privileges, 1 GiB memory, one CPU, 64 PIDs, a 128 MiB temporary filesystem and a job deadline. The analyzer output and request are byte-limited. The repository volume consumes runner memory, so cap concurrent jobs and monitor host memory. The application secrets and OAuth credentials are not forwarded to either container. The short-lived installation token is present only in the fetch container and its Git subprocess environment.

This backend is an opt-in execution boundary, not proof of complete isolation. Validate the daemon's user-namespace and seccomp configuration, runner egress policy, image provenance, storage cleanup, cancellation and timeout behavior in staging. A daemon outage can leave an orphaned disposable volume; monitor and periodically reconcile volumes labelled `branchlens.ephemeral=true`. The local job backend remains the development default and is not acceptable for hosted V1 scanning of untrusted repositories. Render's standard runtime does not provide this Docker runner; use a separately managed runner service or keep live scanning disabled there until a supported isolated execution service is available.

## Optional container analyzer backend

The older `BRANCHLENS_ANALYZER_BACKEND=container` option isolates only the Node adapters. It is useful for CLI development and is not a substitute for `BRANCHLENS_JOB_BACKEND=container`, because it does not isolate Git fetch or Python analysis. On a trusted Docker host, build the image with `docker build -t branchlens-analyzer:local .` and set `BRANCHLENS_ANALYZER_BACKEND=container` and `BRANCHLENS_ANALYZER_IMAGE=branchlens-analyzer:local`. The launcher uses no host mounts, no forwarded application environment, no network, a read-only root filesystem, a non-root user, dropped capabilities, no-new-privileges, 1 GiB memory, one CPU, 64 PIDs and a 50-second in-container timeout. Image pulling is disabled during analysis. Docker daemon access is privileged; do not expose its socket to an internet-facing service.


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
