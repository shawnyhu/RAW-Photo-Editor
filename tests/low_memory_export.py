# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the installed low-memory worker to normal exports. Add -- --real-film for Lite."""
from contextlib import closing
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, export_memory, film_node, jobs, native_effects, retouch_node, scene_pipeline)


def safeguards(photo):
    scene = compositor.export_scene(photo.scene)
    try:
        assert export_memory._independent_reader(scene)
        original = scene.render.engine
        try:
            with export_memory.prepare(scene, photo):
                assert scene.render.engine == export_memory._PhotoSource.bl_idname
                raise ValueError('injected')
        except ValueError as exc:
            assert str(exc) == 'injected'
        assert scene.render.engine == original
        reader = scene.compositor_effects[0]
        reader.enable_for_render = False
        assert not export_memory._independent_reader(scene)
        reader.enable_for_render = True
        group = native_effects.effect_node(scene.compositor_effects[1]).node_tree
        group.nodes.new('CompositorNodeRLayers')
        with export_memory.prepare(scene, photo):
            assert scene.render.engine == original
    finally:
        bpy.data.scenes.remove(scene)
    print('PASS temporary engine restoration and native scene fallback', flush=True)


def read(path):
    with closing(oiio.ImageInput.open(str(path))) as image:
        assert image
        pixels = image.read_image(format=oiio.FLOAT)
        assert pixels.shape[:2] == (96, 3456) and np.isfinite(pixels).all()
        assert np.ptp(pixels[..., :3]) > .01
        spec = image.spec()
        profile = spec.getattribute('ICCProfile')
        return (image.format_name(), spec.nchannels, str(spec.format)), pixels, (
            bytes(profile) if profile is not None else None)


def run(folder):
    source = gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes())
    uids = []
    formats = [('PNG', '16', 'RGBA'), ('TIFF', '16', 'RGB'), ('OPEN_EXR', '32', 'RGBA'), ('JPEG', '8', 'RGB')]
    if '--real-film' in sys.argv:
        formats.append(('JPEG', '8', 'RGB'))
    for index, (kind, depth, channels) in enumerate(formats):
        path = folder / f'input-{index}.dng'
        path.write_bytes(source)
        photo, created = catalog.add_photo(bpy.context, path)
        assert created
        uids.append(photo.uid)
        scene = compositor.ensure_photo_scene(bpy.context, photo)
        fmt = scene.render.image_settings
        fmt.file_format, fmt.color_depth, fmt.color_mode = kind, depth, channels
        fmt.quality = 100
        if kind != 'OPEN_EXR':
            fmt.color_management = 'OVERRIDE'
            fmt.view_settings.view_transform = 'Standard'
            fmt.view_settings.exposure = .25
        dev = next(n for _, n, _ in scene_pipeline.node_instances(scene, compositor.DEVELOPER_TYPE))
        dev.camera_input, dev.look = 'AUTO', 'NONE'
        dev.white_balance, dev.auto_exposure = 'CUSTOM', 'AS_SHOT'
        dev.temperature, dev.exposure = 5100., -.5
        if index == 2:
            effect = native_effects.create_effect(scene, retouch_node.TYPE, photo=photo)
            with bpy.context.temp_override(retouch_node=native_effects.effect_node(effect)):
                assert bpy.ops.blender_raw.natural_retouch() == {'FINISHED'}
        elif index == 4:
            effect = native_effects.create_effect(scene, film_node.FILM_TYPE, photo=photo)
            node = native_effects.effect_node(effect)
            node.grain = node.halation = node.live_preview = False
        photo.selected = True
    photos = [catalog.lookup_photo(bpy.context.scene, uid) for uid in uids]
    safeguards(photos[0])
    for low_memory in (False, True):
        dest = folder / str(low_memory)
        try:
            jobs.start_export(bpy.context, photos, dest, low_memory=low_memory)
            deadline = time.monotonic() + 300
            while jobs.export_running():
                assert time.monotonic() < deadline, jobs.export_status()
                jobs._poll_export()
                time.sleep(.05)
            assert not jobs.export_details(), jobs.export_details()
            assert len(list(dest.iterdir())) == len(photos)
        finally:
            jobs.cancel_export()
    for path in sorted((folder / 'False').iterdir()):
        fmt, normal, profile = read(path)
        variant, reduced, reduced_profile = read(folder / 'True' / path.name)
        assert fmt == variant and profile == reduced_profile
        np.testing.assert_array_equal(normal, reduced)
        print('PASS exact low-memory export', path.name, fmt, normal.shape, flush=True)


with TemporaryDirectory() as tmp:
    run(Path(tmp))
