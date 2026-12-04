# BranchLens — agent preflight

A runner-first CLI and GitHub Action, with an optional legacy self-hosted GitHub App for Python, Go, JavaScript and TypeScript codebases. On PR open, update, or reopen, it compares the merge base with the head, creates or updates a GitHub check run and links to a repository-protected interactive report. Requires Python 3.11+, Node.js 20+, Git, OpenSSL and SQLite 3.35+.

## Start here: agent preflight

    python branchlens.py --repo /src/project preflight --base HEAD --working-tree

Use before committing. The compact JSON includes findings, decision, analysis gaps, and up to three direct static test references per changed symbol, changed tests first. Fixtures are excluded. No reference is not proof of absent runtime coverage. GitHub/GitLab PR checks remain the backstop. See AGENTS-API.md.

## Try the complete review locally

    python server.py --demo

Visit http://127.0.0.1:8080 and open PR #19 for the TSX storefront example or PR #18 for Python. Expand the public-interface finding, inspect the caller and recommended test, mark a finding useful, then return to the dashboard to inspect review activity. The demo creates a real two-commit Git repository and analyzes it. Demo storage is separate and its listener is loopback-only. Run the automated integration checks with:

    python -m unittest -v

The original Python-only offline starter remains available:

    python review.py /path/to/repository main HEAD -o report.html

## Recommended: GitHub Action (no app or OAuth)

Copy this distribution into `.branchlens/` in your repository and copy `ci/branchlens.yml` to `.github/workflows/branchlens.yml`. Merge these trusted files into the base branch before opening a PR. The built-in GitHub token publishes one rolling comment. No external service, custom secrets or persistent database setup is needed; the CLI uses a disposable local SQLite cache. Python 3.11, Node 20 and Git are required. Locally install `requirements.txt` and run the preflight command above.

The workflow uses `pull_request_target` only to run trusted base-branch tooling; never execute PR code, install PR dependencies or use a shared persistent runner with this privileged job. The outcome counter tracks author-attributed synchronize events that modify or remove a previously flagged call-site line after publication, on descendant commits only. It is a proxy for response, not proof of a fix or causation; force pushes, missed events and indirect fixes are not counted. State lives in the bot comment.

## Optional legacy GitHub App setup

1. Under GitHub developer settings, create a GitHub App. Supply your HTTPS deployment origin as the homepage, its /callback URL as the user authorization callback and /webhook as the active webhook URL. Keep setup URL empty. Generate a strong webhook secret, a client secret and a private key.
2. Select repository permissions Contents (read), Pull requests (read), Checks (read/write), and default Metadata (read). Subscribe to Pull request events. Installation and repository-selection events are also handled. Configure installation availability for the intended pilot account.
3. Set the environment below using your service manager or private environment file. PUBLIC_URL is the HTTPS origin without a trailing slash. Keep the private key and state directory accessible only to the service account. SQLite holds short-lived viewer tokens, repo caches and private reports. Place persistent state on an encrypted volume and back it up.

    PUBLIC_URL=https://review.example.com
    GITHUB_APP_SLUG=your-github-app-slug
    GITHUB_APP_ID=your-numeric-app-id
    GITHUB_CLIENT_ID=your-client-id
    GITHUB_CLIENT_SECRET=your-client-secret
    GITHUB_PRIVATE_KEY=/private/keys/github-app.pem
    WEBHOOK_SECRET=the-same-secret-configured-in-github
    IMPACT_DATA=/private/impact-state

4. Start one instance with those variables exported: python server.py --port 8080. Route your HTTPS reverse proxy to its loopback listener. For container deployments BIND_ADDRESS can override the live bind address. The service needs outbound HTTPS to GitHub. It recovers interrupted jobs at startup and retries transient failures up to five times. A redelivered webhook with the same delivery ID is deduplicated. After fixing an exhausted job, updating or reopening the PR creates a fresh job.
5. Sign in through the dashboard, choose Connect a repository, and select a pilot repository. Open or update a PR. Check that the check run links to the correct head analysis, that the suggested caller link points to its import or call, and that synchronizing the PR publishes the result on the new head SHA. The dashboard checks viewer access through GitHub. Repository administrators can edit settings.

## Analysis and settings

The engine indexes Python AST facts, Go source facts and frontend parser facts by Git blob ID, reuses unchanged facts between revisions, and assembles each revision's graph separately. Go support detects exported declarations, package imports, common HTTP route registrations and conventional `_test.go` files using conservative dependency-free lexical analysis; it does not execute Go code or claim full compiler/type-checker coverage. It records commits, added/deleted/modified paths and before/after line ranges. Root and src layouts are supported. Findings cover changed public declarations, shared modules, changed dynamic execution calls, migration rollback questions and missing statically linked tests. Each risk flag is a review prompt.

The report links to source lines, changed definitions, shortest import/call paths, literal file references, route-like declarations and literal HTTP references. Changed files are listed for all languages. Python uses its standard AST parser. Frontend analysis uses the bundled TypeScript 5.9.3 parser and reads committed source without installing repository packages. The adapter follows relative imports, barrel re-exports, and literal require/import calls. It maps probable calls and JSX tags back to imported exports and recommends reachable .test/.spec and __tests__ files. It handles extensionless paths, index modules and common JS-to-TS source extension substitutions. Resolution is a static approximation. For bare imports, the bundled TypeScript resolver reads committed tsconfig/jsconfig settings, including inherited path aliases, and resolves supported exports of uniquely named repository packages. Installed third-party dependencies, computed import targets and full type checking remain outside static coverage. Public declaration review covers directly exported declarations. Type-only imports can appear in the impact report. Service membership comes from configured path patterns. Configured service hosts link literal HTTP calls to matching method/path route decorators inside that service. These edges are labeled likely. Unmatched HTTP references remain visible for manual inspection. Runtime dispatch, generated code and dynamic service resolution remain outside static coverage. Syntax failures and size exclusions are listed. An inferred symbol reference may be shadowed at runtime. Test recommendations use direct symbol call references and naming conventions. A reviewer records test execution manually.

Repository settings accept shell-style patterns against full repository-relative paths. Example:

    {
      "branches": ["main", "release/*"],
      "ignore": ["vendor/*", ".venv/*"],
      "services": {"Billing": "billing/*", "Checkout API": "api/*"},
      "service_hosts": {"billing.internal": "Billing"},
      "exclude_edges": [["api/legacy.py", "billing/invoice.py"]]
    }

An excluded pair removes a disputed caller-to-dependency edge from subsequent analyses. GitHub repository permissions govern team access. The audit log records settings changes, check publications and review actions.

## Measurement and optional summaries

Dashboard metrics cover report opens, useful feedback, interface dismissals, suggested tests marked run, self-reported regressions, time to first review action, weekly PR volume and activity across consecutive weeks. Dismissals are a proxy for false positives. Test execution and regressions are self-reported. The 70% pilot target can be evaluated using “Opened with useful finding.”

Optional evidence-based model triage is configured in AGENTS-API.md.


## Review guidance and corrections

New analyses describe a changed file and its declarations, explain a leading risk, and recommend a concrete check. Questions for the author link to the source revision that generated the finding. Interface review includes detected route removals and probable argument-count mismatches for supported Python and TypeScript calls. Go exported declaration changes and package-import relationships are also surfaced; Go call-arity and full type compatibility are not inferred. Runtime dispatch, overloaded signatures, and framework-generated routes can require human review.

Open a report, select a changed file under Blast radius, and expand Inspect connections. The revision selector switches between the merge base and PR head. Each connection shows either confirmed import syntax or an inferred relationship. Findings are labeled Needs review. Repository readers can suggest that a connection be excluded. Administrators can apply the exclusion on the report and remove the pair later in repository settings. Applied changes affect subsequent analyses. The audit log records the reviewer and the pair. Parsed files are cached by blob and resolved graphs by revision and settings.

To try corrections locally, run the demo, open PR 19, expand its connections and apply an exclusion. Demo mode grants administrator access. A live pilot requires a configured HTTPS deployment, GitHub App credentials, and an installation on the selected repository.

## Next.js and Node.js reviews

Open demo PR 20 to trace an Express response change through a Next.js route handler to its storefront page. The Node test is also listed. In a live monorepo, map internal HTTP hosts to services in repository settings to connect absolute service URLs.

| Source | Relationships the report can follow |
| --- | --- |
| Next.js App Router | Root or src/app pages, nested layouts and segment boundaries, route groups and slots, exported HTTP handlers, dynamic segments and catch-all routes |
| Next.js Pages Router | Root or src/pages routes, index pages, API files, and special wrappers such as _app |
| Navigation and requests | Literal next/link destinations, fetch and imported Axios methods, method-specific API matching, basic middleware/proxy matcher patterns and potential matches for complex patterns |
| Next.js configuration | Configuration-file impact, literal basePath and pageExtensions, and changes to module-level use client/use server directives |
| Node.js modules | CommonJS exports, destructured require bindings, ESM imports, workspace conditional import/require targets, TypeScript aliases, and module-relative new URL asset references |
| Node.js servers | Common Express router declarations, nested named router mounts, Fastify route shorthand and literal route options, and direct HTTP/HTTPS createServer callbacks with literal request URL comparisons |
| Node.js tests | Conventional test directories, test- filenames, and .test/.spec modules connected to the change |

These are static review candidates. Dynamic rewrites, intercepting navigation, custom loaders, runtime plugin registration, computed URLs, arbitrary framework wrappers, and generated routes can require manual review. A route can be entered in multiple ways. Framework links identify possible impact and do not establish runtime reachability. Fixture tests analyze committed Next.js and Node.js source without installing its dependencies or running its HTTP server.


## Optional merge gate

Grant the GitHub App Checks write permission and accept the installation permission update. Open a PR to register the check named **BranchLens / Change impact**. To require completion, select this check and the BranchLens GitHub App as its expected source in your target branch rule. Leaving it unselected keeps it advisory. This build supports ordinary PR branches. Merge queue deployments need merge_group event processing before requiring this check.

**Pass** means the analyzer completed, examined supported code, and recorded no review signals or known coverage gaps. **Neutral** means findings deserve review, coverage is incomplete, or the branch is outside the configured scope. GitHub permits both conclusions for required status checks. An analysis error produces **Action required**, which can block a required check. Each head SHA has a separate run. Retried deliveries reuse an existing run for that head and PR. Read-only analysis does not execute recommended tests.


## Go, API contracts and database migrations

Go files are indexed without installing repository dependencies. BranchLens records exported functions, methods and types, package imports, common literal HTTP route registrations and conventional `_test.go` test files. This is lexical static analysis rather than `go vet` or a full Go AST/type-check pass; generated code, build tags, reflection and computed routes may need manual review.

OpenAPI JSON and YAML documents are compared between the merge base and PR head. Added and removed method/path operations, plus changed operation IDs, appear as `API contract` findings. YAML extraction intentionally handles the common `paths`/HTTP-method layout and does not fully resolve anchors, `$ref` targets or schema compatibility.

SQL migration files and migration/schema-named files are inspected for table operations and destructive statements. BranchLens flags destructive changes and searches committed source for references to changed schema objects. This is a conservative textual impact signal, not a database schema emulator: dialect-specific SQL, dynamically assembled queries, ORM mappings and implicit dependencies may require manual review.

## GitLab merge request analysis

Install Python dependencies with `python -m pip install -r requirements.txt` (also install Git and Node.js). The GitLab adapter uses the same analysis engine as GitHub. In a merge request pipeline with full Git history, run `python /trusted/BranchLens/gitlab.py --repo "$CI_PROJECT_DIR" > branchlens-report.json`. See `ci/gitlab-ci.yml` for a template; set `BRANCHLENS_HOME` to a trusted BranchLens installation available inside the runner (for example, bake it into a custom runner image and replace the template image). The adapter uses GitLab's diff base and source commit SHA. Ensure both commits are present locally. The JSON report can be retained as a pipeline artifact.

Optional `--publish` posts a merge request note using `CI_API_V4_URL`, `CI_MERGE_REQUEST_PROJECT_ID`, `CI_MERGE_REQUEST_IID` and `BRANCHLENS_GITLAB_TOKEN` (API-scoped token with permission to comment). Use only in a trusted job; never expose the token to fork or untrusted merge request code. Each publish creates a new note. GitLab OAuth, webhook ingestion, dashboard onboarding and live GitLab validation are not included.

OpenAPI analysis now parses YAML with PyYAML and resolves local component references, checks required request parameters/properties, schema types, enums, removed response codes and media types. It is heuristic, not a complete OpenAPI compatibility validator; external references and complex composition are not fully handled. Migration analysis now also flags edited/deleted historical migrations and scans references to old and new schema object names, including changed application files. SQL matching is lexical and may produce false positives; no live database is accessed.

## PR risk gate (v1)

Every fresh impact report includes `risk_gate`, with a deterministic 0–100 score,
weighted findings and revision/path/line evidence, coverage limitations, policy and
recommendation. Scores are heuristic review indicators, not calibrated probabilities.
The dashboard displays the same report. Suggested tests are not verified test results.

Default mode is advisory: risky or incomplete reports produce a neutral GitHub check.
To enforce, add the following key to the existing repository settings JSON (or the
trusted CLI/GitLab configuration JSON alongside existing settings):

```json
"risk_gate": {"mode": "enforce", "threshold": 70, "block_incomplete": false}
```

GitHub enforcement requires configuring `BranchLens / Change impact` as a required
check in branch protection/rulesets. GitLab accepts `--config /trusted/config.json`
and exits 1 when enforcement blocks; configure the pipeline as required and keep
policy and analysis code outside untrusted merge-request changes. The default CI
example remains advisory. CLI/API/MCP expose the report but do not block merges.
Incomplete coverage is neutral by default; opt into blocking it explicitly. GitHub
neutral checks may satisfy required checks. Existing saved reports need a fresh scan.
Weights are defined in `risk_gate.py`; duplicate identical findings are counted once,
and the total is capped at 100. High risk starts at 70, medium at 30; the enforcement
threshold is independently configurable. Contract evidence may be file-level (line 1).
Validate thresholds against real repositories before enabling enforcement.

### Finding confidence
Evidence findings describe observed static declaration, route, OpenAPI or migration changes, not proof of runtime failure. Heuristic findings include inferred call compatibility, dynamic execution, missing linked tests, shared modules and inferred schema references. The dashboard opens Evidence by default and collapses Heuristic findings and risk reasons. Both tiers retain their existing risk weights; filename-only Sensitive path findings have been removed and no longer contribute to newly calculated scores. Re-run older reports to refresh their saved scores and labels.
