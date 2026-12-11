# BranchLens isolated job runner — staging runbook

## Why a separate host is required

The Render application service is the control plane: it verifies GitHub webhooks, checks repository permissions, creates short-lived installation tokens, stores reports and publishes check runs. It must not execute repository analysis itself.

A dedicated Linux VM runs the Docker daemon and receives only Docker API requests from the BranchLens application over SSH. Render's standard web-service runtime is not the Docker runner. Do not expose a Docker socket inside the public web service.

## Minimum staging topology

- One dedicated Ubuntu 24.04 LTS VM, initially single-tenant.
- One BranchLens worker instance and one active job at a time.
- Docker Engine and OpenSSH server on the VM.
- SSH-only Docker API transport; no public Docker TCP listener.
- A dedicated egress policy for the fetch container. The analyzer container has no network.
- A preloaded, trusted BranchLens job image built from the same reviewed commit as the application.

For a first single-job staging test, size the VM for at least 4 GiB RAM and 2 vCPUs, with enough disk for the Docker image and logs. The 512 MiB repository tmpfs and container memory limits consume host memory; monitor usage before increasing concurrency. These are starting values, not production capacity guarantees.

## 1. Prepare the runner host

Install Docker Engine from Docker's official Ubuntu repository and OpenSSH Server. Keep the host patched. Configure the firewall to:

- Allow inbound SSH only from the Render service's current outbound IP ranges or a private VPN path.
- Deny inbound Docker TCP ports 2375 and 2376.
- Allow the Docker daemon and fetch containers only the outbound traffic needed for the approved GitHub endpoints.
- Keep administrative SSH access separate from the application key.

Do not assume Docker's default bridge network is an egress allowlist. The fetch container uses bridge networking to reach GitHub; enforce outbound restrictions at the host/network layer or through a controlled egress gateway. The analyzer container is explicitly created with `--network=none`.

## 2. Create the restricted Docker API account

Create a dedicated SSH account, for example `branchlens-runner`. It needs Docker daemon access, which is effectively root-equivalent. Do not use this account for interactive administration or unrelated workloads.

Generate a dedicated Ed25519 key pair for the BranchLens application. Add only the public key to the account's `authorized_keys`, using a forced command and disabling forwarding:

```text
restrict,command="/usr/bin/docker system dial-stdio" ssh-ed25519 AAAA... branchlens-render
```

Confirm the Docker binary path on the host before using it in the forced command. The key must not allow a shell, PTY, port forwarding, agent forwarding or X11 forwarding. Keep a separate administrator key for host maintenance.

Obtain the runner's SSH host public key through a trusted administrative channel and verify its fingerprint out of band. Create a known-hosts entry for the exact hostname (and port, if non-standard). Never trust an unauthenticated `ssh-keyscan` result as the source of truth.

## 3. Preload the trusted job image

From a trusted checkout of the reviewed BranchLens commit, build the image and load it onto the runner daemon. The image is used by the fetch, analysis and volume-keeper containers:

```sh
docker build -t branchlens-job:staging .
docker image inspect branchlens-job:staging
```

Record the immutable image digest. Set `BRANCHLENS_JOB_IMAGE` to that digest (or to a unique commit tag that is never overwritten). Job execution uses `--pull=never`; the runner must already have the image. Repeat this process deliberately for every reviewed image update.

The application Docker image includes the Docker CLI and SSH client. It does not include a local Docker daemon.

## 4. Configure Render staging secrets

On a dedicated staging application service, add:

- `BRANCHLENS_JOB_BACKEND=container`
- `BRANCHLENS_JOB_IMAGE=branchlens-job:staging` (replace with the recorded immutable digest for release validation)
- `DOCKER_HOST=ssh://branchlens-runner@runner.example.com`
- Secret File `branchlens-runner-key` containing the private Ed25519 key.
- Secret File `branchlens-runner-known-hosts` containing the verified host-key entry.
- `BRANCHLENS_RUNNER_SSH_KEY_FILE=/etc/secrets/branchlens-runner-key`
- `BRANCHLENS_RUNNER_SSH_KNOWN_HOSTS_FILE=/etc/secrets/branchlens-runner-known-hosts`

Use the exact hostname and secret-file paths for the selected provider. Do not paste private keys, host private keys, GitHub App private keys or session secrets into chat, Git, logs or issue comments.

The runner transport code creates a private temporary SSH home, uses strict host-key checking and does not forward the application environment or credentials to job containers. The fetch container receives only the short-lived installation token for Git access. The analyzer container receives neither that token nor the application's secrets.

## 5. Verify the runner before enabling live scanning

From the application environment, confirm that the Docker CLI can reach the remote daemon over SSH and that the preloaded image is visible. Then run a controlled integration test with the private `branchlens-staging-test` repository.

Expected test case:

- Base commit: `price(value: number)`.
- Pull request head: `price(value: string)`.
- Existing caller remains: `price(42)`.
- Expected result: a finding at the call site, or an explicit incomplete/unsupported result. A silent success is not acceptable.

Check the GitHub check run and BranchLens report. Confirm the installation token is absent from analysis container environment, the analysis container has no network, the repository mount is read-only during analysis, and the temporary volume disappears after success and failure.

Repeat with:
- a deliberately oversized repository;
- a fetch timeout;
- an analyzer timeout;
- a canceled job;
- a simulated Docker daemon disconnect;
- a malformed Git object or unusual path;
- two sequential jobs to confirm no repository data leaks between volumes.

Do not test with a production repository until the private test repository passes.

## 6. Operational controls

- Keep job concurrency at one during staging.
- Alert on job timeout, failed cleanup, runner unavailability and high memory/disk use.
- Periodically inspect volumes labelled `branchlens.ephemeral=true`; reconcile orphaned volumes only after confirming no active job uses them.
- Keep Docker daemon logs and SSH authentication logs, but never log installation tokens or request payloads.
- Rotate the SSH key and known-hosts entry through a controlled change.
- Keep the application in preview/read-only mode if the runner is unavailable or its security posture cannot be confirmed.

A green CI suite validates the code paths and local container mechanics. It does not replace the real remote-runner and hostile-input staging tests above.
