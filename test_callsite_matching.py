"""Regression tests for conservative TypeScript call-site matching."""
import json
import subprocess
import unittest
from pathlib import Path

ENGINE = Path(__file__).with_name("symbol_core.cjs")


def analyze(before, after, base_calls, head_calls=None):
    payload = {
        "base": {"a.ts": f"export function f(x: {before}) {{}}",
                 "b.ts": "import { f } from './a';\n" + base_calls},
        "head": {"a.ts": f"export function f(x: {after}) {{}}",
                 "b.ts": "import { f } from './a';\n" +
                 (base_calls if head_calls is None else head_calls)},
        "changed": ["a.ts", "b.ts"], "gaps": [],
        "base_sha": "base", "head_sha": "head",
    }
    return json.loads(subprocess.check_output(
        ["node", str(ENGINE)], input=json.dumps(payload).encode(), timeout=30))


class CallsiteMatchingTests(unittest.TestCase):
    def test_unrelated_existing_error_does_not_hide_new_error(self):
        report = analyze("string", "number", "f(true);\nf('x');")
        findings = report["findings"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["path"], "b.ts")
        self.assertEqual(findings[0]["line"], 3)
        self.assertEqual(findings[0]["call"], "f('x')")

    def test_changed_expression_is_not_claimed_as_unchanged(self):
        report = analyze("string", "number", "f('x');", "f('y');")
        self.assertEqual(report["findings"], [])
        self.assertTrue(report["incomplete"])

    def test_duplicate_expressions_are_ambiguous(self):
        report = analyze("string", "number", "f('x');\nf('x');")
        self.assertEqual(report["findings"], [])
        self.assertTrue(report["incomplete"])

    def test_unique_unchanged_expression_survives_line_shift(self):
        report = analyze("string", "number", "f('x');", "\n\nf('x');")
        self.assertEqual(len(report["findings"]), 1)
        self.assertEqual(report["findings"][0]["line"], 4)


if __name__ == "__main__":
    unittest.main()
