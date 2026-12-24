# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed Smart Exposure meter, real face detector and export path."""
from contextlib import closing
import gzip
import json
import os
from pathlib import Path
import tempfile
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, jobs, metering, native_effects, raw_backend, smart_exposure as smart, smart_preview)


def checks():
    def gray(level):
        return np.full((128, 192, 3), level, np.float32)

    for level in (0, -1, np.inf, np.nan):
        assert smart.measure(gray(level)).ev == 0.
    assert abs(smart.measure(gray(.18)).ev) < 1e-5
    assert abs(smart.measure(gray(.09)).ev - 1) < 1e-5
    white = gray(.76)
    assert -.8 < smart.measure(white).ev < .1
    image = gray(.014)
    image[:16] = .76
    image[24:86, 44:126] = .068
    legacy = metering.measure(image)
    result = smart.measure(image, detect=False)
    assert result.ev < min(legacy['GLOBAL'], legacy['CENTER']) - .6, (legacy, result)
    assert np.isfinite(result.ev)
    night = gray(.005)
    night[-10:] = .38
    assert smart.measure(night, detect=False).ev < 1.3
    # A tiny pin light should not darken the rest of the scene.
    star = gray(.18)
    star[0, 0] = 24.
    assert abs(smart.measure(star, detect=False).ev) < .02
    for base, before, after in ((.01, .020, .021), (.05, .004, .006), (.001, .019, .020),
                                (.0005, .019, .020)):
        results = []
        for fraction in (before, after):
            patchy = gray(base)
            patchy.reshape(-1, 3)[:round(fraction*patchy.size/3)] = .9
            results.append(smart.measure(patchy, detect=False).ev)
        assert abs(results[0]-results[1]) < .33, results
    transparent = np.zeros((128, 192, 4), np.float32)
    transparent[..., :3] = 10.
    transparent[30:60, 20:70] = (.18, .18, .18, 1.)
    assert abs(smart.measure(transparent).ev) < 1e-5
    with patch.object(smart, '_portraits', side_effect=RuntimeError('no model')):
        assert smart.measure(image).ev == result.ev
    small = []
    for size in (.0279, .0285):
        with patch.object(smart, '_portraits', return_value=[(.055, size)]):
            small.append(smart.measure(image).ev)
    assert abs(small[0]-small[1]) < .06, small
    print('PASS high and low key, bright band, sparse light, invalid and transparent pixels, model fallback')

    # The public-domain astronaut has a known face. Put it off-centre and backlight it.
    rgb = oiio.ImageBuf(str(Path(__file__).parent / 'fixtures/astronaut.png')).get_pixels(oiio.FLOAT)[..., :3]
    linear = np.where(rgb < .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4)
    backlit = np.full_like(linear, .75)
    backlit[:370, :252] = linear[:370, 120:372] * .25
    reading = smart.measure(backlit)
    assert reading.faces >= 1 and .25 < reading.ev < 1.8, reading
    assert reading.ev > metering.measure(backlit)['CENTER'] + .5
    assert reading.ev > smart.measure(backlit, detect=False).ev + .5
    print('PASS off-centre backlit face', reading, metering.measure(backlit), flush=True)
    return backlit


def process(folder, backlit):
    stripes = np.full((256, 2048, 3), .06, np.float32)
    stripes[:, ::2] = .42
    readings = []
    for i, pixels in enumerate((stripes, stripes[:, ::-1])):
        path = folder / f'stripes{i}.exr'
        raw_backend._write_image(path, pixels, np.eye(3, dtype=np.float32))
        readings.append(smart.read(path, i, path.stat().st_size).ev)
    assert abs(readings[0]-readings[1]) < .01, readings
    path = folder / 'portrait.exr'
    raw_backend._write_image(path, backlit, np.eye(3, dtype=np.float32))
    image = bpy.data.images.load(str(path))
    try:
        ev = metering.exposure_ev('SMART', image)
        assert ev > .25
        image.pack()
        path.unlink()
        assert abs(metering.exposure_ev('SMART', image)-ev) < 1e-6
    finally:
        bpy.data.images.remove(image)
    source = folder / 'test.dng'
    source.write_bytes(gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes()))
    photo, created = catalog.add_photo(bpy.context, source)
    assert created
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    node = native_effects.effect_node(scene.compositor_effects[1])
    node.camera_input, node.look, node.white_balance = 'AUTO', 'NONE', 'CAMERA'
    node.exposure = .35
    catalog.ensure_full(bpy.context, photo)
    if compositor.uses_camera_adjustments(node):
        catalog.ensure_developer_full(bpy.context, photo, node)
    options = dict(tree_name=node.id_data.name, node_name=node.name)
    assert bpy.ops.blender_raw.smart_exposure(**options) == {'FINISHED'}
    assert not node.as_shot and node.meter_mode == 'SMART' and abs(node.exposure-.35) < 1e-6
    src = compositor._meter_image(node)
    measured = metering.exposure_ev('SMART', src)
    offset = node.node_tree.nodes['Meter Offset'].inputs[1]
    assert abs(offset.default_value-measured) < 1e-5
    # Drive the actual asynchronous analysis process in a background test.
    interactive = SimpleNamespace(app=SimpleNamespace(background=False), data=bpy.data)
    def poll():
        deadline = time.monotonic()+60
        while smart_preview.tick():
            assert time.monotonic() < deadline
            time.sleep(.05)
    try:
        with patch.object(smart_preview, 'bpy', interactive):
            node.auto_exposure = 'SMART'
            assert smart_preview.tick()
            node.auto_exposure = 'CENTER'
            previous = offset.default_value
            poll()
            assert offset.default_value == previous
            smart_preview.stop()
            node.auto_exposure = 'SMART'
            with patch.object(jobs, '_start', side_effect=OSError('worker unavailable')):
                poll()
            assert 'failed' in node.smart_status and offset.default_value == 0.
            node.auto_exposure = 'SMART'
            poll()
            assert abs(offset.default_value-measured) < 1e-5 and 'failed' not in node.smart_status
    finally:
        smart_preview.stop()

    with closing(oiio.ImageInput.open(bpy.path.abspath(src.filepath))) as reader:
        reference = reader.read_image(format=oiio.FLOAT)[..., :3]
    settings = scene.render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGB'
    out = folder/'exports'
    deadline = time.monotonic()+180
    try:
        # Reproduce /var -> /private/var on any POSIX runner. A relative
        # path that follows the symlink before folding '..' loses the meter.
        scratch = folder / 'private' / 'var'
        scratch.mkdir(parents=True)
        alias = folder / 'var'
        if os.name != 'nt':
            alias.symlink_to(scratch.resolve(), target_is_directory=True)
        else:
            alias = scratch
        with patch.object(tempfile, 'tempdir', str(alias)):
            jobs.start_export(bpy.context, [photo], out)
        req = json.loads((Path(jobs._export.worker_dir.name) / 'request.json').read_text(encoding='utf8'))
        snapshot = Path(req['snapshot'])
        assert snapshot == snapshot.resolve() and snapshot.parent.parent == scratch.resolve()
        while jobs.export_running():
            assert time.monotonic() < deadline, jobs.export_status()
            jobs._poll_export()
            time.sleep(.05)
        assert not jobs.export_details(), jobs.export_details()
    finally:
        jobs.cancel_export()
    with closing(oiio.ImageInput.open(str(out/'test.exr'))) as reader:
        actual = reader.read_image(format=oiio.FLOAT)
    np.testing.assert_allclose(actual, reference * 2**(measured+.35), rtol=2e-5, atol=2e-5)
    with patch.object(smart_preview, 'bpy', interactive):
        node.auto_exposure = 'SMART'
        assert smart_preview._pending
        bpy.data.node_groups.remove(node.node_tree, do_unlink=True)
        assert not smart_preview.tick()
        assert not smart_preview._pending
    print('PASS Smart Exposure packed, async, switch, one click, compensation and full export', measured)


with TemporaryDirectory() as temporary:
    process(Path(temporary), checks())
