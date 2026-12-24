# SPDX-License-Identifier: GPL-3.0-or-later
"""Time an installed Natural Retouch export. Pass a local RAW after --.

Append --low-memory to render through the low-memory export path.

Run with a throwaway profile and an enabled ZIP. Only a temporary copy of the
original is used. Compare the decoded pixel digest on the same system.
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import time

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, jobs, native_effects, retouch_node, scene_pipeline)


def run(folder, source, low_memory):
    original = folder / ('photo' + source.suffix)
    shutil.copyfile(source, original)
    photo, created = catalog.add_photo(bpy.context, original)
    assert created
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    settings = scene.render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGB'
    developer = next(node for _, node, _ in scene_pipeline.node_instances(scene, compositor.DEVELOPER_TYPE))
    developer.camera_input, developer.look = 'AUTO', 'NONE'
    developer.white_balance, developer.auto_exposure, developer.exposure = 'CAMERA', 'AS_SHOT', 0.
    node = native_effects.effect_node(native_effects.create_effect(scene, retouch_node.TYPE, photo=photo))
    with bpy.context.temp_override(retouch_node=node):
        assert bpy.ops.blender_raw.natural_retouch() == {'FINISHED'}
    photo.selected = True
    out = folder / 'exports'
    stages = []
    start = time.monotonic()
    try:
        jobs.start_export(bpy.context, [photo], out, low_memory=low_memory)
        while jobs.export_running():
            assert time.monotonic() - start < 600, jobs.export_status()
            jobs._poll_export()
            label = jobs.export_activity()
            if label and (not stages or label != stages[-1][0]):
                stages.append((label, time.monotonic() - start))
            time.sleep(.06)
        elapsed = time.monotonic() - start
        assert not jobs.export_details(), jobs.export_details()
    finally:
        jobs.cancel_export()

    path, = out.iterdir()
    assert path.suffix == '.exr'
    digest = hashlib.sha256()
    with closing(oiio.ImageInput.open(str(path))) as reader:
        spec = reader.spec()
        assert spec.nchannels == 3 and min(spec.width, spec.height) > 0
        for y in range(0, spec.height, 64):
            chunk = reader.read_scanlines(0, 0, y, min(spec.height, y+64), 0, 0, 3, oiio.FLOAT)
            assert chunk is not None and np.isfinite(chunk).all()
            digest.update(memoryview(chunk))
        print('RETOUCH_EXPORT', json.dumps(dict(low_memory=low_memory, size=[spec.width, spec.height], stages=stages,
                                               seconds=elapsed, rgb32=digest.hexdigest())), flush=True)


with TemporaryDirectory() as tmp:
    args = sys.argv[sys.argv.index('--') + 1:]
    run(Path(tmp), Path(args[0]).resolve(), '--low-memory' in args[1:])
