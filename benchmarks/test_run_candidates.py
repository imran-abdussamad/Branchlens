import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from benchmarks import run_candidates as runner


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.case = {"id": "fixture", "repo": "date-fns/date-fns",
                     "base": "a" * 40, "head": "b" * 40,
                     "expected": None, "status": "candidate"}

    def test_invalid_repository(self):
        with patch.object(runner, "command") as cmd:
            result = runner.run(dict(self.case, repo="invalid/repo"))
        cmd.assert_not_called()
        self.assertEqual(result["failure_stage"], "validation")
        self.assertEqual(result["execution"], "failed")

    def test_fetch_failure(self):
        with patch.object(runner, "command", side_effect=[
            "", "", subprocess.TimeoutExpired("git fetch", 90)
        ]):
            result = runner.run(self.case)
        self.assertEqual(result["failure_stage"], "fetch")
        self.assertEqual(result["error_type"], "TimeoutExpired")
        self.assertIsNone(result["report"])

    def test_success(self):
        report = {"base": self.case["base"], "head": self.case["head"]}
        with patch.object(runner, "command", side_effect=[
            "", "", "", self.case["base"], self.case["head"], json.dumps(report)
        ]):
            result = runner.run(self.case)
        self.assertEqual(result["execution"], "completed")
        self.assertEqual(result["report"], report)
        self.assertIsNone(result["expected"])

    def test_main_persists_failed_case(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = Path(d) / "manifest.json"
            output = Path(d) / "out.json"
            manifest.write_text(json.dumps([self.case]))
            result = dict(self.case, execution="failed", elapsed_seconds=1,
                          failure_stage="fetch", error_type="TimeoutExpired")
            with patch.object(runner, "run", return_value=result), patch(
                "sys.argv", ["runner", "--manifest", str(manifest), "--output", str(output)]
            ):
                runner.main()
            self.assertEqual(json.loads(output.read_text()), [result])


if __name__ == "__main__":
    unittest.main()
