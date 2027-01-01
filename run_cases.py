import hashlib, json, os, platform, subprocess, sys, time
from pathlib import Path
blender=sys.argv[1]
win=sys.platform=='win32'
out=Path('results')
out.mkdir(exist_ok=True)
new=os.environ['BLENDER_USER_RESOURCES']
suite=os.environ['SUITE']
failures=[]
print('PLATFORM',platform.platform(),platform.machine(),suite,flush=True)
for filename,metadata in [('installer.zip','candidate.json'),('release.zip','release.json')]:
    sha=hashlib.sha256(Path(filename).read_bytes()).hexdigest()
    assert sha==json.loads(Path(metadata).read_text())[0]
    print('CHECKED',filename,sha,flush=True)

import re
def case(name,**env):
    run=subprocess.run([blender,'-b','--offline-mode','--python-exit-code','1','-P','tests/'+name+'.py'],env=dict(os.environ,**env),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=600)
    print(run.stdout,flush=True)
    run.check_returncode()
    return run.stdout
a,b=[case('metal_grain_parity',SPEKTRAFILM_THREADGROUP=shape) for shape in ('auto','32x8')]
assert re.search('GRAIN_CHECK .*',a)[0]==re.search('GRAIN_CHECK .*',b)[0]
assert 'PASS Metal threadgroup parity' in case('metal_preview_groups')
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'])
