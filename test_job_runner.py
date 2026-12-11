import json
import os
import unittest
from unittest.mock import patch

import job_runner


class JobRunnerTests(unittest.TestCase):
    def test_fetch_container_has_network_and_writable_ephemeral_volume(self):
        args = job_runner._container_args(
            "fetch", "branchlens-job-test", "/tmp/cid", "branchlens-job:test"
        )
        self.assertIn("-i", args)
        self.assertIn("--network", args)
        self.assertEqual(args[args.index("--network") + 1], "bridge")
        mount = args[args.index("--mount") + 1]
        self.assertEqual(mount, "type=volume,src=branchlens-job-test,dst=/workspace")
        self.assertIn("--read-only", args)
        self.assertIn("--cap-drop=ALL", args)
        self.assertIn("--security-opt=no-new-privileges", args)

    def test_analysis_container_has_no_network_and_read_only_repository(self):
        args = job_runner._container_args(
            "analyze", "branchlens-job-test", "/tmp/cid", "branchlens-job:test"
        )
        self.assertIn("-i", args)
        self.assertEqual(args[args.index("--network") + 1], "none")
        self.assertEqual(
            args[args.index("--mount") + 1],
            "type=volume,src=branchlens-job-test,dst=/workspace,readonly",
        )
        self.assertIn("--user=1000:1000", args)
        self.assertIn("--memory=1g", args)
        self.assertIn("--pids-limit=64", args)

    def test_docker_environment_does_not_inherit_application_secrets(self):
        with patch.dict(os.environ, {
            "DOCKER_HOST": "tcp://runner.internal:2376",
            "DOCKER_TLS_VERIFY": "1",
            "DOCKER_CERT_PATH": "/run/secrets/docker",
            "GITHUB_PRIVATE_KEY": "/run/secrets/github.pem",
            "GITHUB_CLIENT_SECRET": "oauth-secret",
            "BRANCHLENS_SESSION_KEY": "session-secret",
            "WEBHOOK_SECRET": "webhook-secret",
        }, clear=True):
            env = job_runner._docker_environment("/tmp/docker-config")
        self.assertEqual(env["DOCKER_HOST"], "tcp://runner.internal:2376")
        for name in ("GITHUB_PRIVATE_KEY", "GITHUB_CLIENT_SECRET",
                     "BRANCHLENS_SESSION_KEY", "WEBHOOK_SECRET"):
            self.assertNotIn(name, env)

    def test_container_backend_requires_explicit_docker_host(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "DOCKER_HOST"):
                job_runner._docker_environment("/tmp/docker-config")


    def test_installation_token_is_only_sent_to_fetch_container(self):
        calls = []
        docker_calls = []
        def fake_container(docker, env, mode, volume, image, payload, timeout):
            calls.append((mode, payload))
            return b'{"ok":true}' if mode == "fetch" else b'{"findings":[]}'

        def fake_docker(docker, args, env, **kwargs):
            docker_calls.append(args)
            return b"branchlens-volume"

        with patch("job_runner.shutil.which", return_value="/usr/bin/docker"), \
             patch("job_runner._docker_environment", return_value={"DOCKER_HOST": "tcp://runner:2376"}), \
             patch("job_runner._run_docker", side_effect=fake_docker), \
             patch("job_runner._start_volume_keeper", return_value="a" * 64), \
             patch("job_runner._remove_container"), \
             patch("job_runner._run_container", side_effect=fake_container):
            report = job_runner.run_isolated_job(
                "owner/repo", 12, "main", "short-lived-installation-token",
                "a" * 40, "b" * 40, {"branches": ["main"]},
            )

        self.assertEqual(report, {"findings": []})
        self.assertEqual([mode for mode, _ in calls], ["fetch", "analyze"])
        self.assertEqual(calls[0][1]["token"], "short-lived-installation-token")
        self.assertNotIn("token", calls[1][1])
        self.assertNotIn("short-lived-installation-token", json.dumps(calls[1][1]))
        self.assertIn("o=size=512m,uid=1000,gid=1000,mode=0755", docker_calls[0])
        self.assertEqual(docker_calls[-1][:3], ["volume", "rm", "-f"])

    def test_volume_keeper_preserves_tmpfs_mount_without_network(self):
        args = job_runner._keeper_args("branchlens-job-test", "branchlens-job:test")
        self.assertIn("--network=none", args)
        self.assertIn("--read-only", args)
        self.assertIn("--user=1000:1000", args)
        self.assertEqual(
            args[args.index("--mount") + 1],
            "type=volume,src=branchlens-job-test,dst=/workspace",
        )
        self.assertEqual(args[-2:], ["branchlens-job:test", "infinity"])

    def test_unknown_container_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            job_runner._container_args(
                "other", "branchlens-job-test", "/tmp/cid", "branchlens-job:test"
            )

    def test_repository_and_commit_validation(self):
        with patch("job_runner.shutil.which", return_value="/usr/bin/docker"):
            with patch.dict(os.environ, {"DOCKER_HOST": "unix:///var/run/docker.sock"}):
                with self.assertRaises(ValueError):
                    job_runner.run_isolated_job(
                        "../evil/repo", 1, "main", "token",
                        "a" * 40, "b" * 40, {},
                    )
                with self.assertRaises(ValueError):
                    job_runner.run_isolated_job(
                        "owner/repo", 1, "main", "token",
                        "not-a-sha", "b" * 40, {},
                    )


if __name__ == "__main__":
    unittest.main()
