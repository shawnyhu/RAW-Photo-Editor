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

profiles={'1.5.0-beta.24':new}
for version,archive in [('1.5.0-beta.21','release.zip')]:
    previous=str(Path(new).with_name('profile-'+version))
    Path(previous).mkdir(exist_ok=True)
    subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path(archive).resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)
    profiles[version]=previous
if suite in ('focus','ui'):
    for case in ('native_preview','focus_cache_limits','portrait_mask_export --installed','stack_signature','film_exchange','staged_detail','adaptive_preview_decode --installed'):
        run(case)
    run('viewer_keep_focus_ui',new,'-probe',ui=True)
    for tag in ('-reuse','-burst','-guards','-history','-follow'):
        run('adaptive_preview_ui',new,tag,ui=True,limit=850)
if suite=='ui':
    run('adaptive_preview_ui',new,'-large',ui=True,limit=2350)
if suite in ('pan','ui','reverse'):
    ref=profiles['1.5.0-beta.21']
    for i,profile in enumerate([new,ref,ref,new] if suite=='reverse' else [ref,new,new,ref,new,ref,ref,new] if suite=='ui' else [ref,new,new,ref]):
        tag=('-previouspan' if profile==ref else '-pan')+str(i)
        run('adaptive_preview_ui',profile,tag,ui=True,limit=900)
    if suite in ('ui','reverse'):
        run('adaptive_preview_ui',ref,'-oldtrace',ui=True,limit=900)
        run('adaptive_preview_ui',new,'-trace',ui=True,limit=900)
    if suite!='reverse':
        run('focus_zoom_ui',new,ui=True,limit=240)
        run('adaptive_preview_ui',new,'-pinned',ui=True,limit=700)
        for case in ('film_tile --installed --real-film','viewport_queue','adaptive_preview --installed','preview_guard','film_interactive --real-film','photo_workflow --installed --real-film','native_install_smoke --require-gpu'):
            run(case)
        run('adaptive_preview_ui',new,'-early',ui=True,limit=900)
        run('adaptive_preview_ui',new,'-rapid',ui=True,limit=520)
        run('preview_crash_stress',new,'-stress',ui=True,limit=680)
        run('adaptive_preview_ui',new,'-cache',ui=True,limit=900)
if suite in ('jpeg','ui'):
    for i,profile in enumerate([profiles['1.5.0-beta.21'],new]):
        run('adaptive_preview_ui',profile,'-grainjpeg'+str(i),ui=True,limit=900)
for suite in (['normal','portrait','repeatportrait','dng'] if suite=='ui' else ['portrait','repeatportrait'] if suite=='portrait' else [suite] if suite in ('normal','dng') else []):
    candidate,ref='1.5.0-beta.24','1.5.0-beta.21'
    order=[candidate,ref] if suite in ('large33','portrait','reverse24') else [ref,candidate]
    suite_tag=suite
    if suite in ('repeatportrait','dng'):suite='portrait'

    width={'normal':4242,'portrait':4242,'large24':6000,'large33':7008}[suite]
    repeat={'normal':2,'portrait':2,'large24':2 if win else 7,'large33':4}[suite]
    flags=' --portraits' if suite=='portrait' else (' --sequence' if width>=6000 else '')
    source='--raw-dng' if suite_tag=='dng' else '--icc'
    captures=[]
    for i,version in enumerate(order):
        tag=f'-{suite_tag}-{i}'
        run(f'jpeg_workflow_render --installed --width {width} --repeat {repeat} {source} --verify-float --resources --check-cleanup'+flags,profiles[version],tag,limit=3600)
        lines=(out/('jpeg_workflow_render'+tag+'.log')).read_text(errors='replace').splitlines()
        for line in lines:
            if line.startswith('JPEG_WORKFLOW_RESULT '):
                record=json.loads(line.split(' ',1)[1])
                assert record['version']==version and record['width']==width
                captures.append(record['runs'])
    assert len(captures)==len(order) and all(len(c)==repeat for c in captures)
    for k in ['film_sha256','sha256']+(['mask_sha256'] if suite=='portrait' else []):
        groups=[sorted({b[i][k] for b in captures}) for i in range(repeat)]
        print('PARITY',k,groups,flush=True)
        if any(len(g)!=1 for g in groups) or len({g[0] for g in groups})!=(repeat if flags else 1):
            failures.append('mismatch '+k)
    for v,frames in zip(order,captures):
        if v!=candidate:continue
        print('PATHS',[(r.get('metal_mode'),r['memory_result'],r['empty_mask_skipped'],r['groups'],r['images']) for r in frames],flush=True)
        for r in frames:
            if not win:assert r['metal_mode'] in ((0,1) if suite=='portrait' else (0,)),r
            assert r['scratch_exr']==0 and (width>=6000 or r['memory_result'])
            if not win:
                assert r['scratch_allocated_bytes']>0 and r['loaded_after']==0,r
                assert (r['scratch_saved_bytes']>0)==bool(r['metal_mode']),r
            if suite=='portrait':assert not r['empty_mask_skipped']
if not win:
    order=[ref,candidate,candidate,ref,candidate,ref,ref,candidate]
    if platform.mac_ver()[0].startswith('26.'):
        order=order*2
    captured=[]
    for i,version in enumerate(order):
        tag=f'-portrait-cold{i}'
        run('jpeg_workflow_render --installed --width 4242 --repeat 1 --icc --verify-float --resources --check-cleanup --portraits --trace-setup',profiles[version],tag,limit=480)
        lines=(out/('jpeg_workflow_render'+tag+'.log')).read_text(errors='replace').splitlines()
        record=json.loads(next(l for l in lines if l.startswith('JPEG_WORKFLOW_RESULT ')).split(' ',1)[1])
        assert record['version']==version
        f=record['runs'][0]
        assert f['memory_result'] and not f['empty_mask_skipped'] and f['scratch_exr']==0 and f['loaded_after']==0
        assert 0<=f['film_setup_wait_s']<=f['film_seconds'] and f['metal_mode'] in (0,1)
        assert (f['scratch_saved_bytes']>0)==bool(f['metal_mode'])
        captured.append(f)
    for key in ('film_sha256','sha256','mask_sha256'):
        assert len({r[key] for r in captured})==1
if not win and platform.mac_ver()[0].startswith('15.'):
    for i in range(1,4):
        run('adaptive_preview_ui',new,'-large'+str(i),ui=True,limit=560)
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',os.environ['SUITE'],os.environ['INSTALLER_SHA256'],flush=True)
