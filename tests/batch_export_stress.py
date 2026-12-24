# SPDX-License-Identifier: GPL-3.0-or-later
"""Run a mixed 32-item batch through the installed Blender worker."""
import gzip
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, jobs, native_effects, retouch_node, scene_pipeline)


def run(folder):
    data = gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes())
    broken = {3, 12, 21, 30}
    expected = set()
    ids = []
    for index in range(32):
        source = folder / f'photo-{index:02}.dng'
        source.write_bytes(data)
        photo, created = catalog.add_photo(bpy.context, source)
        assert created
        scene = compositor.ensure_photo_scene(bpy.context, photo)
        settings = scene.render.image_settings
        settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGB'
        dev = next(n for _, n, _ in scene_pipeline.node_instances(scene, compositor.DEVELOPER_TYPE))
        dev.camera_input, dev.look, dev.white_balance, dev.auto_exposure = 'AUTO', 'NONE', 'CAMERA', 'AS_SHOT'
        native_effects.create_effect(scene, 'CompositorNodeExposure')
        retouch = native_effects.effect_node(native_effects.create_effect(scene, retouch_node.TYPE))
        retouch.smoothing = 12.
        photo.selected = True
        ids.append(photo.uid)
        if index in broken:
            source.write_bytes(b'Broken input fixture')
        else:
            expected.add(source.with_suffix('.exr').name)

    photos = [p for p in catalog.library(bpy.context).photos if p.selected]
    assert [p.uid for p in photos] == ids
    out = folder / 'exports'
    start = time.monotonic()
    try:
        jobs.start_export(bpy.context, photos, out)
        while jobs.export_running():
            assert time.monotonic() - start < 600, jobs.export_status()
            jobs._poll_export()
            time.sleep(.025)
        print(jobs.export_status(), 'seconds', round(time.monotonic() - start, 2))
        assert jobs.export_status() == 'Export complete. 28 saved, 4 failed.', jobs.export_details()
        assert len(jobs.export_details()) == len(broken)
    finally:
        jobs.cancel_export()
    assert {p.name for p in out.iterdir()} == expected
    hashes = set()
    for path in out.iterdir():
        pixels = oiio.ImageBuf(str(path)).get_pixels(oiio.FLOAT)
        assert pixels.shape == (96, 3456, 3) and np.isfinite(pixels).all()
        hashes.add(hashlib.sha256(memoryview(pixels)).hexdigest())
    assert len(hashes) == 1
    print('PASS 28 identical valid exports, four broken inputs and no orphan files')


with TemporaryDirectory() as tmp:
    run(Path(tmp))
