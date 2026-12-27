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
for filename,metadata in [('installer.zip','candidate.json'),('beta.zip','beta.json'),('release.zip','release.json')]:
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
            if line.startswith(('PASS','RESOURCES','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(('CONTROL '+line if tag.startswith('-control') else line)[:16000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

profiles={'1.4.1-beta.3':new}
for version,archive in [('1.4.0','release.zip'),('1.4.1-beta.1','beta.zip')]:
    previous=str(Path(new).with_name('profile-'+version))
    Path(previous).mkdir(exist_ok=True)
    subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path(archive).resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)
    profiles[version]=previous
if suite=='quality':
    cases=['native_install_smoke --require-gpu','film_bake_fast','film_exchange','retouch --installed','retouch_ai --installed',
           'retouch_mask --installed','photo_workflow --installed --real-film','transform --installed','auto_level --installed',
           'film_interactive --real-film','low_memory_export --real-film','export_buffer_cleanup',
           'native_scene_pipeline --installed --real-film','film_worker_render --installed','preview_guard',
           'spektrafilm_graph --installed','batch_export_stress','raster_pixels --installed']
    for case in cases:run(case)
    for version,profile in profiles.items():
        run('film_grain_layout --pixels --hashes results/grain-'+version+'.json',profile,'-'+version)
    if not failures:
        maps=[json.loads((out/('grain-'+label+'.json')).read_text()) for label in profiles]
        mismatch=[k for k,v in maps[0].items() if any(other.get(k)!=v for other in maps[1:])]
        print('GRAIN_PARITY',len(maps[0]),'mismatches',mismatch,flush=True)
        if mismatch or len(maps[0])!=64:failures.append('grain float parity')
    if not win:run('preview_crash_stress',ui=True,limit=690)
else:
    old,beta,candidate='1.4.0','1.4.1-beta.1','1.4.1-beta.3'
    first={'focus':[beta,candidate,old], 'large':[old,candidate,beta], 'portrait':[candidate,beta,old], 'sustained':[beta,candidate,old], 'xl':[beta,candidate,old]}[suite]
    order=first if win or suite in ('sustained','xl') else first+first[::-1]
    width='3072' if suite=='focus' else '4242 --icc'
    repeat=3 if win or suite=='portrait' else 4
    if suite=='sustained':repeat=12
    if suite=='xl':
        width='6000 --icc'
        repeat=3
    if suite=='xl':
        repeat=2 if win else 3
        if not win:
            run('jpeg_workflow_render --installed --width 6000 --icc --repeat 1 --verify-float --resources --check-cleanup',profiles[candidate],'-control-default')
            if failures:
                probe=(out/'jpeg_workflow_render-control-default.log').read_text(errors='replace')
                assert 'kIOGPUCommandBufferCallbackErrorOutOfMemory' in probe, probe[-1000:]
                print('CONTROL 24 MP default Metal OUT OF MEMORY',flush=True)
                failures.clear()
                os.environ.update(SPEKTRAFILM_PASS_TIMING='split',SPEKTRAFILM_SCRATCH_STORAGE='shared')
                print('METAL split shared',flush=True)
                run('jpeg_workflow_render --installed --width 4242 --icc --repeat 1 --verify-float --check-cleanup',profiles[candidate],'-control-ref')
                text=(out/'jpeg_workflow_render-control-ref.log').read_text(errors='replace')
                assert 'd9e5b58e3aa1636238b11f7109b1cb35a560f9c316341094767663cec38bab66' in text and '1a751ebdc480a33956d7bc11042717385d3765adf3d8c88d7e496f9bfe25b439' in text
                print('REFERENCE_MATCH 12 MP FP32 and JPEG',flush=True)
            else: print('METAL default',flush=True)
    flags=' --portraits' if suite=='portrait' else ''
    captures=[]
    for i,version in enumerate(order):
        tag=f'-{i}'
        check=' --check-cleanup' if version==candidate else ''
        run(f'jpeg_workflow_render --installed --width {width} --repeat {repeat} --verify-float --resources'+flags+check,profiles[version],tag,limit=1600)
        lines=(out/('jpeg_workflow_render'+tag+'.log')).read_text(errors='replace').splitlines()
        for line in lines:
            if line.startswith('JPEG_WORKFLOW_RESULT '):
                record=json.loads(line.split(' ',1)[1])
                assert record['version']==version
                captures.append(record['runs'])
    assert len(captures)==len(order)
    assert all(len(c)==repeat for c in captures)
    for k in ['film_sha256','sha256']+(['mask_sha256'] if flags else []):
        groups=[sorted({b[i][k] for b in captures}) for i in range(repeat)]
        print('PARITY',k,groups,flush=True)
        if any(len(g)!=1 for g in groups) or len({g[0] for g in groups})!=(repeat if flags else 1):
            failures.append('mismatch '+k)
    for version,records in zip(order,captures):
        if version==candidate:
            print('OPTIMIZED',[(r['empty_mask_skipped'],r['memory_result']) for r in records], flush=True)
            if any(r['empty_mask_skipped']==bool(flags) or r['memory_result']!=(suite!='xl') for r in records):
                failures.append('expected workflow path')
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
