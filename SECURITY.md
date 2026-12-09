# BranchLens security and deployment boundaries

BranchLens statically inspects repository content. Treat every repository, Git object, configuration and analysis result as untrusted. Do not install dependencies or run repository code in the hosted review service.

## Implemented controls

- HMAC-SHA256 webhook verification and delivery-ID deduplication.
- GitHub repository permission checks for report and configuration access.
- Authenticated encryption of OAuth tokens using Fernet.
- Owner-only database file permissions on POSIX; newly created data directories use mode 0700.
- Bounded API request bodies, socket inactivity timeouts and explicit HTTP framing validation.
- Compiler snapshots bounded to 2,000,000 bytes per file, 32,000,000 bytes and 10,000 files per revision.
- Node adapters run with an allowlisted environment, restricted filesystem permissions, a V8 old-generation heap limit and wall-clock timeout.

These controls are defense in depth, not proof of sandboxing. Git tree enumeration, Git fetch, dependency declaration collection and legacy analysis paths are not comprehensively bounded. Node permissions do not isolate network access or guarantee resistance to hostile input. The V8 heap limit does not cap total process memory.

## Deployment requirements

Use Python 3.12, Node.js 22.13 or newer, Git and OpenSSL. Install requirements.txt. Live mode requires the existing GitHub App settings, an HTTPS PUBLIC_URL, and BRANCHLENS_SESSION_KEY. Generate the latter in a trusted terminal:

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Store the key in the hosting provider's secret configuration, not Git, logs or chat. Keep it separate from database backups. Changing it invalidates existing encrypted sessions; plan session invalidation before rotation. Legacy plaintext sessions are removed at startup, but deleted SQLite pages, WAL files and old backups can retain sensitive material. Revoke affected credentials and handle historical backups under your retention policy.

Use a dedicated persistent private data directory owned by the service user. Verify existing directory permissions, backups and restore procedures. Run one service instance and one worker only. Preview mode is sample data, not evidence of live GitHub integration.

## Release gates (not yet satisfied)

- Full regression suite and dependency advisory audit pass; review vendored TypeScript separately.
- Isolate all repository processing from application credentials at OS/container level. Enforce network restrictions, read-only filesystem, hard memory/CPU/PID quotas, bounded Git fetch/storage and job-wide deadlines.
- Test hostile inputs, resource exhaustion, authorization boundaries, webhook ordering and recovery.
- Verify deployment runtime, secrets, persistence, monitoring and backup restore in staging.
- Validate compiler accuracy on independently labelled real PRs per CORE.md.

Do not expose live scanning to arbitrary repositories until isolation and resource controls have been validated. Do not treat a green targeted CI job as production certification.

## Reporting

Report suspected vulnerabilities privately to the repository maintainer. Do not include access tokens, private repository contents or other secrets in public issues.
