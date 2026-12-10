import os
import tempfile
import subprocess
import unittest
from unittest.mock import patch

import review
import symbol_core


class SecurityLimits(unittest.TestCase):
    def test_oversized_blob_rejected_before_read(self):
        def git(repo, *args):
            if args[0] == 'diff':
                return b''
            if args[0] == 'ls-tree':
                return b'100644 blob abc 2000001\tlarge.ts\0'
            self.fail('Oversized blob must not be read')
        with patch.object(symbol_core, 'git', side_effect=git):
            with self.assertRaises(symbol_core.AnalysisLimitExceeded):
                symbol_core.analyze_core('.', 'base', 'head')

    def test_symlink_not_read(self):
        def git(repo, *args):
            if args[0] == 'diff':
                return b''
            if args[0] == 'ls-tree':
                return b'120000 blob abc 12\tlink.ts\0'
            self.fail('Symlink must not be read')
        with patch.object(symbol_core, 'git', side_effect=git):
            with patch.object(symbol_core.subprocess, 'check_output', return_value=b'{}') as node:
                symbol_core.analyze_core('.', 'base', 'head')
                import json
                payload = json.loads(node.call_args.kwargs['input'])
                self.assertEqual(payload['base'], {})
                self.assertEqual(payload['head'], {})

    @unittest.skipUnless(os.name == 'posix', 'Hosted POSIX runtime')
    def test_git_output_deadline_and_byte_limit(self):
        with tempfile.TemporaryDirectory() as repo:
            subprocess.run(['git', 'init', '-q', repo], check=True)
            with patch.object(review, 'MAX_GIT_OUTPUT', 1):
                with self.assertRaises(review.AnalysisLimitExceeded):
                    review.git(repo, 'rev-parse', '--git-dir')
            with patch.object(review, 'GIT_TIMEOUT', 0):
                with self.assertRaises(subprocess.TimeoutExpired):
                    review.git(repo, 'rev-parse', '--git-dir')
            self.assertEqual(review.git(repo, 'rev-parse', '--git-dir'), b'.git\n')


if __name__ == '__main__':
    unittest.main()
