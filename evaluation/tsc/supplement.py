"""Optional sensitivity check only. Never modify frozen installs, labels or scores."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from disk import SAMPLE, WORK, sandbox

# The sampled manifests omit this import. This version is a hypothetical input.
PACKAGE = dict(version='1.3.1',
               resolved='https://registry.npmjs.org/printj/-/printj-1.3.1.tgz',
               integrity='sha512-GA3TdL8szPK4AQ2YnOe/b+Y1jUFwmmGMMK/qbY7VcE3Z7FU8JstbKiKRzO6CIiAKPhTO8m01NoQ0V5f3jc4OGg==')


def install():
    destination = WORK/'supplement'
    destination.mkdir(exist_ok=True)
    metadata = dict(dependencies={'printj':PACKAGE['version']})
    (destination/'package.json').write_text(json.dumps(metadata))
    lock = dict(lockfileVersion=3, packages={'':metadata,'node_modules/printj':PACKAGE})
    (destination/'package-lock.json').write_text(json.dumps(lock))
    subprocess.run(sandbox(['--bind',str(destination),'/work','--chdir','/work',
                            'npm','ci','--ignore-scripts','--no-audit','--no-fund'],True),
                   check=True, timeout=120, stdout=subprocess.DEVNULL)
    return destination/'node_modules/printj'


if __name__ == '__main__':
    from scan import prepare_types, ROOT
    import sys
    sys.path.insert(0,str(ROOT))
    from symbol_core import analyze_core
    prepare_types()
    package = install()
    cases = [c for c in SAMPLE if c['repo']=='pool/consola']
    result = []
    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        os.environ.pop('BRANCHLENS_DEPENDENCY_ROOT',None)
        os.environ['BRANCHLENS_TYPES_BY_REVISION'] = temp
        for sha in {case[k] for case in cases for k in ('base','head')}:
            root = Path(temp)/sha
            shutil.copytree(WORK/'types'/sha,root,copy_function=os.link)
            target = root/'node_modules/printj'
            target.mkdir()
            for file in package.rglob('*'):
                if file.is_file() and not file.is_symlink() and (file.name=='package.json' or file.name.endswith('.d.ts')):
                    dest = target/file.relative_to(package)
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    os.link(file,dest)
        for case in cases:
            report = analyze_core(Path(case['repo']).resolve(),case['base'],case['head'])
            result.append(dict(pr=case['pr'],gaps=report['analysis_gaps'],findings=report['findings']))
    print(json.dumps(result,indent=2))
