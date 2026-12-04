import tempfile, unittest, subprocess
from pathlib import Path
from outcomes import measure,sites
class OutcomeTests(unittest.TestCase):
    def test_followup(self):
        with tempfile.TemporaryDirectory() as d:
            def g(*a):return subprocess.check_output(['git','-C',d,*a]).decode().strip()
            g('init','-q');g('config','user.email','test@example.com');g('config','user.name','Test')
            p=Path(d,'caller.py');p.write_text('a()\nb()\nc()\n');g('add','.');g('commit','-qm','first');old=g('rev-parse','HEAD')
            p.write_text('a()\nb(1)\nc()\n');g('commit','-qam','edit');head=g('rev-parse','HEAD')
            previous=dict(head=old,sites=[dict(path='caller.py',line=2),dict(path='caller.py',line=3)])
            self.assertEqual(measure(d,previous,head),[previous['sites'][0]])
            self.assertEqual(measure(d,previous,old),[])
