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
    print('RUN',label,flush=True)
    cmd=[blender]
    if not ui:cmd+=['-b']
    if win:cmd+=['--gpu-backend','opengl']
    if ui:cmd+=['--enable-event-simulate','--window-geometry','30','30','1200','850']
    cmd+=['--offline-mode','--python-exit-code','1']
    if 'probe' in tag: cmd+=['-P','tests/context_probe.py']
    cmd+=['-P','tests/'+test+'.py']
    if args:cmd+=['--',*args]
    marker=out/(label+'.json')
    if ui and test not in ('retouch_mask_ui','retouch_status_ui'):cmd+=['--',str(marker.resolve())]+((['--pan-grain','--hold-full'] if tag=='-cache' else ['--pinned'] if tag in ('-pinned','-oldpinned') else ['--browse'] if tag in ('-browse','-oldbrowse') else ['--detail','--early-zoom'] if tag=='-early' else ['--rapid-switch'] if tag=='-rapid' else (['--pan-grain','--trace-pan'] if tag.startswith(('-trace','-oldtrace')) else ['--pan-grain'] if tag.startswith(('-pan','-previouspan')) else ['--grain-reference'] if tag=='-grain' else ['--detail'])) if test=='adaptive_preview_ui' else [])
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
            if line.startswith(('CONTEXT_PROBE','pinned ','PREVIEW_PREFETCH','PREVIEW_EARLY','PREVIEW_GEOMETRY','PREVIEW_DEVICE','PREVIEW_MASK','PAN_WORKER','PAN_TRACE','PAN_GRAIN','first fit','browse ','zoom ','fit again','switch ','1:1 ','PASS','MIXED_BATCH_ITEM','PAIRED_ITEM','JPEG_WORKFLOW_RESULT','PREVIEW_STRESS ready','SKIP','FILM_','LIVE_DIFF','SESSION')):print(line[:30000])
    print('RESULT',label,code,round(time.monotonic()-start,3),flush=True)

profiles={'1.5.0-beta.13':new}
for version,archive in [('1.5.0-beta.12','release.zip')]:
    previous=str(Path(new).with_name('profile-'+version))
    Path(previous).mkdir(exist_ok=True)
    subprocess.run([blender,'-b','--factory-startup','--offline-mode','--command','extension','install-file','--repo','user_default','--enable',str(Path(archive).resolve())],env=dict(os.environ,BLENDER_USER_RESOURCES=previous),check=True)
    profiles[version]=previous
if suite in ('pan','ui'):
    run('adaptive_preview_ui',profiles['1.5.0-beta.12'],'-oldpinned',ui=True,limit=650)
    run('adaptive_preview_ui',new,'-pinned',ui=True,limit=650)
    run('viewer_keep_focus_ui',ui=True,limit=190)
    run('viewer_navigation_ui',ui=True,limit=160)
    run('retouch_mask_ui --installed',ui=True,limit=300)
    run('retouch_status_ui --installed',ui=True,limit=240)
    run('adaptive_preview_ui',new,'-pan',ui=True,limit=1200)
    run('adaptive_preview_ui',profiles['1.5.0-beta.12'],'-previouspan',ui=True,limit=1200)
    run('focus_zoom_ui',ui=True,limit=210)
    run('adaptive_preview_ui',profiles['1.5.0-beta.12'],'-oldbrowse',ui=True,limit=400)
    run('adaptive_preview_ui',new,'-browse',ui=True,limit=400)
    run('adaptive_preview_ui',profiles['1.5.0-beta.12'],'-oldtrace',ui=True,limit=1200)
    run('adaptive_preview_ui',new,'-trace',ui=True,limit=1200)
    if not win:run('adaptive_preview_ui',new,'-cache',ui=True,limit=1200)
if suite in ('reverse','ui'):
    run('adaptive_preview_ui',profiles['1.5.0-beta.12'],'-previouspan2',ui=True,limit=1200)
    run('adaptive_preview_ui',new,'-pan2',ui=True,limit=1200)
if suite in ('preview','reverse','ui'):
    old=profiles['1.5.0-beta.12']
    for idx,profile in enumerate([new,old] if suite=='reverse' else [old,new] if win else [old,new,new,old]):
        tag=('-prev' if old==profile else '-new')+str(idx)
        run('adaptive_preview_ui',profile,tag,ui=True,limit=1300)
    if suite!='reverse':run('adaptive_preview_ui',new,'-early',ui=True,limit=1100)
    run('adaptive_preview_ui',new,'-rapid',ui=True,limit=690)
    run('preview_view_ui',ui=True,limit=210)
    run('deferred_viewer_ui',ui=True,limit=150)
if suite in ('pipeline','ui'):
    run('film_preview_session',limit=650)
    run('film_export_session --exact',limit=1300)
    if not win:run('film_interactive --real-film',limit=500)
if suite in ('quality','ui'):
    cases=['viewport_queue','film_parallel_preview --installed --real-film','gallery_prefetch --installed','film_tile --installed --real-film','adaptive_preview --installed','adaptive_preview_decode --installed','sony_arw6_synthetic','raw_preview_resize','raw_highlights','auto_exposure','developer_refresh','native_install_smoke --require-gpu','film_bake_fast','film_exchange','retouch --installed','retouch_ai --installed',
           'retouch_mask --installed','photo_workflow --installed --real-film','transform --installed','auto_level --installed',
           'film_interactive --real-film','low_memory_export --real-film','export_buffer_cleanup',
           'native_scene_pipeline --installed --real-film','film_worker_render --installed','preview_guard',
           'spektrafilm_graph --installed','batch_export_stress','raster_pixels --installed']
    if not win:cases=[c for c in cases if c.split()[0] in ('adaptive_preview','adaptive_preview_decode','film_tile','viewport_queue','preview_guard','photo_workflow','retouch_mask','native_install_smoke','film_parallel_preview','gallery_prefetch')]
    for case in cases:run(case)
    for version,profile in profiles.items():
        run('film_grain_layout --pixels --hashes results/grain-'+version+'.json',profile,'-'+version)
    if all((out/('grain-'+label+'.json')).is_file() for label in profiles):
        maps=[json.loads((out/('grain-'+label+'.json')).read_text()) for label in profiles]
        mismatch=[k for k,v in maps[0].items() if any(other.get(k)!=v for other in maps[1:])]
        print('GRAIN_PARITY',len(maps[0]),'mismatches',mismatch,flush=True)
        if mismatch or len(maps[0])!=64:failures.append('grain float parity')
    for i,profile in enumerate(([new] if win else [new])):
        run('preview_crash_stress',profile,'-stress'+str(i),ui=True,limit=690)
    if not win:run('preview_crash_stress',new,'-probe',ui=True,limit=690)
    run('new_photo_editor',ui=True,limit=180)
elif suite=='mixed':
    run('film_mixed_batch --installed --expect-protection',limit=2600)
for suite in (['normal','portrait'] if suite=='ui' else [suite] if suite in ('normal','portrait') else []):
    candidate,ref='1.5.0-beta.13','1.5.0-beta.12'
    order=[candidate,ref] if suite in ('large33','portrait','reverse24') else [ref,candidate]
    if suite=='reverse24':suite='large24'

    width={'normal':4242,'portrait':4242,'large24':6000,'large33':7008}[suite]
    repeat={'normal':2,'portrait':2,'large24':2 if win else 7,'large33':4}[suite]
    flags=' --portraits' if suite=='portrait' else (' --sequence' if width>=6000 else '')
    captures=[]
    for i,version in enumerate(order):
        tag=f'-{suite}-{i}'
        run(f'jpeg_workflow_render --installed --width {width} --repeat {repeat} --icc --verify-float --resources --check-cleanup'+flags,profiles[version],tag,limit=3600)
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
            if not win:assert r['metal_mode']==int(width>=6000),r
            assert r['scratch_exr']==0 and (width>=6000 or r['memory_result'])
            if not win:
                assert r['scratch_allocated_bytes']>0 and r['loaded_after']==0,r
                assert (r['scratch_saved_bytes']>0)==(width>=6000),r
            if suite=='portrait':assert not r['empty_mask_skipped']
if failures:sys.exit('Failed tests '+str(failures))
print('ACCEPTANCE PASS',os.environ['SUITE'],os.environ['INSTALLER_SHA256'],flush=True)
