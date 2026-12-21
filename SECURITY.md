# BranchLens security and deployment boundaries

BranchLens statically inspects repository content. Treat every repository, Git object, configuration and analysis result as untrusted. Do not install dependencies or run repository code in the hosted review service.

## Implemented controls

- HMAC-SHA256 webhook verification and delivery-ID deduplication.
- GitHub repository permission checks for report and configuration access.
- Authenticated encryption of OAuth tokens using Fernet.
- Owner-only database file permissions on POSIX; newly created data directories use mode 0700.
- Bounded API request bodies, socket inactivity timeouts and explicit HTTP framing validation.
- On POSIX, the shared Git inspection helper enforces a 32 MB stdout limit while reading and a 60-second deadline per invocation. Network fetch and aggregate job storage are separate limits.
- Project files and JSON are limited to 2,000,000 bytes each. Trusted external declarations have a separate 3,000,000-byte file limit. Project and dependency snapshots each allow 32,000,000 bytes and 10,000 files per revision.
- Node adapters run with an allowlisted environment, restricted filesystem permissions, a V8 old-generation heap limit and wall-clock timeout.

The primary Action uses the default branch for trusted tooling. It never checks out the PR working tree. Protect that branch, the workflow and the vendored action. Use ephemeral GitHub-hosted runners only. Restrict artifact access as for the source repository. The local CLI, MCP, GitLab template, evaluation scripts and direct adapter invocations do not provide full-job isolation.

## Deployment requirements

See [Hosted operations](OPERATIONS.md) for metrics, alerts, rate limits, scheduled backups, retention and migration thresholds.

Use Python 3.12, Node.js 22.13 or newer, Git and OpenSSL. Install requirements.txt. Live mode requires the existing GitHub App settings, an HTTPS PUBLIC_URL, and BRANCHLENS_SESSION_KEY. Generate the latter in a trusted terminal:

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Store the key in the hosting provider's secret configuration, not Git, logs or chat. Keep it separate from database backups. Changing it invalidates existing encrypted sessions; plan session invalidation before rotation. Legacy plaintext sessions are removed at startup, but deleted SQLite pages, WAL files and old backups can retain sensitive material. Revoke affected credentials and handle historical backups under your retention policy.

Use a dedicated persistent private data directory owned by the service user. Verify existing directory permissions, backups and restore procedures. Run one service instance and one worker only. Preview mode is sample data, not evidence of live GitHub integration.

## Optional hosted execution

Render runs the web service and queue only. Live startup requires an SSH destination, identity and pinned hosts file. An unreachable runner or missing runtime fails the review. There is no local fallback. Preview uses bundled fixtures.

The credentialed controller issues one fixed GitHub HTTPS upload-pack request for two validated commit IDs. This helper gets a separate contents-only token scoped to that repository and transfers opaque bytes only. The check publisher has a separate token without contents access. It follows no redirects and has a 60-second deadline. The full history must fit a 64 MiB response. The controller uses private temporary files for transport. Use encrypted ephemeral storage. Neither the GitHub token nor SSH key travels in the job. Git protocol decoding, indexing, history traversal, AST parsing, adapters, legacy analysis and cache all run in a new offline container. Hosted model ranking is disabled.

1. On a dedicated Linux VM install Docker, register gVisor as `runsc` and verify its runtime identity. Use a dedicated restricted SSH account named `branchlens`. Docker access is privileged. Keep the app, its secrets and other workloads off this machine. Allow only the controller to reach SSH. Disable password login, interactive access, user environment, forwarding and user startup scripts for this account.
2. Build the reviewed version with `docker build --iidfile /tmp/branchlens.id .` in a clean trusted checkout. Install `offline_job.py` under root-owned `/opt/branchlens/`. Create `/run/branchlens` owned by the account with mode 0700 at boot. Install a root-managed authorized key entry like the following, substituting the literal full image ID and public key.

       restrict,command="/usr/bin/python3 -I /opt/branchlens/offline_job.py broker sha256:FULL_IMAGE_ID" ssh-ed25519 PUBLIC_KEY

3. On the controller set `BRANCHLENS_JOB_HOST` to the DNS name, `BRANCHLENS_JOB_KEY` to an absolute private key file and `BRANCHLENS_JOB_KNOWN_HOSTS` to a separately verified absolute host-key file. Use secret mounts. Keep the broker version and pinned image synchronized. Never grant Docker access to Render.
4. In staging check that missing keys, changed host keys, failed transfers, missing runsc, malformed packs, deadlines and resource exhaustion all prevent successful checks. Verify process isolation, network denial, teardown after disconnect and daemon restart, and absence of leaked secrets. Monitor for orphan containers and remove them on the dedicated host before resuming after daemon failure.

The broker admits one job at a time. The hosted runtime is fixed to runsc. The Action uses ordinary Docker on its disposable VM. Both disable networking and health checks, drop capabilities, disable privilege escalation, use UID 1000, a read-only root, 384 MiB temporary filesystem, 1536 MiB memory, two CPUs and 128 PIDs. Before decoding input the entry point checks the UID, root mount, interfaces and environment for common isolation failures. A 240-second in-container timeout is backed by a 255-second launcher limit and forced cleanup. Reports over 8 MiB fail. Treat returned data as untrusted. A compromised analyzer can still misreport findings. The controls do not certify report accuracy.

## Release gates (not yet satisfied)

- Full regression suite and dependency advisory audit pass; review vendored TypeScript separately.
- Verify the full isolation boundary and resource limits on the target gVisor host before enabling live reviews.
- Test hostile inputs, resource exhaustion, authorization boundaries, webhook ordering and recovery.
- Verify deployment runtime, secrets, persistence, monitoring and backup restore in staging.
- Validate compiler accuracy on independently labelled real PRs per CORE.md.

Do not expose live scanning to arbitrary repositories until isolation and resource controls have been validated. Do not treat a green targeted CI job as production certification.

## Reporting

Report suspected vulnerabilities privately to the repository maintainer. Do not include access tokens, private repository contents or other secrets in public issues.

### Database backup and restore (Linux)

Use the service account and an existing private backup directory on a durable volume. From the BranchLens checkout, run `python database_snapshot.py /data/impact.sqlite /backups/branchlens-YYYYMMDD.sqlite` with a fresh filename. The SQLite backup includes committed WAL transactions and checks integrity before publishing. Protect backups like the original database and keep the session encryption key separately.

For a restore drill, create a fresh private directory with `mkdir -m 700 /restore/branchlens`. Run `python database_snapshot.py /backups/branchlens-YYYYMMDD.sqlite /restore/branchlens/impact.sqlite`. Verify known report IDs and repository counts against your recovery records. For an actual cutover, stop the old worker first, point IMPACT_DATA at the restored directory, start a single instance with its original secrets and check /readyz. Reconcile deliveries received since the snapshot before resuming work. Preserve the original data directory for rollback.

## Public Action registry access

In auto mode on public repositories, a disposable offline container plans dependencies. A separate Python process with only PATH and HOME in its environment validates package names, exact versions and SHA-512 pins before contacting registry.npmjs.org over HTTPS. It constructs the URLs itself, refuses redirects, and has a 120 second deadline. Public npm can observe requested package names, versions and runner IP. Disable this with the dependencies input set to 'off' if that disclosure or network access is undesirable. Hosted jobs and non-public repositories skip the client.

The plan is capped at 80 packages per revision, each compressed archive at 12 MB and the combined transfer at 48 MB. The second offline container reconstructs the plan, checks hashes again and verifies package identities. Only declaration files, package metadata and TypeScript configuration are written to temporary storage. Package scripts never run. Pins protect against transfer changes. PR authors control their own pins, so all archive and compiler input remains untrusted.

## Snapshot trust

The Action reads declaration snapshots only from its trusted Docker image. A reviewed PR cannot supply its own approvals through the Git pack. The operator is responsible for pairing the exact manifest with an approved tree. The manifest hash is an index, not a signature. Never build privileged images or generate approvals from an untrusted PR checkout. Anyone with access to the image or its source can read included declarations and package metadata. Check licensing and confidentiality before distributing them. Keep private snapshots out of public repositories and shared images.

Compressed and expanded snapshot JSON are each limited to 48 MB. The existing 32 MB declaration budget and 10,000 file limit also apply per revision. Contents go to the virtual compiler filesystem without extracting paths onto disk. The snapshots input uses a single network-disabled review container and bypasses the registry client.

The compiler loader requires the exact version in vendor/package.json. Install only from the trusted vendor lockfile. Approved snapshots for locked projects bind both root files. Keep the matching lock next to the manifest at export. Treat the files in the approval directory as trusted build artifacts. The hash identifies inputs and cannot attest how the operator prepared dependencies.
