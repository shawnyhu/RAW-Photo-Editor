import subprocess,sys,time,tempfile
from pathlib import Path
failed = []
cases = [
    'render_benchmark --installed', 'native_scene_pipeline --installed --real-film',
    'spektrafilm_graph --installed', 'retired_film --installed',
    'sony_arw6_synthetic --installed', 'retouch_preview --installed',
    'retouch_ai --installed', 'retouch_mask --installed', 'batch_export_format --installed',
    'native_install_smoke', 'spektrafilm_stock_defaults --pixels'
]
for case in cases:
    script,*args=case.split()
    print(f'RUN {script}',flush=True)
    start=time.perf_counter()
    cmd=[sys.argv[1],'-b']
    if sys.platform=='win32':
        cmd+=['--gpu-backend','opengl']
    cmd+=['--offline-mode','--python-exit-code','1','-P',str(Path('tests')/(script+'.py')),'--',*args]
    try:
        code=subprocess.run(cmd,timeout=1100 if 'stock_defaults' in script else 480).returncode
    except subprocess.TimeoutExpired:
        code=-1
    print('RESULT',script,code,round(time.perf_counter()-start,3),flush=True)
    if code:
        failed.append(script)
        for f in Path(tempfile.gettempdir()).glob("*.crash.txt"):
            print(f, f.read_text(errors='replace')[:2000],flush=True)
if failed:
    sys.exit(f'Failed tests {failed}')
