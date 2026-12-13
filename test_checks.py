import unittest
from unittest.mock import patch
import github


class CheckConclusions(unittest.TestCase):
    def test_recompute_from_core_only(self):
        core = dict(findings=[], analysis_gaps=[], incomplete=False, decision='no_detected_breakage')
        finding = dict(rule='Removed symbol reference', path='caller.ts', line=2, message='Missing member')
        for change, expected in [({}, 'success'), ({'findings':[finding]}, 'failure'),
                                 ({'analysis_gaps':['limit']}, 'neutral'), ({'incomplete':True}, 'neutral')]:
            report = dict(caller_review=dict(core, **change), summary='Legacy summary',
                          risk_gate=dict(conclusion='success'), findings=[dict(rule='Public interface')])
            with self.subTest(change=change), patch.object(github, 'api') as api:
                github.report_check('team/project',12,'token',report,'https://review.example/report/1',
                                    {'risk_gate': {'mode':'enforce'}})
                path,token,body,method=api.call_args.args
                self.assertEqual((path,method,body['status'],body['conclusion']),
                                 ('/repos/team/project/check-runs/12','PATCH','completed',expected))
                self.assertNotIn('Legacy', body['output']['summary'])
                if expected == 'failure':
                    self.assertIn('caller.ts:2', body['output']['summary'])
