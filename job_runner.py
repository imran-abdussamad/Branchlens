"""Run the complete repository-processing lifecycle in disposable containers.

The Docker daemon is a privileged infrastructure dependency. Prefer a dedicated,
network-restricted runner host reached over mutually authenticated TLS.
"""
import json
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

MAX_INPUT_BYTES = 1_000_000
MAX_OUTPUT_BYTES = 32_000_000
REPO_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", re.ASCII)


def _docker_environment(config_dir):
    env = {
        key: os.environ[key]
        for key in (
            "PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL",
            "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH",
            "DOCKER_API_VERSION",
        )
        if key in os.environ
    }
    if not env.get("DOCKER_HOST"):
        raise RuntimeError("Container job backend requires an explicit DOCKER_HOST")
    env["HOME"] = str(config_dir)
    env["DOCKER_CONFIG"] = str(config_dir)
    return env


def _run_docker(docker, args, env, input_data=None, timeout=30, output_limit=65536):
    command = [docker, *args]
    with tempfile.TemporaryFile() as output:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE if input_data is not None else subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=(os.name == "posix"),
        )
        try:
            proc.communicate(input_data, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            if os.name == "posix":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                proc.kill()
            proc.communicate()
            raise TimeoutError("Container operation exceeded its deadline") from exc
        if proc.returncode:
            raise RuntimeError("Container operation failed")
        size = output.tell()
        if size > output_limit:
            raise ValueError("Container output exceeds the configured byte limit")
        output.seek(0)
        return output.read()


def _container_args(mode, volume, cidfile, image):
    if mode not in ("fetch", "analyze"):
        raise ValueError("Unknown container job mode")
    readonly = ",readonly" if mode == "analyze" else ""
    network = "bridge" if mode == "fetch" else "none"
    args = [
        "run", "--rm", "-i", "--cidfile", str(cidfile),
        "--network", network,
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=1g", "--memory-swap=1g", "--cpus=1",
        "--pids-limit=64",
        "--ulimit", "nofile=256:256",
        "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=128m",
        "--mount", f"type=volume,src={volume},dst=/workspace{readonly}",
        "--pull=never",
        "--workdir=/app",
    ]
    # Fetch writes the disposable volume. Analysis runs as the image's
    # unprivileged application user and receives the volume read-only.
    if mode == "fetch":
        args.append("--user=1000:1000")
    else:
        args.append("--env=BRANCHLENS_ANALYZER_BACKEND=local")
        args.append("--user=1000:1000")
    args.extend(["--entrypoint=python", image, "/app/job_sandbox.py", mode])
    return args


def _remove_container(docker, env, container_id):
    if not isinstance(container_id, str) or not re.fullmatch(r"[0-9a-f]{64}", container_id):
        return
    try:
        _run_docker(
            docker, ["rm", "-f", container_id], env,
            timeout=15, output_limit=1024,
        )
    except (RuntimeError, TimeoutError, ValueError):
        logging.warning("Could not confirm job container cleanup")


def _keeper_args(volume, image):
    return [
        "run", "--rm", "--detach",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=128m", "--memory-swap=128m", "--cpus=0.25",
        "--pids-limit=8",
        "--mount", f"type=volume,src={volume},dst=/workspace",
        "--pull=never",
        "--user=1000:1000",
        "--entrypoint=sleep", image, "infinity",
    ]


def _start_volume_keeper(docker, env, volume, image):
    with tempfile.TemporaryDirectory(prefix="branchlens-keeper-cid-") as directory:
        cidfile = Path(directory) / "container.cid"
        args = _keeper_args(volume, image)
        args[3:3] = ["--cidfile", str(cidfile)]
        try:
            output = _run_docker(docker, args, env, timeout=30, output_limit=1024)
        except TimeoutError:
            try:
                _remove_container(docker, env, cidfile.read_text().strip())
            except OSError:
                pass
            raise
        container_id = output.decode("ascii", "replace").strip()
        if not re.fullmatch(r"[0-9a-f]{64}", container_id):
            try:
                _remove_container(docker, env, cidfile.read_text().strip())
            except OSError:
                pass
            raise RuntimeError("Could not identify disposable volume keeper")
        return container_id


def _run_container(docker, env, mode, volume, image, payload, timeout):
    with tempfile.TemporaryDirectory(prefix="branchlens-cid-") as directory:
        cidfile = Path(directory) / "container.cid"
        args = _container_args(mode, volume, cidfile, image)
        limit = MAX_OUTPUT_BYTES if mode == "analyze" else 1024
        try:
            return _run_docker(
                docker, args, env,
                json.dumps(payload, separators=(",", ":")).encode(),
                timeout=timeout,
                output_limit=limit,
            )
        except TimeoutError:
            try:
                _remove_container(docker, env, cidfile.read_text().strip())
            except OSError:
                logging.warning("Could not read timed-out job container ID")
            raise


def run_isolated_job(repo, number, branch, token, base, head, config):
    """Fetch and analyze a PR without exposing application credentials to analysis."""
    if not isinstance(repo, str) or not REPO_PATTERN.fullmatch(repo):
        raise ValueError("Invalid repository identifier")
    if any(part in (".", "..") for part in repo.split("/")):
        raise ValueError("Invalid repository identifier")
    if isinstance(number, bool) or not isinstance(number, int) or not 0 < number < 2**31:
        raise ValueError("Invalid pull request number")
    if not isinstance(branch, str) or not 0 < len(branch) <= 255:
        raise ValueError("Invalid base branch")
    if not isinstance(token, str) or not 0 < len(token) <= 4096:
        raise ValueError("Invalid installation token")
    sha_pattern = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", re.ASCII)
    if not isinstance(base, str) or not sha_pattern.fullmatch(base):
        raise ValueError("Invalid base commit")
    if not isinstance(head, str) or not sha_pattern.fullmatch(head):
        raise ValueError("Invalid head commit")
    if not isinstance(config, dict):
        raise ValueError("Invalid analysis configuration")

    payload_size = len(json.dumps(config, separators=(",", ":")).encode())
    if payload_size > MAX_INPUT_BYTES // 2:
        raise ValueError("Analysis configuration exceeds the input limit")

    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError("Container job backend requires the Docker CLI")
    image = os.environ.get("BRANCHLENS_JOB_IMAGE", "branchlens-job:local")
    if not isinstance(image, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._/:@-]{0,254}", image, re.ASCII
    ):
        raise ValueError("Invalid trusted job image reference")

    with tempfile.TemporaryDirectory(prefix="branchlens-docker-config-") as config_dir:
        Path(config_dir, "config.json").write_text("{}")
        env = _docker_environment(config_dir)
        volume = "branchlens-job-" + secrets.token_hex(16)
        _run_docker(
            docker,
            [
                "volume", "create", "--driver", "local",
                "--opt", "type=tmpfs",
                "--opt", "device=tmpfs",
                "--opt", "o=size=512m,uid=1000,gid=1000,mode=0755",
                "--label", "branchlens.ephemeral=true", volume,
            ],
            env,
            timeout=30,
            output_limit=1024,
        )
        keeper_id = None
        try:
            # Keep the tmpfs-backed volume mounted across the short-lived fetch
            # and analysis containers. The keeper itself has no network and
            # executes only sleep; it never receives repository data as code.
            keeper_id = _start_volume_keeper(docker, env, volume, image)
            _run_container(
                docker, env, "fetch", volume, image,
                {"repo": repo, "number": number, "branch": branch, "token": token},
                timeout=300,
            )
            raw = _run_container(
                docker, env, "analyze", volume, image,
                {"repo": repo, "number": number, "base": base, "head": head, "config": config},
                timeout=300,
            )
            report = json.loads(raw)
            if not isinstance(report, dict):
                raise ValueError("Analyzer returned an invalid report")
            return report
        finally:
            if keeper_id:
                _remove_container(docker, env, keeper_id)
            try:
                _run_docker(
                    docker, ["volume", "rm", "-f", volume], env,
                    timeout=20, output_limit=1024,
                )
            except (RuntimeError, TimeoutError, ValueError):
                logging.exception("Failed to remove disposable repository volume")
