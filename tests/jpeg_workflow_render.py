# SPDX-License-Identifier: GPL-3.0-or-later
"""Benchmark complete installed six-card JPEG exports, including real film and Retouch.

blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed
Use --width 4242 --repeat 3 --icc for a 12 MP JPEG with an embedded RGB profile. The default 1536 x 1024 workload keeps
hosted software Vulkan runners practical. Time in the export worker includes
development, compositing, JPEG output and metadata, excluding Blender startup,
snapshot, Gallery previews, chart construction and verification. The first
export can compile shaders. Compare runs on the same host, not across systems.
--verify-float hashes the native RGBA result before EXR and JPEG encoding.
Time spent hashing is excluded from both reported durations.
"""
from argparse import ArgumentParser
from contextlib import closing
import hashlib
import json
from pathlib import Path
import platform
import runpy
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tomllib
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default import raw_photo_editor as addon
from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, crop_geometry, crop_node, film_bake, film_node, levels_node,
    native_effects as effects, retouch_node, spektrafilm_engine as engine, worker,
)


def make_chart(path, width, height, icc):
    # Textured asymmetric ramp with a flat mid-gray patch for Eterna color drift.
    y, x = np.ogrid[:height, :width]
    level = 22 + 211 * x // width + (3*x + 5*y) % 13 - 6
    pixels = np.empty((height, width, 3), dtype=np.uint8)
    pixels[..., 0] = level + 12
    pixels[..., 1] = level - 3
    pixels[..., 2] = level - 12
    pixels[height//3:2*height//3, width//3:2*width//3] = 128
    spec = oiio.ImageSpec(width, height, 3, oiio.UINT8)
    spec.attribute('CompressionQuality', 95)
    if icc:
        profile = runpy.run_path(str(Path(__file__).with_name('raster_pixels.py')))['profile_data'](False)
        spec.attribute('ICCProfile', oiio.TypeDesc(f'uint8[{len(profile)}]'), profile)
    with closing(oiio.ImageOutput.create(str(path))) as out:
        assert out.open(str(path), spec) and out.write_image(pixels), out.geterror()
    if icc:
        with closing(oiio.ImageInput.open(str(path))) as source:
            assert bytes(source.spec().getattribute('ICCProfile')) == profile


def setup(path):
    photo, _ = catalog.add_photo(bpy.context, path)
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    with bpy.context.temp_override(scene=scene):
        assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
        stack = scene.compositor_effects
        assert [card.node_group[effects.KIND_TAG] for card in stack] == [
            compositor.READER_TYPE, compositor.DEVELOPER_TYPE, retouch_node.TYPE,
            crop_node.TYPE, film_node.FILM_TYPE, levels_node.TYPE]
        assert all(card.enable_for_render for card in stack)
        effects.set_input_value(stack[1], 'Exposure', -.25)
        retouch, transform, film, levels = map(effects.effect_node, stack[2:])
        retouch.selection = 'AUTO'
        retouch.smoothing, retouch.texture = 8, 98
        transform.orientation = crop_geometry.ACTIONS['FLIP_X']
        film_node.apply_stock_defaults(film, 'fujifilm_eterna_250')
        film.grain_model = 'Production'  # Explicit on beta.3 for the same workload.
        film.grain = True
        levels.auto_level = True
        assert retouch_node.enabled(retouch) and film_node.recipe(film)['grain_model'] == 1
    scene.render.compositor_device = 'CPU'
    scene.render.compositor_precision = 'FULL'
    settings = scene.render.image_settings
    settings.file_format, settings.color_mode, settings.quality = 'JPEG', 'RGB', 95
    return photo


def check_image(path, width, height, baseline):
    with closing(oiio.ImageInput.open(str(path))) as source:
        pixels = source.read_image(format=oiio.UINT8)
    assert pixels.shape == (height, width, 3), pixels.shape
    # The horizontal flip must move the bright end of the ramp to the left.
    contrast = pixels[:, :width//5].mean() - pixels[:, -width//5:].mean()
    middle = pixels[height*2//5:height*3//5, width*2//5:width*3//5]
    rgb = middle.mean(axis=(0, 1))
    if not baseline:
        assert contrast > 50, contrast
        assert 30 < rgb.mean() < 225 and np.ptp(rgb) < 25, rgb
    return dict(gray_rgb=rgb.round(2).tolist(), contrast=round(float(contrast), 2),
                sha256=hashlib.sha256(pixels).hexdigest())


def export(folder, photo, index, batch):
    dest = folder / f'out-{index}.jpg'
    report = folder / f'report-{index}.jsonl'
    item = dict(name=photo.name, uid=photo.uid, path=str(dest))
    request = dict(items=[item], report=str(report), bindings={}, staging=str(folder), format_override='')
    process = film_bake._process
    render = engine.render_rgba
    timings = {}
    native = {}
    verify_seconds = 0

    def timed_render(*values, **kwargs):
        nonlocal verify_seconds
        start = perf_counter()
        result = render(*values, **kwargs)
        native['film_seconds'] = round(perf_counter() - start, 4)
        if args.verify_float:
            start = perf_counter()
            assert result.dtype == np.float32 and result.shape[-1] == 4
            native['film_sha256'] = hashlib.sha256(result).hexdigest()
            verify_seconds = perf_counter() - start
        return result

    def timed_process(scene, root, node, *args, **kwargs):
        start = perf_counter()
        result = process(scene, root, node, *args, **kwargs)
        timings[node.bl_idname] = round(perf_counter() - start, 4)
        return result

    # Time the actual production paths. The film pass includes capturing the
    # upstream compositor result. No preview buffers or mocked pixels are used.
    before = batch.created + batch.reused
    with patch.object(film_bake, '_process', timed_process), patch.object(engine, 'render_rgba', timed_render):
        start = perf_counter()
        worker._export_items(request, addon, batch)
        elapsed = perf_counter() - start
    result = json.loads(report.read_text(encoding='utf-8').splitlines()[-1])
    assert result.get('ok'), result
    assert list(timings) == [retouch_node.TYPE, film_node.FILM_TYPE], timings
    assert batch.created + batch.reused == before + 1
    assert 'film_seconds' in native
    return dest, dict(seconds=round(elapsed - verify_seconds, 4), retouch_mask=timings[retouch_node.TYPE],
                      capture_and_film=round(timings[film_node.FILM_TYPE] - verify_seconds, 4), **native)


def benchmark(folder, width, repeat, icc):
    height = round(width * 2 / 3)
    source = folder / 'chart.jpg'
    make_chart(source, width, height, icc)
    version = tomllib.loads(Path(addon.__file__).with_name('blender_manifest.toml').read_text(
        encoding='utf-8'))['version']
    photo = setup(source)
    runs = []
    with engine.export_session() as batch:
        for index in range(repeat):
            path, timing = export(folder, photo, index, batch)
            # beta.3 has the known Eterna channel error. Report its measurements
            # without treating it as a passing candidate or a pixel reference.
            stats = check_image(path, width, height, version == '1.4.0-beta.3')
            runs.append(timing | stats)
            print('JPEG_WORKFLOW_RUN', index + 1, json.dumps(runs[-1]), flush=True)
    seconds = [run['seconds'] for run in runs]
    result = dict(version=version, blender=bpy.app.version_string, system=platform.system(),
                  machine=platform.machine(), width=width, height=height, quality=95, icc=icc,
                  film='fujifilm_eterna_250', grain='Production', runs=runs,
                  median_seconds=median(seconds), warm_median_seconds=median(seconds[1:]) if repeat > 1 else None)
    print('JPEG_WORKFLOW_RESULT', json.dumps(result), flush=True)


parser = ArgumentParser(description=__doc__)
parser.add_argument('--installed', action='store_true')
parser.add_argument('--icc', action='store_true')
parser.add_argument('--verify-float', action='store_true')
parser.add_argument('--width', type=int, default=1536)
parser.add_argument('--repeat', type=int, default=3)
args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
assert args.width >= 192 and args.repeat >= 1
assert bpy.app.background and not catalog.library(bpy.context).photos
assert not engine.backend_error(), engine.backend_error()
with TemporaryDirectory(prefix='jpg-six-') as root:
    with patch.object(catalog, 'cache_dir', return_value=Path(root)):
        benchmark(Path(root), args.width, args.repeat, args.icc)
