# SPDX-License-Identifier: GPL-3.0-or-later
"""Alternate only the two installed native libraries. Both installers share the same Python implementation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
import hashlib, os, runpy, json
from bl_ext.user_default.raw_photo_editor import catalog, spektrafilm_engine as e
import bpy

helpers=runpy.run_path(str(Path(__file__).with_name('jpeg_workflow_render.py')))
helpers['export'].__globals__['options']=SimpleNamespace(verify_float=True,portraits=False)
current=e._library()
old=Path(os.environ['PREVIOUS_ENGINE'])
with patch.object(e,'__file__',str(old.parents[2]/'spektrafilm_engine.py')):
    prior=e._library.__wrapped__()
assert current._handle!=prior._handle
assert getattr(prior,'photo_film_last_memory_mode',None) is None
assert current.photo_film_last_memory_mode
refs=(prior,current)
batches=[e._Batch(),e._Batch()]
for lib in refs:
    print('PAIRED_ITEM hash',hashlib.sha256(Path(lib._name).read_bytes()).hexdigest(),flush=True)
with TemporaryDirectory() as tmp, patch.object(catalog,'cache_dir',return_value=Path(tmp)):
    folder=Path(tmp)
    selected=[]
    for n in range(9):
        path=folder/f'chart-{n}.jpg'
        helpers['make_chart'](path,6000,4000,True,offset=n)
        selected.append(helpers['setup'](path).uid)
    keys=set()
    sequence=[0,1]+[0,1,1,0,1,0,0,1]*2
    knobs=dict(SPEKTRAFILM_SCRATCH_STORAGE='shared',SPEKTRAFILM_PASS_TIMING='split')
    try:
        for i,k in enumerate(sequence):
            photo=catalog.lookup_photo(bpy.context.scene,selected[i//2])
            assert all(name not in os.environ for name in knobs)
            token=e._batch.set(batches[k])
            try:
                with patch.dict(os.environ,knobs if k==0 else {}), patch.object(e,'_library',new=lambda:refs[k]):
                    dest,r=helpers['export'](folder,photo,i,batches[k])
            finally:
                e._batch.reset(token)
            stats=helpers['check_image'](dest,6000,4000,False)
            key=(r['film_sha256'],stats['sha256'])
            if i%2==0:
                assert key not in keys
                keys.add(key)
                prev=key
            else:
                assert key==prev
            assert r['metal_mode']==(1 if k else None)
            assert len(bpy.data.node_groups)==12*len(selected) and not list(folder.rglob('*.exr'))
            print('PAIRED_ITEM run',json.dumps(dict(index=i+1,version=['1.4.1-beta.3','1.4.1'][k],sha256=stats['sha256'],**r)),flush=True)
    finally:
        for b,lib in zip(batches,refs):
            with patch.object(e,'_library',new=lambda:lib):
                b.reset()
print('PASS 8 paired warmed 24 MP six-node comparisons with exact FP32 and JPEG pixels')
