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

    def test_git_timeout(self):
        with patch.object(review.subprocess, 'check_output', return_value=b'') as run:
            review.git('.', 'status')
            self.assertEqual(run.call_args.kwargs['timeout'], 60)
            self.assertEqual(run.call_args.kwargs['stdin'], subprocess.DEVNULL)


if __name__ == '__main__':
    unittest.main()
