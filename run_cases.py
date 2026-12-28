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
    if ui and test not in ('retouch_mask_ui','retouch_status_ui'):cmd+=['--',str(marker.resolve())]+((['--pan-grain','--hold-full'] if tag=='-cache' else ['--pinned-follow'] if tag=='-follow' else ['--pinned-large'] if tag.startswith('-large') else ['--pinned-sequence'] if tag=='-sequence' else ['--pinned-reuse'] if tag=='-reuse' else ['--pinned-rapid'] if tag=='-burst' else ['--pinned-paint'] if tag in ('-guards','-history') or 'paint' in tag else ['--pinned'] if 'pinned' in tag else ['--browse'] if tag in ('-browse','-oldbrowse') else ['--detail','--early-zoom'] if tag=='-early' else ['--rapid-switch'] if tag=='-rapid' else (['--pan-grain','--trace-pan'] if tag.startswith(('-trace','-oldtrace')) else ['--pan-grain'] if tag.startswith(('-pan','-previouspan','-grainjpeg')) else ['--grain-reference'] if tag=='-grain' else ['--detail'])) if test=='adaptive_preview_ui' else [])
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
    if code:
        failures.append(label)
        print(text[-4400:],flush=True)
    else:
        for line in text.splitlines():
            if line.startswith(('CONTEXT_PROBE','pinned ','PREVIEW_PREFETCH','PREVIEW_EARLY','PREVIEW_RAW','PREVIEW_DEVICE','PREVIEW_MASK','PAN_WORKER','PINNED_PAINT','LARGE_','SEQUENCE','PINNED_REUSE','PINNED_RAPID','FOCUS_HISTORY','SWITCH_PROBE','WINDOW_READ','PAN_TRACE','PAN_PAINT','PAN_GRAIN','first fit','browse ','zoom ','fit again','switch ','1:1 ','PASS','MIXED_BATCH_ITEM','PAIRED_ITEM','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(line[:30000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

candidate,ref='1.5.0','1.5.0-beta.24'
profiles={candidate:new}
if suite in ('core','mac'):
    for case in ('native_install_smoke --require-gpu','adjust_effect_cards --installed','raw_highlights','smart_exposure','sony_arw6_synthetic --installed','raster_pixels --installed','transform --installed','auto_level --installed','retouch --installed','retouch_ai --installed','portrait_mask_export --installed','photo_workflow --installed --real-film','native_scene_pipeline --installed --real-film','film_exchange','film_tile --installed --real-film','film_interactive --real-film','low_memory_export --real-film','export_buffer_cleanup','batch_export_stress','focus_cache_limits','stack_signature','staged_detail','viewport_queue','adaptive_preview_decode --installed','preview_guard'):
        run(case)
if suite in ('ui','mac'):
    run('new_photo_editor',ui=True)
    run('focus_zoom_ui',ui=True)
    run('viewer_keep_focus_ui',new,'-probe',ui=True)
    for tag in ('-pan','-guards','-history','-reuse','-burst'):
        run('adaptive_preview_ui',new,tag,ui=True,limit=700)
    run('preview_crash_stress',new,'-stress',ui=True,limit=700)
    if not win:
        run('adaptive_preview_ui',new,'-large',ui=True,limit=650)
if suite in ('portrait','dng','mac'):
    previous=str(Path(new).with_name('profile-'+ref))
    Path(previous).mkdir(exist_ok=True)
    subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path('release.zip').resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)
    profiles[ref]=previous
    for kind in (['portrait','dng'] if not win else [suite]):
        captures=[]
        for version in (candidate,ref):
            source='--icc' if kind=='portrait' else '--raw-dng'
            tag='-'+kind+'-'+version
            run('jpeg_workflow_render --installed --width 4242 --repeat 2 '+source+' --portraits --verify-float --resources --check-cleanup',profiles[version],tag,limit=1500)
            log=(out/('jpeg_workflow_render'+tag+'.log')).read_text(errors='replace')
            record=json.loads(next(l for l in log.splitlines() if l.startswith('JPEG_WORKFLOW_RESULT ')).split(' ',1)[1])
            assert record['version']==version and record['raw_dng']==(kind=='dng') and record['portraits']
            assert record['width']==4242 and record['height']==2828 and len(record['runs'])==2
            for f in record['runs']:
                assert f['memory_result'] and not f['empty_mask_skipped'] and f['scratch_exr']==0
                if not win:assert f['loaded_after']==0
            captures.append(record['runs'])
        for k in ('mask_sha256','film_sha256','sha256'):
            values=[[f[k] for f in frames] for frames in captures]
            assert values[0]==values[1] and len(set(values[0]))==2 and all(len(x)==64 for x in values[0])
            print('PARITY',kind,k,values[0],flush=True)
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
