import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_core_projects import run
import test_core_regressions as fixtures


class Resolution(unittest.TestCase):
    def test_es5_default_library(self):
        files = {'tsconfig.json': '{}', 'a.ts': 'const nameLength = "abc".length;'}
        report = run(files, files)
        self.assertFalse(report['analysis_gaps'], report)

    def test_inherited_method_lost_with_base_replacement(self):
        source = """class Prior { on() {} }
class Next {}
class Child extends Prior {
    start() { this.on(); }
}"""
        report = run({'a.ts': source}, {'a.ts': source.replace('extends Prior', 'extends Next')})
        self.assertEqual([(f['line'], f['rule']) for f in report['findings']],
                         [(4, 'Removed symbol reference')])

    def test_inherited_property_read(self):
        source = "class Old { value = 1 }\nclass Next {}\nclass C extends Old { x = this.value; }"
        result = run({'a.ts': source}, {'a.ts': source.replace('extends Old', 'extends Next')})
        self.assertEqual([f['symbol'] for f in result['findings']], ['value'])

    def test_ambiguous_repeat_remains_incomplete(self):
        source = 'class Old { on() {} }\nclass C extends Old { start(){ this.on(); this.on(); } }'
        result = run({'a.ts': source}, {'a.ts': source.replace('extends Old', '')})
        self.assertFalse(result['findings'])
        self.assertTrue(result['incomplete'])

    def test_unresolved_or_changed_receiver_is_not_evidence(self):
        for old in ['class A {}', 'class A { on() {} }']:
            base = {'a.ts': old + '\nconst obj = new A(); obj.on();'}
            head = {'a.ts': 'class A {}\nconst other = new A(); other.on();'}
            self.assertFalse(run(base, head)['findings'])

    def test_package_config_and_inherited_declaration(self):
        fixture = fixtures.CoreRegressions()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / 'node_modules' / 'parent'
            package.mkdir(parents=True)
            (package / 'tsconfig.json').write_text('{"compilerOptions":{"target":"ES2022","moduleResolution":"node"}}')
            (package / 'index.d.ts').write_text('export class Old { off(): void; }')
            source = "import {Old} from 'parent';\nclass Child extends Old {\n stop(){ this.off(); }\n}"
            with patch.dict(os.environ, BRANCHLENS_DEPENDENCY_ROOT=tmp):
                report = fixture.review({'tsconfig.json': '{"extends":"parent/tsconfig.json"}',
                                         'a.ts': source},
                                        {'a.ts': source.replace('extends Old', 'extends EventTarget')})
            self.assertFalse(any('tsconfig' in gap for gap in report['analysis_gaps']), report)
            self.assertEqual([f['line'] for f in report['findings']], [3], report)
