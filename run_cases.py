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
def run(case,profile=new,tag='',ui=False,limit=700):
    test,*args=case.split()
    label=test+tag
    print('PROFILE',label,next(v for v,p in profiles.items() if p==profile),flush=True)
    print('RUN',label,flush=True)
    cmd=[blender]
    if not ui:cmd+=['-b']
    if win:cmd+=['--gpu-backend','opengl']
    if ui:cmd+=['--enable-event-simulate','--window-geometry','30','30','1200','850']
    cmd+=['--offline-mode','--python-exit-code','1']
    if tag=='-guards':cmd+=['-P','tests/focus_cache_guards.py']
    if tag=='-history':cmd+=['-P','tests/focus_history_ui.py']
    if 'switch' in tag:cmd+=['-P','tests/switch_probe.py']
    if 'probe' in tag: cmd+=['-P','tests/context_probe.py']
    cmd+=['-P','tests/'+test+'.py']
    if args:cmd+=['--',*args]
    marker=out/(label+'.json')
    if ui and test not in ('retouch_mask_ui','retouch_status_ui'):cmd+=['--',str(marker.resolve())]+((['--pan-grain','--hold-full'] if tag=='-cache' else ['--pinned-follow'] if tag=='-follow' else ['--pinned-large'] if tag.startswith('-large') else ['--pinned-sequence'] if tag=='-sequence' else ['--pinned-reuse'] if tag.startswith('-reuse') else ['--pinned-rapid'] if tag=='-burst' else ['--pinned-paint'] if tag in ('-guards','-history') or 'paint' in tag else ['--pinned'] if 'pinned' in tag else ['--browse'] if tag in ('-browse','-oldbrowse') else ['--detail','--early-zoom'] if tag=='-early' else ['--rapid-switch'] if tag=='-rapid' else (['--pan-grain','--trace-pan'] if tag.startswith(('-trace','-oldtrace')) else ['--pan-grain'] if tag.startswith(('-pan','-previouspan','-grainjpeg')) else ['--grain-reference'] if tag=='-grain' else ['--detail'])) if test=='adaptive_preview_ui' else [])
    if test=='adaptive_preview_ui' and tag.startswith(('-trace','-oldtrace','-pan','-previouspan')):cmd+=['--raw-dng']
    f=out/(label+'.log')
    env=dict(os.environ,BLENDER_USER_RESOURCES=profile)
    assert not any(k in env for k in ['SPEKTRAFILM_SCRATCH_STORAGE','SPEKTRAFILM_PASS_TIMING'])
    start=time.monotonic()
    with f.open('wb') as log:
        try:
            code=subprocess.run(cmd,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=limit).returncode
        except subprocess.TimeoutExpired:
            code=-1

    text=f.read_text(errors='replace')
    if ui and test in ('retouch_mask_ui','retouch_status_ui'):
        if test.upper()+'_PASS' not in text:code=-2
    elif ui and not marker.is_file():code=-2
    if test=='jpeg_workflow_render' and 'JPEG_WORKFLOW_RESULT' not in text:code=-3
    if ui and ('Traceback (most recent call last)' in text or 'Error in bpy.app.handlers' in text):code=-4
    print('CONTEXT_WARNINGS',label,text.count('Python context internal state bug'),flush=True)
    if 'Python context internal state bug' in text:
        lines=text.splitlines()
        k=next(n for n,line in enumerate(lines) if 'Python context internal state bug' in line)
        print('FIRST_WARNING',label,lines[max(0,k-6):k+1],flush=True)
    if profile==new and 'Python context internal state bug' in text:code=-5
    if ui and 'probe' in tag and profile==new and 'worker Python calls 0, distinct functions 0' not in text:code=-6
    if code:
        failures.append(label)
        print(text[-4400:],flush=True)
    else:
        for line in text.splitlines():
            if line.startswith(('GRAIN_CHECK','CONTEXT_PROBE','pinned ','PREVIEW_PREFETCH','PREVIEW_EARLY','PREVIEW_RAW','PREVIEW_DEVICE','PREVIEW_MASK','PAN_WORKER','PINNED_PAINT','LARGE_','SEQUENCE','PINNED_REUSE','PINNED_RAPID','FOCUS_HISTORY','SWITCH_PROBE','WINDOW_READ','PAN_TRACE','PAN_PAINT','PAN_GRAIN','first fit','browse ','zoom ','fit again','switch ','1:1 ','PASS','MIXED_BATCH_ITEM','PAIRED_ITEM','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(line[:30000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

    return text

candidate,ref='1.5.1-beta.2','1.5.0'
previous=str(Path(new).with_name('profile-'+ref))
profiles={candidate:new,ref:previous}
Path(previous).mkdir(exist_ok=True)
subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path('release.zip').resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)

def pair(kind,index,count=1,reverse=False,width=4242):
    order=[candidate,ref] if reverse else [ref,candidate]
    if kind=='cold' and suite=='triple':
        from itertools import permutations
        order=list(permutations((ref,first,candidate)))[index%6]
    frames=[]
    for ver in order:
        source='--raw-dng' if kind=='dng' else '--icc'
        settings='--sequence' if kind=='chart' else '--portraits'
        tag=f'-{kind}-{index}-{ver}'
        text=run(f'jpeg_workflow_render --installed --width {width} --repeat {count} {source} {settings} --verify-float --resources --trace-setup --check-cleanup',profiles[ver],tag,limit=1800)
        row=json.loads(next(l for l in text.splitlines() if l.startswith('JPEG_WORKFLOW_RESULT ')).split(' ',1)[1])
        assert row['version']==ver and row['raw_dng']==(kind=='dng') and row['portraits']==(kind!='chart')
        assert row['width']==width and row['height']==round(width*2/3) and len(row['runs'])==count
        for f in row['runs']:
            assert f['memory_result'] and f['scratch_exr']==0
            if kind!='chart':assert not f['empty_mask_skipped']
            if not win:
                assert f['loaded_after']==0 and f['metal_mode'] in (0,1,2)
                if ver==candidate:
                    assert f['metal_command_ms']>0
        frames.append(row['runs'])
    for key in (['film_sha256','sha256'] if kind=='chart' else ['mask_sha256','film_sha256','sha256']):
        a,b=([f[key] for f in sample] for sample in frames[:2])
        if len(frames)==3:assert a==[f[key] for f in frames[2]],key
        assert a==b and all(len(h)==64 for h in a),(key,a,b)
    print('PARITY',kind,index,count,'PASSED',flush=True)

def granular():
    hashes=[]
    for ver in [ref,candidate]:
        text=run('metal_grain_parity',profiles[ver],'-'+ver)
        hashes.append(json.loads(next(l for l in text.splitlines() if l.startswith('GRAIN_CHECK ')).split(' ',1)[1]))
    assert len(hashes[0])==12 and hashes[0]==hashes[1],hashes
    print('GRAIN_PARITY PASS',len(hashes[0]),flush=True)
if suite in ('core','mac','sequoia'):
    for test in ['native_install_smoke --require-gpu','native_preview','native_scene_pipeline --installed --real-film','photo_workflow --installed --real-film','portrait_mask_export --installed','film_exchange','film_tile --installed --real-film','film_interactive --real-film','low_memory_export --real-film','export_buffer_cleanup','stack_signature','preview_guard','adaptive_preview_decode --installed']:
        run(test)
if suite in ('win530','win531','mac','sequoia'):
    for ver in [ref,candidate]:
        run('viewer_keep_focus_ui',profiles[ver],'-probe-'+ver,ui=True)
    for i in range(4 if win else 1):
        run('adaptive_preview_ui',new,'-reuse'+str(i),ui=True)
    for tag in ['-pan','-burst','-guards','-history']:
        run('adaptive_preview_ui',new,tag,ui=True)
    run('preview_crash_stress',new,'-probe-stress',ui=True)
    if not win:
        run('adaptive_preview_ui',new,'-large',ui=True)
if suite in ('compare','sequoia','grain'):
    granular()
if suite in ('sequoia','compare'):
    for i,kind in enumerate(['portrait','dng','chart']):
        pair(kind,0,3,bool(i%2))
if suite in ('portrait','dng','chart'):
    for i in range(2): pair(suite,i,2,bool(i))
if suite in ('repeat','repeat2'):
    for i in range(12):pair('cold',i,1,(i%4 in (1,2)) != (suite=='repeat2'))
if suite=='triple':
    first='1.5.1-beta.1'
    sha=hashlib.sha256(Path('first.zip').read_bytes()).hexdigest()
    assert sha==json.loads(Path('candidate1.json').read_text())[0]
    print('CHECKED first.zip',sha,flush=True)
    profiles[first]=str(Path(new).with_name('profile-'+first))
    Path(profiles[first]).mkdir(exist_ok=True)
    subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path('first.zip').resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=profiles[first]),check=True)
    for i in range(12):pair('cold',i)
    for i,kind in enumerate(['portrait','dng','chart']):pair(kind,0,3,bool(i%2))
    granular()
    run('viewer_keep_focus_ui',new,'-probe-'+candidate,ui=True)
    run('adaptive_preview_ui',new,'-pan',ui=True)
    run('preview_crash_stress',new,'-probe-stress',ui=True)
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
