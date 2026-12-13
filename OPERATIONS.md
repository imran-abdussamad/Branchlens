# Hosted operations

These settings apply to the optional GitHub App service. The Action uses the customer's ephemeral runner. Before upgrading, take a snapshot and stop the previous worker. Startup adds columns and indexes to existing SQLite databases. Use one instance and one worker with a private persistent data volume.

## Configure the service

- Set `BRANCHLENS_METRICS_TOKEN` to a separate random secret. Scrape `GET /metrics` over HTTPS every minute with `Authorization: Bearer <secret>`. The endpoint denies access until configured. Keep it private.
- Set `BRANCHLENS_ALERT_URL` to an HTTPS receiver for JSON POSTs containing `event` equal to `job_exhausted` and the numeric `job_id`. Treat the URL as a secret. Return 2xx and deduplicate by job ID. Failed delivery is retried after five minutes, including after restart. Without a URL, route CRITICAL JSON logs to the on-call system. A fifth failed attempt, including interrupted work, is terminal. Check the stored error class and service logs, resolve the cause, then reopen the PR or push a new revision.
- Mount a private, durable, independently backed-up directory at `BRANCHLENS_BACKUP_DIR` (mode 0700). The default is `IMPACT_DATA/backups` on the same volume. It cannot recover from loss of that volume. Keep the session key separately and restrict backup access like the live database.
- Configure `BRANCHLENS_TRUSTED_PROXIES` only for known ingress networks as comma-separated CIDRs. The service walks X-Forwarded-For from the right while the connecting hop is trusted. Otherwise it uses the socket peer. Verify that the proxy appends the actual client address and strips forged headers. Clients behind an unconfigured proxy share a quota.
- Login and callback share 20 requests per minute per IP. API routes share 180. A 429 includes Retry-After. Health checks and signed webhooks are independent. Keep TLS and traffic limits at the ingress too.

Access logs contain a fixed route label, method, status and duration. Never enable raw URL logging at the proxy for OAuth callbacks. The dashboard caches the paginated repository list per session for 30 seconds, so permission revocations can take that long to hide overview data. Individual reports and admin operations check GitHub directly. GETs retry transient server errors twice. Long rate limits return 503 and Retry-After. Workers defer retries. Writes are never replayed automatically by the HTTP client.

## Monitor

All metrics are gauges prefixed with `branchlens_`. Latency is mean seconds from enqueue to terminal outcome including waits and retries over 24 hours. Abstention rate is incomplete reviews plus exhausted jobs divided by completed, incomplete and exhausted jobs in that window. Superseded and out-of-scope jobs are excluded. No sample produces NaN. Failed jobs are operational failures, separate from checks reporting broken code.

Page for any exhausted job, pending alerts older than ten minutes, a missing scrape or failed readiness for five minutes, or a last successful backup older than 26 hours. Investigate queue age above five minutes and an abstention rate above 20% over at least 20 reviews. Log-level CRITICAL includes backup and maintenance failures. Job logs identify the internal job ID and attempt. Webhook delivery IDs remain deduplicated for 30 days. Each new head replaces queued work for the same PR. Running work may finish but the check is cancelled if GitHub's base or head has changed.

## Retention and restore

The live worker checks maintenance between jobs, at most once per minute. Startup runs overdue tasks. It snapshots daily using SQLite's online backup API and integrity check, retaining 14 days. Hourly cleanup removes expired sessions, 30-day-old delivery IDs and terminal jobs, and 90-day-old activity and feedback events. Unacknowledged failed jobs remain until an alert succeeds. Saved reports and repository configuration are retained. Weekly cleanup clears both disposable caches and runs VACUUM. Reserve free space for snapshots and at least two extra database copies for compaction. VACUUM can delay writes. If the daily backup fails, only expired sessions are pruned until it succeeds.

The restore-drill CI job creates an isolated database, runs scheduled backup, restores to a new path, checks integrity and saved data, and processes a queued job using a mocked review. It never accesses production. Monthly, repeat the [restore procedure](SECURITY.md#database-backup-and-restore-linux) with an actual off-volume snapshot in an isolated environment. Verify job counts, report IDs and session decryption. Keep webhook processing disabled until deliveries since the snapshot are reconciled. Initial recovery objectives are 24 hours of data loss at most and service restoration within one hour. Measure both during drills.

## When to migrate

Start the PostgreSQL and durable queue migration when **any** of these conditions holds.

- A second service replica, parallel worker or automatic failover is required.
- Queue depth exceeds 20 or oldest queued age exceeds 300 seconds for 15 consecutive minutes during normal traffic after excluding GitHub backoff and sandbox outages.
- Database lock errors exceed 1% of writes over 15 minutes, or compaction repeatedly blocks writes longer than 30 seconds.
- The database exceeds 5 GiB or an actual restore exceeds the one-hour recovery objective.

Keep the SQLite process lock until cutover. Rehearse schema conversion and reconcile row counts first. Migrate delivery IDs and jobs with transactional enqueue, unique active work per PR head, leased claims, retry backoff and a dead-letter queue. Drain the single worker, take a final snapshot, reconcile pending deliveries and verify checks before enabling additional workers. Preserve the original database for rollback.
