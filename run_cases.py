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
for filename,metadata in [('installer.zip','candidate.json'),('beta.zip','beta.json')]:
    sha=hashlib.sha256(Path(filename).read_bytes()).hexdigest()
    assert sha==json.loads(Path(metadata).read_text())[0]
    print('CHECKED',filename,sha,flush=True)
def run(case,profile=new,tag='',ui=False,limit=700):
    test,*args=case.split()
    label=test+tag
    print('RUN',label,flush=True)
    cmd=[blender]
    if not ui:cmd+=['-b']
    if win:cmd+=['--gpu-backend','opengl']
    if ui:cmd+=['--enable-event-simulate','--window-geometry','30','30','1200','850']
    cmd+=['--offline-mode','--python-exit-code','1','-P','tests/'+test+'.py']
    if args:cmd+=['--',*args]
    marker=out/(label+'.json')
    if ui:cmd+=['--',str(marker.resolve())]
    f=out/(label+'.log')
    start=time.monotonic()
    with f.open('wb') as log:
        try:
            code=subprocess.run(cmd,env=dict(os.environ,BLENDER_USER_RESOURCES=profile),stdout=log,stderr=subprocess.STDOUT,timeout=limit).returncode
        except subprocess.TimeoutExpired:
            code=-1
    if ui and not marker.is_file():code=-2
    text=f.read_text(errors='replace')
    if test=='jpeg_workflow_render' and 'JPEG_WORKFLOW_RESULT' not in text:code=-3
    if code:
        failures.append(label)
        print(text[-4400:],flush=True)
    else:
        for line in text.splitlines():
            if line.startswith(('PASS','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(line[:3000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

previous=str(Path(new).with_name('release140'))
Path(previous).mkdir(exist_ok=True)
subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path('beta.zip').resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)
if suite=='quality':
    import zipfile
    ref=Path('reference')
    with zipfile.ZipFile('beta.zip') as archive:
        for name in archive.namelist():
            if name.startswith('vendor/spektrafilm/'):
                archive.extract(name,ref)
    cases=['native_install_smoke --require-gpu','film_export_session --reference reference/vendor/spektrafilm --exact',
           'film_exchange','photo_workflow --installed --real-film',
           'film_interactive --real-film','low_memory_export --real-film','export_buffer_cleanup',
           'native_scene_pipeline --installed --real-film','film_worker_render --installed','preview_guard',
           'spektrafilm_processing --installed --pixels','spektrafilm_added_calibration --pixels',
           'batch_export_stress']
    for label,profile in [('140',previous),('141',new)]:
        run('film_grain_layout --pixels --hashes results/grain-'+label+'.json',profile,'-'+label)
    for case in cases:run(case)
    if not failures:
        hashes=[json.loads((out/('grain-'+label+'.json')).read_text()) for label in ('140','141')]
        mismatch=[k for k,v in hashes[0].items() if hashes[1].get(k)!=v]
        print('GRAIN_PARITY',len(hashes[0]),'mismatches',mismatch,flush=True)
        if mismatch or len(hashes[0])!=64:failures.append('grain float parity')
    if not win:run('preview_crash_stress',ui=True,limit=690)
else:
    reference=('140',previous)
    candidate=('141',new)
    if suite=='repeat':
        order=[reference,candidate,candidate,reference]
        width='4242 --icc'
        repeat=4
    elif suite=='focus':
        order=[reference,candidate,candidate,reference]
        width='3072'
        repeat=2 if win else 3
    else:
        order=[candidate,reference] if win else [candidate,reference,reference,candidate]
        width='4242 --icc'
        repeat=2
    captures=[]
    for i,(version,profile) in enumerate(order):
        tag=f'-{version}-{i}'
        run(f'jpeg_workflow_render --installed --width {width} --repeat {repeat} --verify-float',profile,tag,limit=1250)
        lines=(out/('jpeg_workflow_render'+tag+'.log')).read_text(errors='replace').splitlines()
        for line in lines:
            if line.startswith('JPEG_WORKFLOW_RESULT '):
                record=json.loads(line.split(' ',1)[1])
                assert record['version']==('1.4.0' if version=='140' else '1.4.1-beta.1')
                captures+=record['runs']
    assert len(captures)==len(order)*repeat
    for key in ['film_sha256','sha256']:
        hashes=sorted({r[key] for r in captures})
        print('PARITY',key,len(captures),hashes,flush=True)
        if len(hashes)!=1:failures.append('mismatch '+key)
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
