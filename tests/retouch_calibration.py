# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the actual Natural button with beta.3 and a dual 10% reference.

blender -b --offline-mode --python-exit-code 1 -P tests/retouch_calibration.py -- --installed [sRGB photos ...]
Reports scene-linear EXR measurements. No network access or changes to the input files.
"""
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory

import bpy
import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import compositor, film_bake, native_effects, retouch_node

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='helpers')
KEYS = ('smoothing', 'texture', 'blemishes', 'wrinkles', 'even_tone', 'whitening', 'dark_circles')
PRESETS = {'old': (32, 90, 52, 25, 27, 15, 35), 'ten': (10, 85, 10, 0, 0, 0, 0), 'natural': None}


def log_luma(rgb):
    return np.log2(np.maximum(.001, rgb @ np.array([.2126, .7152, .0722], np.float32)))


def box(values, radius):
    size = 2*radius+1
    for _ in range(2):
        integral = np.pad(values, ((0, 0), (radius+1, radius)), mode='edge').cumsum(axis=1, dtype=np.float64)
        values = ((integral[:, size:] - integral[:, :-size])/size).T.astype(np.float32)
    return values


def contrast(y, region):
    narrow = box(y, 1)
    high, mid = (y-narrow)[region], (narrow-box(y, 5))[region]
    return np.array([np.sqrt((band**2).mean()) for band in (high, mid)])


def measure(folder, path):
    rgb = oiio.ImageBuf(str(path)).get_pixels(oiio.FLOAT)[..., :3]
    rgba = np.ones((*rgb.shape[:2], 4), np.float32)
    rgba[..., :3] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055)/1.055)**2.4)
    reference = rgba[..., :3]
    photo, source = helpers['make_photo'](folder, folder.name, rgba)
    effect = native_effects.create_effect(source, retouch_node.TYPE)
    scene = compositor.export_scene(source)
    compositor._set_dimensions(scene, photo, for_export=True)
    scene.render.image_settings.exr_codec = 'NONE'
    node = native_effects.effect_node(scene.compositor_effects[effect.name])
    node.smoothing = 1.  # Materialize a single detector map for every preset.
    stats = []
    with film_bake.prepared(scene, None, folder):
        image = node.node_tree.nodes[retouch_node.CACHE_NODE].image
        mask = oiio.ImageBuf(image.filepath).get_pixels(oiio.FLOAT)
        region = (mask[..., 0] >= .95) & (mask[..., 1] >= .95)
        outside = mask[..., 1] == 0.
        original = log_luma(reference)
        print('Photo', path.name, 'faces', image['retouch_faces'], 'pixels measured', int(region.sum()), flush=True)
        for label, preset in PRESETS.items():
            if preset:
                for key, value in zip(KEYS, preset, strict=True):
                    setattr(node, key, value)
            else:
                with bpy.context.temp_override(retouch_node=node):
                    assert bpy.ops.blender_raw.natural_retouch() == {'FINISHED'}
                assert tuple(getattr(node, k) for k in KEYS) == (8, 98, 10, 4, 8, 0, 10)
            target = folder / (label+'.exr')
            scene.render.filepath = str(target)
            assert 'FINISHED' in bpy.ops.render.render(scene=scene.name, write_still=True)
            data = oiio.ImageBuf(str(target)).get_pixels(oiio.FLOAT)
            assert data.shape == rgba.shape and np.isfinite(data).all() and (data[..., 3] == 1).all()
            rgb = data[..., :3]
            if outside.any():
                error = np.abs(rgb[outside]-reference[outside]).max()
                print(label, 'maximum outside', error, flush=True)
                assert error < 1e-5, (path, label, error)
            if region.any():
                y = log_luma(rgb)
                baseline = contrast(original, region)
                if baseline.min() > 0:
                    high, mid = 100 * contrast(y, region) / baseline
                    stats.append((high, mid, np.abs(y[region]-original[region]).mean()))
                    print(f'{label}   HF {high:.3f}%   MF {mid:.3f}%   absolute EV {stats[-1][-1]:.5f}', flush=True)
    bpy.data.scenes.remove(scene)
    bpy.data.scenes.remove(source)
    bpy.data.images.remove(photo.image)
    return stats


bpy.context.scene.blender_raw.owner = True
paths = [Path(p).resolve() for p in sys.argv[sys.argv.index('--installed')+1:]]
results = []
for path in paths or [Path(__file__).with_name('fixtures') / 'astronaut.png']:
    with TemporaryDirectory() as tmp:
        result = measure(Path(tmp), path)
        if result:
            results.append(result)
if results:
    print('Medians of', len(results), 'photos with measurable face detail')
    for name, row in zip(PRESETS, np.median(results, axis=0), strict=True):
        print(name, 'HF %, MF %, mean absolute EV', row)
print('RETOUCH_CALIBRATION_PASS', flush=True)
