# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare Smart, Global and Center on a local RAW with no external services.

blender -b --offline-mode --python-exit-code 1 -P tests/smart_exposure_raw.py -- photo.dng [--export]
SMART_RAW counts excursions above linear 1 before the display transform. With
--export, SMART_PNG counts saturated pixels in actual temporary 16-bit exports.
"""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import time

import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import metering, raw_backend, smart_exposure


def compare(source, path, preview):
    raw_backend.decode(str(source), str(path), dict(camera_input='AUTO', look='NONE',
                                                 preview=preview, white_balance='CAMERA',
                                                 temporary_output=True))
    meters = metering._read_exr(path)
    reading = smart_exposure.read(str(path), path.stat().st_mtime_ns, path.stat().st_size)
    meters = dict(AsShot=0., Global=meters['GLOBAL'], Center=meters['CENTER'], Smart=reading.ev)
    highs = dict.fromkeys(meters, 0)
    with closing(oiio.ImageInput.open(str(path))) as reader:
        spec = reader.spec()
        for y in range(0, spec.height, 64):
            rows = reader.read_scanlines(0, 0, y, min(y+64, spec.height), 0, 0, 3, oiio.FLOAT)
            maximum = rows.max(axis=2)
            for mode, ev in meters.items():
                highs[mode] += int(np.count_nonzero(maximum*2**ev > 1.))
        print('SMART_RAW', json.dumps(dict(size=[spec.width, spec.height], ev=meters, basis=reading.basis,
                                           faces=reading.faces, above_one_percent={
                                               k: 100*v/(spec.width*spec.height) for k, v in highs.items()})),
              flush=True)


def render(source, directory):
    import bpy
    from bl_ext.user_default.raw_photo_editor import catalog, compositor, jobs, scene_pipeline

    original = directory / ('photo' + source.suffix)
    shutil.copyfile(source, original)
    photo, created = catalog.add_photo(bpy.context, original)
    assert created
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    node = next(n for _, n, _ in scene_pipeline.node_instances(scene, compositor.DEVELOPER_TYPE))
    node.camera_input, node.look, node.white_balance = 'AUTO', 'NONE', 'CAMERA'
    node.exposure = 0.
    settings = scene.render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'PNG', '16', 'RGB'
    settings.compression = 5
    for mode in ('AS_SHOT', 'GLOBAL', 'CENTER', 'SMART'):
        node.auto_exposure = mode
        out = directory / mode
        deadline = time.monotonic() + 600
        try:
            jobs.start_export(bpy.context, [photo], out)
            while jobs.export_running():
                assert time.monotonic() < deadline, jobs.export_status()
                jobs._poll_export()
                time.sleep(.05)
            assert not jobs.export_details(), jobs.export_details()
        finally:
            jobs.cancel_export()
        with closing(oiio.ImageInput.open(str(out/'photo.png'))) as reader:
            spec = reader.spec()
            assert spec.nchannels == 3 and str(spec.format) == 'uint16'
            any_clip = white = 0
            for y in range(0, spec.height, 64):
                rows = reader.read_scanlines(0, 0, y, min(y+64, spec.height), 0, 0, 3, oiio.UINT16)
                full = rows == 65535
                any_clip += int(np.count_nonzero(full.any(axis=-1)))
                white += int(np.count_nonzero(full.all(axis=-1)))
            scale = 100./(spec.height*spec.width)
            print('SMART_PNG', json.dumps(dict(mode=mode, size=[spec.width, spec.height],
                  view=scene.view_settings.view_transform, display=scene.display_settings.display_device,
                  any_channel_percent=any_clip*scale, white_percent=white*scale)), flush=True)


args = sys.argv[sys.argv.index('--')+1:]
for filename in (arg for arg in args if arg != '--export'):
    with TemporaryDirectory() as directory:
        for preview in (True, False):
            path = Path(directory) / f'{int(preview)}.exr'
            compare(Path(filename).resolve(), path, preview)
            path.unlink()
        if '--export' in args:
            render(Path(filename).resolve(), Path(directory))
