# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare installed Blender background exports to a direct Metal or Vulkan render.

Uses only the project's synthetic DNG. Requires a working Lite device.
"""
from contextlib import closing
import gzip
from pathlib import Path
import tempfile
import time

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, film_node, jobs, native_effects, scene_pipeline, spektrafilm_engine as engine)


def read(path):
    with closing(oiio.ImageInput.open(str(path))) as reader:
        assert reader, path
        pixels = reader.read_image(format=oiio.FLOAT)
        assert pixels.shape == (96, 3456, 3) and np.isfinite(pixels).all()
        return pixels


def run(folder):
    error = engine.backend_error()
    assert not error, error
    data = gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes())
    photo_ids = []
    for name in ('reference', 'film', 'repeat', 'plain'):
        source = folder / (name + '.dng')
        source.write_bytes(data)
        photo, created = catalog.add_photo(bpy.context, source)
        assert created
        scene = compositor.ensure_photo_scene(bpy.context, photo)
        output = scene.render.image_settings
        output.file_format, output.color_depth, output.color_mode = 'OPEN_EXR', '32', 'RGB'
        developer = next(node for _, node, _ in scene_pipeline.node_instances(scene, compositor.DEVELOPER_TYPE))
        developer.camera_input, developer.look = 'AUTO', 'NONE'
        developer.white_balance, developer.auto_exposure = 'CAMERA', 'AS_SHOT'
        if name in {'film', 'repeat'}:
            effect = native_effects.create_effect(scene, film_node.FILM_TYPE, photo=photo)
            node = native_effects.effect_node(effect)
            node.film = 'kodak_portra_400'
            node.grain = node.halation = node.live_preview = False
            recipe, frame = film_node.recipe(node), scene.frame_current
        photo.selected = True
        photo_ids.append(photo.uid)
    # Growing Blender's collection can invalidate previously returned RNA wrappers.
    photos = [catalog.lookup_photo(bpy.context.scene, uid) for uid in photo_ids]
    out = folder / 'exports'
    start = time.monotonic()
    try:
        jobs.start_export(bpy.context, photos, out)
        while jobs.export_running():
            assert time.monotonic() - start < 300, jobs.export_status()
            jobs._poll_export()
            time.sleep(.05)
        assert not jobs.export_details(), jobs.export_details()
    finally:
        jobs.cancel_export()
    print('WORKER_S', round(time.monotonic() - start, 3), flush=True)
    assert sorted(p.name for p in out.iterdir()) == ['film.exr', 'plain.exr', 'reference.exr', 'repeat.exr']
    base = read(out / 'reference.exr')
    np.testing.assert_array_equal(read(out / 'plain.exr'), base)
    expected = engine.render(base, frame=frame, **recipe)
    actual = read(out / 'film.exr')
    assert np.max(np.abs(actual - base)) > .01
    np.testing.assert_allclose(actual, expected, rtol=8e-4, atol=2e-4)
    np.testing.assert_allclose(read(out / 'repeat.exr'), actual, rtol=8e-4, atol=2e-4)
    print('PASS RAW to Lite to EXR, paused preview and repeated batch render, max error',
          float(np.max(np.abs(actual - expected))), flush=True)


with tempfile.TemporaryDirectory() as tmp:
    run(Path(tmp))
