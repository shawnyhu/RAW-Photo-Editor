import os, subprocess,sys,time,tempfile
from pathlib import Path
failed = []
suite = os.environ.get("SUITE", "smoke")
cases = {
    'smoke': ['film_export_session --reference baseline/blender_raw/vendor/spektrafilm',
              'film_worker_render --installed', 'retouch --installed', 'export_failed_selection'],
    'film': ['film_export_session --reference baseline/blender_raw/vendor/spektrafilm',
             'film_worker_render --installed', 'render_benchmark --installed', 'film_exchange',
             'spektrafilm_processing --installed --pixels', 'film_interactive --real-film'],
    'pipeline': ['native_install_smoke', 'developer_meter_controls', 'smart_exposure', 'export_resume',
                 'low_memory_export --real-film', 'auto_exposure', 'adjust_effect_cards --installed', 'sony_arw6_synthetic --installed',
                 'raw_highlights', 'raw_preview_resize', 'export_failed_selection', 'export_buffer_cleanup',
                 'batch_export_format --installed', 'retouch --installed', 'retouch_mask --installed',
                 'retouch_preview --installed', 'retouch_ai --installed', 'retired_film --installed',
                 'spektrafilm_recovery --installed', 'native_scene_pipeline --installed --real-film',
                 'spektrafilm_graph --installed', 'batch_export_stress']
}[suite]
for case in cases:
    script,*args=case.split()
    print(f'RUN {script}',flush=True)
    start=time.perf_counter()
    cmd=[sys.argv[1],'-b']
    if sys.platform=='win32':
        cmd+=['--gpu-backend','opengl']
    cmd+=['--offline-mode','--python-exit-code','1','-P',str(Path('tests')/(script+'.py')),'--',*args]
    if script == 'auto_exposure': cmd.pop()
    try:
        code=subprocess.run(cmd,timeout=1100 if script in ('film_export_session', 'spektrafilm_stock_defaults') else 480).returncode
    except subprocess.TimeoutExpired:
        code=-1
    print('RESULT',script,code,round(time.perf_counter()-start,3),flush=True)
    if code:
        failed.append(script)
        for f in Path(tempfile.gettempdir()).glob("*.crash.txt"):
            print(f, f.read_text(errors='replace')[:2000],flush=True)
if failed:
    sys.exit(f'Failed tests {failed}')
