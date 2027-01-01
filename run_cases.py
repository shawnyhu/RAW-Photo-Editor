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
    if tag=='-large':cmd+=['-P','tests/fit_large_ui.py']
    if tag in ('-look','-large'):cmd+=['-P','tests/fit_revisit_ui.py']
    if tag=='-guards':cmd+=['-P','tests/focus_cache_guards.py']
    if tag=='-history':cmd+=['-P','tests/focus_history_ui.py']
    if 'switch' in tag:cmd+=['-P','tests/switch_probe.py']
    if 'probe' in tag: cmd+=['-P','tests/context_probe.py']
    cmd+=['-P','tests/'+test+'.py']
    if args:cmd+=['--',*args]
    marker=out/(label+'.json')
    if ui and test not in ('retouch_mask_ui','retouch_status_ui'):cmd+=['--',str(marker.resolve())]+((['--pan-grain','--hold-full'] if tag=='-cache' else ['--pinned-follow'] if tag=='-follow' else ['--pinned-large'] if tag.startswith('-large') else ['--pinned-sequence'] if tag=='-sequence' else ['--pinned-reuse'] if tag.startswith('-reuse') else ['--pinned-rapid'] if tag=='-burst' else ['--pinned-paint'] if tag in ('-guards','-history') or 'paint' in tag else ['--pinned'] if 'pinned' in tag else ['--browse'] if tag in ('-browse','-oldbrowse') else ['--detail','--early-zoom'] if tag=='-early' else ['--rapid-switch'] if tag=='-rapid' else (['--pan-grain','--trace-pan'] if tag.startswith(('-trace','-oldtrace')) else ['--pan-grain'] if tag.startswith(('-pan','-previouspan','-grainjpeg')) else ['--grain-reference'] if tag=='-grain' else ['--detail'])) if test=='adaptive_preview_ui' else [])
    if test=='adaptive_preview_ui' and tag not in ('-burst','-guards','-history'):
        stages={'-light-old': ['--learn-scan', '--trace-gaps', '--trace-passive'], '-light-new': ['--learn-scan', '--trace-gaps', '--trace-passive'], '-light-new2': ['--learn-scan', '--trace-gaps', '--trace-passive'], '-light-old2': ['--learn-scan', '--trace-gaps', '--trace-passive'], '-trace-old': ['--learn-scan', '--trace-gaps'], '-trace-new': ['--learn-scan', '--trace-gaps'],'-key-old': ['--zoom-in-flight', '--region-switch'], '-key-new2': ['--zoom-in-flight', '--region-switch'], '-key-old2': ['--zoom-in-flight', '--region-switch'], '-key-old-dng': ['--zoom-in-flight', '--region-switch', '--raw-dng'], '-key-new-dng': ['--zoom-in-flight', '--region-switch', '--raw-dng'], '-region-fit': ['--zoom-in-flight', '--region-fit'],'-region-ref':['--six-stages'],'-region-ref-dng':['--six-stages','--raw-dng'],'-region':['--zoom-in-flight','--region-only'],'-region-dng':['--zoom-in-flight','--region-only','--raw-dng'],'-region-controls':['--zoom-in-flight','--region-controls'],'-region-key':['--zoom-in-flight','--region-switch'],'-learn':['--learn-scan'],'-learn-old':['--learn-scan'],'-zoom-old2':['--zoom-in-flight'],'-zoom-new2':['--zoom-in-flight'],'-live-old2':['--during-film'],'-live-new2':['--during-film'],'-zoom-old':['--zoom-in-flight'],'-zoom-new':['--zoom-in-flight'],'-live-old':['--during-film'],'-base_2':['--six-stages'],'-new_2':['--six-stages'],'-jpeg-reuse':['--reuse-edits'],'-raw-reuse':['--reuse-export','--raw-dng'],'-pan-check':['--pan-grain','--hold-full'],'-live':['--during-film'],'-large':['--large-fit'],'-base':['--six-stages'],'-look':['--auto-look'],'-new':['--six-stages'],'-nofilm':['--six-stages','--omit-film'],'-nograin':['--six-stages','--omit-grain'],'-edit':['--edit-look'],'-oldedit':['--edit-look'],'-dng':['--six-stages','--raw-dng']}
        stages.update({'-inspect-old-dng':['--reader-zoom','--raw-dng'], '-inspect-new-dng':['--reader-zoom','--raw-dng'], '-native-new-dng':['--six-stages','--raw-dng']})
        if tag.startswith('-movement-'):
            stages[tag]=['--reader-zoom','--measure-pan']
        if tag.startswith('-idle-'):
            stages[tag]=['--six-stages','--trace-gaps','--trace-passive']
        if tag.startswith('-guard-'):
            stages[tag]=['--six-stages','--native-large','--large-guard','--trace-gaps','--trace-passive','--trace-draw','--trace-stalls']
            if 'reserve' in suite:stages[tag].append('--large-reserve')
            if 'early' in suite: stages[tag].append('--during-read')
            if 'late' in suite: stages[tag].append('--large-late')
            if 'pan' in suite: stages[tag].append('--large-pan')
            if 'trip' in suite: stages[tag].append('--large-roundtrip')
        if tag.startswith('-earlykey-'):
            stages[tag]=['--reader-switch']
        if tag in ('-zoom-old','-zoom-new','-zoom-new2','-zoom-old2'):
            stages[tag]=['--reader-zoom']
        if '--learn-scan' in stages[tag] or '--zoom-in-flight' in stages[tag]:
            stages[tag].append('--serial-reader')
        cmd=cmd[:cmd.index('--')]+['--',str(marker.resolve()),*stages[tag]]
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
    elif ui and test=='viewport_texture':
        if 'PASS GPU viewport mosaic' not in text:code=-2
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
        print(text[:5400],text[-6900:],flush=True)
    else:
        for line in text.splitlines():
            if line.startswith(('GPU ', 'FILM_ROI ', 'PAN_INITIAL','SCAN_EXPORT','SCOPE','RESPONSIVE','HEARTBEAT','FIT_','LOOK_','GRAIN_SUPPORT','PERF_','STAGE_','AUTO_FULL','first automatic','automatic 1:1','DOWN_ARROW','UP_ARROW','GRAIN_CHECK','CONTEXT_PROBE','pinned ','PREVIEW_PREFETCH','PREVIEW_EARLY','PREVIEW_RAW','PREVIEW_DEVICE','PREVIEW_MASK','PAN_WORKER','PINNED_PAINT','LARGE_','SEQUENCE','PINNED_REUSE','PINNED_RAPID','FOCUS_HISTORY','SWITCH_PROBE','WINDOW_READ','PAN_TRACE','PAN_PAINT','PAN_GRAIN','first fit','browse ','zoom ','fit again','switch ','1:1 ','PASS','MIXED_BATCH_ITEM','PAIRED_ITEM','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(line[:30000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

    return text

candidate,ref='1.5.1-beta.43','1.5.1-beta.40'
previous=str(Path(new).with_name('profile-'+ref))
profiles={candidate:new,ref:previous}
Path(previous).mkdir(exist_ok=True)
subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path('release.zip').resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)




if 'quality' in suite:
    for case in ('viewport_priority','viewport_region','film_region --real-film','film_tile --installed --real-film'):
        run(case,limit=330)
    run('viewport_texture',ui=True,limit=180)
    if failures:sys.exit('Failed tests '+str(failures))
    if win:
        subprocess.run([sys.executable, "tests/film_dir_compare.py",blender],check=True)
    print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
    sys.exit(0)
if 'earlyreserve' in suite:
    frames=[]
    originals=[]
    order=[('new',new),('old',previous)]
    if 'reverse' in suite: order.reverse()
    for tag,profile in order:
        text=run('adaptive_preview_ui',profile,'-guard-'+tag,ui=True,limit=600)
        if failures:sys.exit('Failed tests '+str(failures))
        assert 'PERF_LARGE_AUTOMATIC 0' in text and 'PERF_PASSIVE_DRAW native' in text and 'PERF_LARGE_HANDOFF' in text
        assert 'PERF_PASSIVE_FRAME film' in text and 'PERF_PASSIVE_FRAME viewer' in text
        assert 'PERF_LARGE_READER' in text
        if 'trip' in suite: assert 'PERF_LARGE_RETURN' in text
        assert 'PERF_LARGE_ORIGINAL ' in text
        originals.append(next(l.split()[-1] for l in text.splitlines() if l.startswith('PERF_LARGE_ORIGINAL ')))
        frames.append([line.split()[-1] for line in text.splitlines() if line.startswith('PERF_PASSIVE_FRAME ')])
    assert len(set(originals))==1 and len(frames[0])==2 and frames[0]==frames[1]
    if suite in ('mac-earlyreservepan26','mac-earlyreservepan15'):
        run("metal_grain_rows --expect-split"+(" --portrait" if "15" in suite else ""),new,limit=420)
        if failures:sys.exit("Metal verification failed "+str(failures))
    print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
    sys.exit(0)

def pair(kind,reverse=False):
    samples={}
    identity=kind.startswith('identity')
    source='--raw-dng' if 'dng' in kind else '--icc'
    settings='--identity' if identity else '--portraits'
    for ver in ([candidate,ref] if reverse else [ref,candidate]):
        tag=f'-{kind}-{ver}'
        text=run(f'jpeg_workflow_render --installed --width 2304 --repeat 1 {source} {settings} --verify-float --trace-film-input --trace-stages --resources --trace-setup --check-cleanup',profiles[ver],tag)
        if not any(l.startswith('JPEG_WORKFLOW_RESULT ') for l in text.splitlines()): return
        row=json.loads(next(l for l in text.splitlines() if l.startswith('JPEG_WORKFLOW_RESULT ')).split(' ',1)[1])
        assert row['version']==ver and row['raw_dng']==('dng' in kind) and row['portraits']!=identity
        samples[ver]=row['runs'][0]
    newrow=samples[candidate]
    oldrow=samples[ref]
    checks=['input_sha256','settings_sha256','film_sha256','sha256']
    if not identity:checks.append('mask_sha256')
    failed=[k for k in checks if oldrow[k]!=newrow[k]]
    if any(('capture_seconds' not in r)!=identity for r in (oldrow,newrow)):failed.append('capture')
    if failed:
        failures.append((kind,failed))
    print('PARITY',kind,failed or 'PASS',[(row['seconds'],row['retouch_mask'],row.get('capture_seconds',0),row['film_seconds']) for row in (oldrow,newrow)],flush=True)


if suite=='win-pan':
    parity=[]
    for tag,profile in (('-movement-old',previous),('-movement-new',new)):
        log=run('adaptive_preview_ui',profile,tag,ui=True)
        moves=[x for x in log.splitlines() if x.startswith('PERF_LARGE_PAN ')]
        assert len(moves)==4 and 'PASS 1:1, pan and switch during native Film' in log
        frames=[x.split()[-1] for x in log.splitlines() if x.startswith('PERF_FRAME ')]
        assert len(frames)==2, frames
        parity.append(frames)
    assert parity[0]==parity[1], parity

if not win or suite=='win-pixels':
    for case in ['memory_reclaim','cache_buffers','original_overlap','adaptive_preview --installed','reader_exchange','viewer_resolution','scan_preview','preview_progress','viewport_coverage','viewport_texture','staged_detail','film_switch','focus_handoff','viewport_queue','preview_binding','film_parallel_preview --installed --real-film']:
        run(case,limit=220)
    for kind in ('identity','portrait','identity_dng','dng'): pair(kind,kind in ('portrait','identity_dng'))
if not win or suite=='win-draw':
    for tag in ('-idle-old','-idle-new','-idle-new2','-idle-old2'):
        run('adaptive_preview_ui', previous if 'old' in tag else new, tag, ui=True)
if not win or suite=='win-reuse':
    run('adaptive_preview_ui',new,'-burst',ui=True)
    run('adaptive_preview_ui',new,'-earlykey-new',ui=True)
    for tag in ('-jpeg-reuse','-raw-reuse'):
        log=run('adaptive_preview_ui',new,tag,ui=True)
        stamps=[l.split() for l in log.splitlines() if l.startswith('SCAN_EXPORT ')]
        flags=['True','False'] if tag=='-raw-reuse' else ['True','False','True','False','False','False']
        if [z[2] for z in stamps]!=flags or any(a[-1]!=b[-1] for a,b in zip(stamps[::2],stamps[1::2])) or len({z[-1] for z in stamps})!=len(flags)//2:
            failures.append(tag)

if not win or suite=='win-zoom':
    for tag in ['-zoom-old','-zoom-new','-inspect-new-dng','-inspect-old-dng']:
        run('adaptive_preview_ui',previous if 'old' in tag else new,tag,ui=True)
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
