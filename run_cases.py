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
        stages={'-live':['--during-film'],'-large':['--large-fit'],'-base':['--six-stages'],'-look':['--auto-look'],'-new':['--six-stages'],'-nofilm':['--six-stages','--omit-film'],'-nograin':['--six-stages','--omit-grain'],'-edit':['--edit-look'],'-oldedit':['--edit-look'],'-dng':['--six-stages','--raw-dng']}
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
        print(text[-4400:],flush=True)
    else:
        for line in text.splitlines():
            if line.startswith(('RESPONSIVE','HEARTBEAT','FIT_','LOOK_','GRAIN_SUPPORT','PERF_','STAGE_','AUTO_FULL','first automatic','automatic 1:1','DOWN_ARROW','UP_ARROW','GRAIN_CHECK','CONTEXT_PROBE','pinned ','PREVIEW_PREFETCH','PREVIEW_EARLY','PREVIEW_RAW','PREVIEW_DEVICE','PREVIEW_MASK','PAN_WORKER','PINNED_PAINT','LARGE_','SEQUENCE','PINNED_REUSE','PINNED_RAPID','FOCUS_HISTORY','SWITCH_PROBE','WINDOW_READ','PAN_TRACE','PAN_PAINT','PAN_GRAIN','first fit','browse ','zoom ','fit again','switch ','1:1 ','PASS','MIXED_BATCH_ITEM','PAIRED_ITEM','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(line[:30000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

    return text

candidate,ref='1.5.1-beta.8','1.5.1-beta.7'
previous=str(Path(new).with_name('profile-'+ref))
profiles={candidate:new,ref:previous}
Path(previous).mkdir(exist_ok=True)
subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path('release.zip').resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)

def pair(kind,index,count=1,reverse=False,width=4242):
    order=[candidate,ref] if reverse else [ref,candidate]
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
        a,b=([f[key] for f in sample] for sample in frames)
        assert a==b and all(len(h)==64 for h in a),(key,a,b)
    print('PARITY',kind,index,count,'PASSED',flush=True)




def ui(tag,profile=new):
    run('adaptive_preview_ui',profile,tag,ui=True,limit=1150 if tag=='-large' else 775)
if suite.endswith('-fit') or suite=='mac15-all':
    ui('-base',previous)
    ui('-look')
    ui('-live')
    if not win:
        ui('-large')
        ui('-dng')
if suite=='win-large':
    ui('-large')
    ui('-dng')
if suite.endswith('-tests') or suite=='mac15-all':
    for case in ['interactive_workers','export_buffer_cleanup','export_failed_selection','film_draft_source --installed','fit_cache','viewer_resolution','viewer_priority','adaptive_preview --installed','gallery_prefetch --installed','staged_detail','native_install_smoke --require-gpu','film_interactive --real-film','film_parallel_preview --installed --real-film','focus_handoff','film_preview_exr']:
        run(case,limit=230)
    for case in ['viewer_navigation_ui','viewer_keep_focus_ui','focus_zoom_ui']:
        run(case,ui=True,limit=180)
    ui('-burst')
    ui('-edit')
if suite in ('win-pair','mac-tests','mac15-all'):
    for kind in ('portrait','dng'):pair(kind,0,width=2304)
    pair('portrait',1,width=3600,reverse=True)
if suite=='win-native':
    def grain(profile, tag):
        result=run('film_vulkan_support',profile,tag,limit=550)
        vals={line.split()[2]:line.split()[3] for line in result.splitlines() if line.startswith('GRAIN_SUPPORT ')}
        assert set(vals)=={'standard','extreme'}
        return vals
    assert grain(previous,'-old')==grain(new,'-new')
    print('PARITY extreme and standard Eterna 250 PASSED',flush=True)
    for name in ['film_dir_compare','film_pipeline_cache']:
        subprocess.run([sys.executable,'tests/'+name+'.py',blender],check=True)
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',suite,os.environ['INSTALLER_SHA256'],flush=True)
