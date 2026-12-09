import json
import os
import subprocess
import unittest
from unittest.mock import patch
from analysis_process import analysis_environment, node_command


class AnalysisProcessTests(unittest.TestCase):
    def test_secrets_and_node_options_not_inherited(self):
        with patch.dict(os.environ, {'GITHUB_CLIENT_SECRET': 'secret',
                                     'BRANCHLENS_SESSION_KEY': 'secret',
                                     'NODE_OPTIONS': '--require malicious.js'}):
            env = analysis_environment()
            for key in ('GITHUB_CLIENT_SECRET', 'BRANCHLENS_SESSION_KEY', 'NODE_OPTIONS'):
                self.assertNotIn(key, env)

    def test_unknown_adapter(self):
        with self.assertRaises(ValueError):
            node_command('unknown.cjs')

    def test_restricted_compiler_runs(self):
        payload = dict(base={'a.ts': 'export function f() {}'},
                       head={'a.ts': 'export function f() {}'},
                       changed=[], gaps=[], base_sha='base', head_sha='head')
        result = subprocess.check_output(node_command('symbol_core.cjs'),
                                         input=json.dumps(payload).encode(),
                                         env=analysis_environment(), timeout=120)
        self.assertEqual(json.loads(result)['findings'], [])


if __name__ == '__main__':
    unittest.main()
