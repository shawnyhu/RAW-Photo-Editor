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
helpers['export'].__globals__['options']=SimpleNamespace(verify_float=True,portraits=True)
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
    path=folder/'chart.jpg'
    helpers['make_chart'](path,4242,2828,True,portrait=1)
    photo=helpers['setup'](path)
    keys=set()
    # Warm each session once. Then alternate the order of adjacent A/B pairs.
    sequence=[0,1]+[0,1,1,0,1,0,0,1]*3
    try:
        for i,k in enumerate(sequence):
            token=e._batch.set(batches[k])
            try:
                with patch.object(e,'_library',new=lambda:refs[k]):
                    dest,r=helpers['export'](folder,photo,i,batches[k])
            finally:
                e._batch.reset(token)
            stats=helpers['check_image'](dest,4242,2828,False)
            keys.add((r['mask_sha256'],r['film_sha256'],stats['sha256']))
            assert len(keys)==1
            assert r['metal_mode']==(0 if k else None)
            assert len(bpy.data.node_groups)==12 and not list(folder.rglob('*.exr'))
            print('PAIRED_ITEM run',json.dumps(dict(index=i+1,version=['1.4.1-beta.3','1.4.1'][k],sha256=stats['sha256'],**r)),flush=True)
    finally:
        for b,lib in zip(batches,refs):
            with patch.object(e,'_library',new=lambda:lib):
                b.reset()
print('PASS 12 paired warmed six-node comparisons with exact FP32 and JPEG pixels')
