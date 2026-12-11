# BranchLens V1 Release Plan

## Product definition

BranchLens V1 is a TypeScript-first change-impact analyzer for GitHub pull requests.

**Promise:** identify downstream callers that may be broken by a code change before the change is merged.

V1 is a focused release, not the full enterprise roadmap. It must be useful, explainable, secure, and honest about analysis gaps.

## V1 scope

### Included
- TypeScript-first semantic analysis using the TypeScript compiler API.
- Detection of newly introduced call-site diagnostics associated with changed declarations.
- Conservative detection of removed or renamed declarations and affected references.
- Exact finding locations, evidence, confidence, and explicit analysis gaps.
- GitHub pull-request analysis and check reporting.
- Dashboard for connected repositories, scan history, and reports.
- Bounded processing, authenticated webhook handling, encrypted credentials, operational health checks, and recovery procedures.

### Deferred
- General-purpose multi-language impact analysis.
- Cross-repository dependency intelligence.
- Enterprise SSO, SCIM, advanced RBAC, and organization governance.
- Automatic code changes and AI-generated remediation.
- Runtime coverage claims and runtime execution of repository code.

Python, Go, legacy framework, and other experimental paths must not be marketed as V1-supported unless separately validated and explicitly included in the release contract.

## Release-blocking gates

### 1. Analysis correctness
- Build an independently labelled corpus of real TypeScript pull requests.
- Report exact-site precision, recall, abstentions, and unsupported cases.
- Preserve conservative abstention when symbol or call-site matching is ambiguous.
- Test overloads, aliases, shadowing, re-exports, project references, nested tsconfigs, generated declarations, safe coordinated renames, and pre-existing diagnostics.
- Do not present synthetic benchmark results as real-world accuracy.

### 2. Security and isolation
- Treat repository contents, Git objects, config files, and analysis outputs as untrusted.
- Do not install dependencies or execute repository code.
- Isolate every repository-processing operation, including Git fetch/tree inspection, parsing, compiler execution, and dependency declaration handling.
- Enforce job-wide deadlines, bounded input/output, CPU, memory, process and disk limits.
- Prevent workers from accessing application credentials, session keys, and unrelated host files.
- Restrict network access to the minimum required for controlled source retrieval.
- Validate cleanup after success, timeout, cancellation, and worker/container failure.

### 3. GitHub integration
- Verify webhook signatures and deduplicate deliveries.
- Use least-privilege installation permissions.
- Handle opened, synchronize, reopened, closed, and installation/repository removal events safely.
- Avoid publishing stale results if the PR head or base changes during analysis.
- Verify end-to-end installation, analysis, check publication, retry, and revocation flows.

### 4. Reliability and operations
- Run the complete regression suite and dependency audit.
- Validate queue recovery, duplicate delivery handling, graceful shutdown, and bounded retries.
- Verify persistent storage, backup, restore, and rollback procedures.
- Test health/readiness behavior during startup, failure, and shutdown.
- Capture structured operational metrics without logging repository secrets or source contents.

### 5. Product readiness
- Publish accurate setup and permissions documentation.
- Explain supported TypeScript configurations and known limitations.
- Make incomplete analyses visibly distinct from clean analyses.
- Provide reproducible reports with base/head commit identifiers.
- Complete a private beta with real repositories before public launch.

## Release acceptance

V1 may be called production-ready only after all critical security gates pass, the complete test suite and dependency audit pass, GitHub end-to-end flows are verified, and an independently labelled real-PR evaluation meets the published precision threshold while reporting recall and abstentions.

A successful CI run or synthetic benchmark alone is not release approval.

## Execution order

1. Stabilize the TypeScript core and merge only verified compiler fixes.
2. Close repository-processing isolation gaps.
3. Complete real-world accuracy evaluation and regression coverage.
4. Verify GitHub integration end to end.
5. Verify operational recovery, deployment, backup, and restore.
6. Run a private beta and resolve release-blocking feedback.
7. Tag and publish V1.0.0.

## Current audit notes

- The repository already contains a TypeScript-first core, GitHub integration, a dashboard, security controls, and a CI workflow.
- The core documentation describes the analyzer as experimental and identifies important resolution limitations.
- The benchmark currently contains six synthetic cases and is explicitly not independent real-world validation.
- Security documentation identifies remaining gaps in comprehensive isolation of repository-processing operations.
- The CI workflow has core, full-suite, dependency-audit, and container-smoke jobs.
- At the start of this V1 effort, the latest observed main-branch workflow run and the latest compiler-default-library pull-request workflow run both completed successfully. This does not replace the release gates above.
