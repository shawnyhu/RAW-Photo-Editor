# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate Metal scratch reuse from Blender transfer in a single 24 MP session.

Run in the installed candidate on a constrained Apple Silicon worker. Pass the
path of libphoto_film.dylib from the verified 1.4.1 installation after --.
No changes to installed files or user preferences.
"""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import bpy
from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, export_memory, native_effects, spektrafilm_engine as engine,
)

assert bpy.app.background and sys.platform == 'darwin'
old = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
assert hashlib.sha256(old.read_bytes()).hexdigest() == '9499b48da2a1a375092b89bf1c11a1f65f61ba95ebf25d03740d50c94f090bfc'
current = engine._library()
with patch.object(engine, '__file__', str(old.parents[2] / 'spektrafilm_engine.py')):
    prior = engine._library.__wrapped__()
assert prior._handle != current._handle
assert getattr(prior, 'photo_film_last_scratch_saved_bytes', None) is None
assert current.photo_film_last_scratch_saved_bytes

helpers = runpy.run_path(str(Path(__file__).with_name('jpeg_workflow_render.py')))
helpers['export'].__globals__['options'] = SimpleNamespace(verify_float=True, resources=True, portraits=False)
# Williams design. Each condition occupies each position once and has each
# of the other three conditions as its immediate predecessor once within a row.
orders = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
libraries = (prior, current)
batches = (engine._Batch(), engine._Batch())
with TemporaryDirectory() as tmp, patch.object(catalog, 'cache_dir', return_value=Path(tmp)):
    folder = Path(tmp)
    ids = []
    for index in range(len(orders) + 2):
        path = folder / f'chart-{index}.jpg'
        helpers['make_chart'](path, 6000, 4000, True, offset=index)
        photo = helpers['setup'](path)
        if index == len(orders) + 1:
            scene = compositor.ensure_photo_scene(bpy.context, photo)
            film = native_effects.effect_node(scene.compositor_effects[4])
            film.grainAmount = .71
            film.grainSaturation = .63
        ids.append(photo.uid)
    index = 0
    try:
        for block, order in enumerate(((0, 3), *orders, (3, 0))):
            photo = catalog.lookup_photo(bpy.context.scene, ids[block])
            expected = set()
            for mode in order:
                metal, transfer = divmod(mode, 2)
                batch = batches[metal]
                with ExitStack() as stack:
                    stack.enter_context(patch.object(engine, '_library', return_value=libraries[metal]))
                    stack.callback(engine._batch.reset, engine._batch.set(batch))
                    if not transfer:
                        stack.enter_context(patch.object(export_memory, 'release_captured_inputs', return_value=0))
                    dest, record = helpers['export'](folder, photo, index, batch)
                index += 1
                stats = helpers['check_image'](dest, 6000, 4000, False)
                expected.add((stats['sha256'], record['film_sha256']))
                assert len(expected) == 1 and record['metal_mode'] == 1
                assert record['loaded_after'] == 0 and not list(folder.rglob('*.exr'))
                assert len(bpy.data.node_groups) == len(ids) * 12
                print('FACTOR', json.dumps(dict(block=block, mode=mode, sha256=stats['sha256'], **record)),
                      flush=True)
    finally:
        for batch, lib in zip(batches, libraries):
            with patch.object(engine, '_library', return_value=lib):
                batch.reset()
print('PASS 24 MP balanced Metal and transfer comparison, including custom grain controls')
