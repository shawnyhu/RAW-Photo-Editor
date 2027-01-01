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
        if tag.startswith('-idle-'):
            stages[tag]=['--six-stages','--trace-gaps','--trace-passive']
        if tag.startswith('-guard-'):
            stages[tag]=['--six-stages','--native-large','--large-guard','--trace-gaps','--trace-passive','--trace-draw']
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
            if line.startswith(('PAN_INITIAL','SCAN_EXPORT','SCOPE','RESPONSIVE','HEARTBEAT','FIT_','LOOK_','GRAIN_SUPPORT','PERF_','STAGE_','AUTO_FULL','first automatic','automatic 1:1','DOWN_ARROW','UP_ARROW','GRAIN_CHECK','CONTEXT_PROBE','pinned ','PREVIEW_PREFETCH','PREVIEW_EARLY','PREVIEW_RAW','PREVIEW_DEVICE','PREVIEW_MASK','PAN_WORKER','PINNED_PAINT','LARGE_','SEQUENCE','PINNED_REUSE','PINNED_RAPID','FOCUS_HISTORY','SWITCH_PROBE','WINDOW_READ','PAN_TRACE','PAN_PAINT','PAN_GRAIN','first fit','browse ','zoom ','fit again','switch ','1:1 ','PASS','MIXED_BATCH_ITEM','PAIRED_ITEM','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(line[:30000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

    return text

candidate,ref='1.5.1-beta.34','1.5.1-beta.33'
previous=str(Path(new).with_name('profile-'+ref))
profiles={candidate:new,ref:previous}
Path(previous).mkdir(exist_ok=True)
subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path('release.zip').resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)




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
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
