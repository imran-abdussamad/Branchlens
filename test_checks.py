import unittest
from unittest.mock import patch
import github


class CheckConclusions(unittest.TestCase):
    def test_pass_neutral_and_partial_coverage(self):
        report=dict(summary='Reviewed files',findings=[],tests=[],unresolved=[],skipped=[],analyzed_paths=['app.ts'])
        for change,expected in [({},'success'),({'findings':[{'rule':'Review'}]},'neutral'),({'skipped':['other.py']},'neutral'),({'unresolved':['runtime call']},'neutral'),({'analyzed_paths':[]},'neutral')]:
            with self.subTest(change=change),patch.object(github,'api') as api:
                github.report_check('team/project',12,'token',dict(report,**change),'https://review.example/report/1')
                path,token,body,method=api.call_args.args
                self.assertEqual((path,method,body['status'],body['conclusion']),('/repos/team/project/check-runs/12','PATCH','completed',expected))
