"""End-to-end tests for the supported preflight CLI."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().with_name("branchlens.py")


class CoreCLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "BranchLens Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        (self.repo / "a.ts").write_text("export function f(x: string) {}\n")
        (self.repo / "b.ts").write_text("import { f } from './a';\nf('x');\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args], text=True, timeout=30)

    def preflight(self, *args):
        output = subprocess.check_output(
            [sys.executable, str(CLI), "--repo", str(self.repo),
             "preflight", "--base", self.base, *args],
            text=True, timeout=60)
        return json.loads(output)

    def change_signature(self):
        (self.repo / "a.ts").write_text("export function f(x: number) {}\n")

    def assert_breakage(self, report):
        self.assertEqual(report["base"], self.base)
        self.assertEqual(report["decision"], "review")
        self.assertEqual(len(report["findings"]), 1)
        finding = report["findings"][0]
        self.assertEqual(finding["path"], "b.ts")
        self.assertEqual(finding["line"], 2)
        self.assertEqual(finding["code"], 2345)

    def test_committed_revisions(self):
        self.change_signature()
        self.git("add", "a.ts")
        self.git("commit", "-qm", "change signature")
        head = self.git("rev-parse", "HEAD").strip()
        report = self.preflight("--head", "HEAD")
        self.assert_breakage(report)
        self.assertEqual(report["head"], head)

    def test_working_tree_patch_preserves_repository(self):
        self.change_signature()
        status = self.git("status", "--porcelain")
        diff = self.git("diff", "HEAD")
        report = self.preflight("--working-tree")
        self.assert_breakage(report)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.base)
        self.assertEqual(self.git("status", "--porcelain"), status)
        self.assertEqual(self.git("diff", "HEAD"), diff)

    def test_unchanged_revisions_have_no_findings(self):
        report = self.preflight("--head", "HEAD")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["base"], report["head"])

    def test_batch_snapshot_preserves_blob_boundaries(self):
        from symbol_core import snapshot
        samples = {"empty.ts": b"", "space name.ts": b"// no final newline",
                   "nested.json": b'{"x":"value"}\n', "unicode.ts": "// café\n".encode()}
        for name, data in samples.items():
            (self.repo / name).write_bytes(data)
        (self.repo / "ignored.txt").write_text("not source")
        self.git("add", ".")
        self.git("commit", "-qm", "snapshot fixtures")
        actual = snapshot(self.repo, "HEAD")
        for name, data in samples.items():
            self.assertEqual(actual[name], data.decode())
        self.assertNotIn("ignored.txt", actual)
        self.assertNotIn("empty.ts", snapshot(self.repo, self.base))

    def test_invalid_revision_fails(self):
        result = subprocess.run(
            [sys.executable, str(CLI), "--repo", str(self.repo),
             "preflight", "--base", "nonexistent-revision"],
            capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
