# BranchLens for agents and CI

## Primary tool: preflight

    python branchlens.py --repo /src/project preflight --base HEAD --working-tree

Available as MCP `preflight` and POST `/v1/tools/preflight`, with the same inputs as impact_of_diff. Returns version, base/head, decision, incomplete, uncovered_paths, skipped, findings, test_coverage and next_actions. Each test_coverage row identifies a changed symbol and up to three direct static call references (file and line), changed tests first, or no_reference. No test execution or runtime coverage is implied. Use impact_of_diff for the full graph and PR checks as a backstop.

## Full report and supporting queries

Run from the extracted BranchLens directory. Python 3.11+, Git and Node.js 20+ are required.

    python branchlens.py --repo /src/project impact_of_diff --base main --head HEAD
    python branchlens.py --repo /src/project impact_of_diff --base HEAD --working-tree
    python branchlens.py --repo /src/project impact_of_diff --base main --patch proposed.diff
    python branchlens.py --repo /src/project callers_of src/price.ts
    python branchlens.py --repo /src/project tests_for src/price.ts

Working-tree mode includes changes to tracked files and staged additions. Add a new file to the index to include it. Patch mode applies the patch to base in a temporary Git object store with its own index. Its generated head is local to that query. Commit-range output uses the original SHAs. Callers include inferred consumers, with a line and relationship per hop. tests_for returns candidate test files, including the queried file if it is itself a test.

Use --config <json-file> before the subcommand to match repository settings in the dashboard, and --cache <folder> to select private cache storage.

## HTTP API

Start the repository-scoped service with a private token supplied in BRANCHLENS_API_TOKEN:

    python branchlens.py --repo /src/project api --port 8765

POST JSON to /v1/tools/impact_of_diff, /v1/tools/callers_of or /v1/tools/tests_for. Use the Authorization: Bearer header. The response is the same JSON object as the CLI. The service binds to loopback. To allow remote clients, terminate TLS at your own authenticated proxy. The service operator chooses the repository at launch.

    curl -sS -H "Authorization: Bearer $BRANCHLENS_API_TOKEN" -H 'Content-Type: application/json' \
      --data '{"base":"main","head":"HEAD"}' http://127.0.0.1:8765/v1/tools/impact_of_diff

The diff tool accepts base plus either head or a unified patch string. The other tools take path and an optional head revision. HTTP returns 401 for missing credentials, 400 for invalid input and 404 for unknown tools.

## MCP

Configure a stdio server in your MCP client:

    {
      "mcpServers": {
        "branchlens": {
          "command": "python3",
          "args": ["/opt/BranchLens/branchlens.py", "--repo", "/src/project", "mcp"]
        }
      }
    }

The server negotiates protocol 2025-06-18 and exposes tools/list and tools/call. No network listener is required.

## Self-hosted model triage

Without TRIAGE_ENDPOINT, analysis stays deterministic. Set the following on the GitHub App worker or the local CLI/API/MCP process to enable a model you operate. Use a locally served OpenAI-compatible model or an HTTPS endpoint on the customer's network.

    TRIAGE_ENDPOINT=http://127.0.0.1:11434/v1/chat/completions
    TRIAGE_MODEL=<installed-model-name>
    TRIAGE_TOKEN=<optional-private-endpoint-key>

To start the included local CPU model service on a Docker host:

    docker compose -f selfhost/compose.yml up -d
    docker compose -f selfhost/compose.yml exec model ollama pull qwen2.5:7b
    export TRIAGE_ENDPOINT=http://127.0.0.1:11434/v1/chat/completions
    export TRIAGE_MODEL=qwen2.5:7b

The initial image and model downloads require network access. Inference uses the local weights. Select a smaller installed model if memory is limited. The service listens on loopback and persists weights in a Docker volume. See [Ollama Docker setup](https://docs.ollama.com/docker) and [chat completions compatibility](https://docs.ollama.com/api/openai-compatibility).

The model receives up to 20 finding IDs, rule names, and evidence records containing paths, line numbers, revision SHAs, and static relationship labels. These metadata can be sensitive. The configured endpoint receives them. Raw files, patch text, PR descriptions and secrets are excluded from the model request. Endpoint redirects are disabled. The previous SUMMARY_ENDPOINT setting does not opt a customer into this richer input.

The model orders the selected findings and supplies an explanation with one or more exact evidence citations per finding. Invalid IDs, duplicate or missing rankings, unknown citations, non-JSON output and endpoint failures select deterministic fallback. Citation checks verify the reference; a reviewer still judges the explanation. Findings below the model limit remain in the complete deterministic report. On the dashboard, Ranked review priorities links citations to their source revision.

## Run recommended tests on GitHub Actions

In the consuming repository, place the extracted BranchLens application under .branchlens/ on the trusted base branch, including vendor/ and ci/. Copy .branchlens/ci/selected-tests.yml to .github/workflows/branchlens-selected-tests.yml. Enable GitHub Actions and permit the reporting job to write PR comments. The GitHub App's advisory check and the CI workflow are separate.

The workflow plans against the base and PR head, then starts one GitHub-hosted job per recommended test (up to 50 per run). It compares the checked-out revision with the event before executing. PR code and dependency installation run inside a disposable Docker container with no passed GitHub token, repository secrets, host Docker socket or Actions command files. The privileged reporting job checks out only trusted base code and reads GitHub job status. Keep the workflow on GitHub-hosted runners. The plan uses default analysis settings; add --config with a trusted repository configuration to match any custom dashboard settings.

The default container has Node 22 and Python 3. It installs pytest, requirements.txt and npm ci for a root package lock as applicable. For pnpm, Yarn, editable Python installs, services, or custom workspaces, put your installation commands in .branchlens/ci/setup.sh on the trusted base. Adapt the trusted Dockerfile for your runtime. The selector supports pytest, Jest, Vitest and node --test. The package nearest the test determines the JS runner. Keep the CI environment consistent with the project.

A single bot comment shows each test file, the tested SHA, and Pass, Failed command, Incomplete or Not run, with a link to the CI attempt. Pass confirms the selected command exited successfully. A failing command can reflect an assertion failure, missing runner, collection error or timeout; the CI log distinguishes them. Zero recommendations, skipped tests, stale runs and test limits never produce a claim that all tests passed. Passing tests do not prove every possible downstream behavior.
