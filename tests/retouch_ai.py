# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline portrait masks and native Retouch exports in Blender 5.3.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/retouch_ai.py
Installed copy: omit --factory-startup and append -- --installed.
"""
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy
import sys
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='photo_helpers')
adjustments, native_effects = helpers['adjustments'], helpers['native_effects']
make_photo, render, close = (helpers[name] for name in ('make_photo', 'render', 'close'))
portrait_mask = import_module(native_effects.__package__ + '.portrait_mask')
retouch_node = import_module(native_effects.__package__ + '.retouch_node')

# Hand-picked (row, column) locations in the original top-down NASA photo.
CHEEK = np.s_[118:123, 247:252]
NECK = np.s_[177:180, 202:205]
UNDER_EYES = ([109, 111], [203, 246])
# Both eyes, smile, orange suit, background and hair.
PROTECTED = ([101, 103, 145, 300, 100, 48], [202, 247, 223, 124, 330, 229])


def masks(rgb, warm):
    face, combined, under_eyes, count = portrait_mask.masks(rgb)
    assert count == 1
    for channel in (face, combined, under_eyes):
        assert channel.shape == rgb.shape[:2] and np.isfinite(channel).all()
    for skin in (face, combined):
        assert skin[CHEEK].mean() > .8 and skin[PROTECTED].max() < .05
    assert face[NECK].mean() < .05 and combined[NECK].mean() > .8
    assert under_eyes[UNDER_EYES].min() > .5 and under_eyes[PROTECTED].max() < .05

    # Two small faces within a single frame must have distinct regions of coverage.
    pair = np.tile(rgb[::4, ::4], (1, 2, 1))
    face, combined, _, count = portrait_mask.masks(pair)
    assert count == 2
    for x in (62, 190):
        assert face[30, x] > .5 and combined[30, x] > .5
    face, combined, under_eyes, count = portrait_mask.masks(warm)
    assert count == 0 and max(face.max(), combined.max(), under_eyes.max()) < .01
    print('PASS portrait skin, neck, eyes, two distant faces and warm non-portrait', flush=True)


def linear_rgba(rgb):
    rgba = np.ones((*rgb.shape[:2], 4), np.float32)
    rgba[..., :3] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    return rgba


def mask_precision(folder):
    # Compare with the original full-frame double-precision prefix sums.
    rng = np.random.default_rng(471)
    for shape, radius in (((1, 65), 2), ((129, 127), 11), ((130, 257), 3)):
        source = rng.random(shape, dtype=np.float32)[:, ::-1]
        expected = source
        width = 2 * radius + 1
        for _ in range(2):
            padded = np.pad(np.ascontiguousarray(expected), ((0, 0), (radius+1, radius)), mode='edge')
            sums = padded.cumsum(axis=1, dtype=np.float64)
            expected = ((sums[:, width:] - sums[:, :-width]) / width).astype(np.float32).T
        assert portrait_mask._mean(source, radius).tobytes() == expected.tobytes()

    # A face count of zero cannot rule out body skin. Even a single faint
    # nonzero sample in the final row of any channel must keep the output.
    src, dst = folder / 'opaque.exr', folder / 'empty.exr'
    assert oiio.ImageBuf(np.ones((65, 9, 4), np.float32)).write(str(src), oiio.FLOAT)
    channels = np.zeros((3, 65, 9), np.float32)
    with patch.object(portrait_mask, '_analyze', return_value=(*channels, [], .3)):
        assert portrait_mask.process(src, dst, omit_empty=True) is False and not dst.exists()
        portrait_mask.process(src, dst)
        assert dst.is_file()
        for i in range(3):
            channels.fill(0)
            channels[i, -1, -1] = 2**-12
            path = folder / f'nonempty-{i}.exr'
            assert portrait_mask.process(src, path, omit_empty=True) is None and path.is_file()
        channels[0, 0, 0] = np.nan
        with np.testing.assert_raises(RuntimeError):
            portrait_mask.process(src, dst, omit_empty=True)
    print('PASS identical guided-filter scans and exact three-channel empty-mask detection', flush=True)


def exports(folder, pixels, background):
    bpy.context.scene.blender_raw.owner = True
    photo, scene = make_photo(folder, 'portrait', pixels)
    effect = native_effects.create_effect(scene, retouch_node.TYPE)
    node = native_effects.effect_node(effect)
    assert node.selection == 'AUTO'
    # With all adjustments off the mask output is still a usable dependency.
    target_socket = effect.node_group.nodes['Effect Output'].inputs['Image']
    effect.node_group.links.new(node.outputs['Skin Mask'], target_socket)
    mask = render(folder, 'mask-only', photo, scene)
    assert mask[CHEEK][..., 0].mean() > .8
    close(mask[PROTECTED][:, :3], 0., 'protected mask output')
    effect.node_group.links.new(node.outputs['Image'], target_socket)
    node.whitening = 65
    auto = render(folder, 'automatic', photo, scene)
    for area in (CHEEK, NECK):
        assert auto[area][..., :3].mean() > pixels[area][..., :3].mean() + .005
    close(auto[PROTECTED], pixels[PROTECTED], 'facial features and background')
    close(auto[..., 3], pixels[..., 3], 'alpha')

    node.inputs['Mask'].default_value = 0.
    close(render(folder, 'manual-mask', photo, scene), pixels, 'zero mask overrides automatic selection')
    node.inputs['Mask'].default_value = 1.
    node.selection = 'FACE'
    face = render(folder, 'face-only', photo, scene)
    close(face[CHEEK], auto[CHEEK], 'face remains selected')
    close(face[NECK], pixels[NECK], 'face-only excludes neck')

    # Seed a real Blender image reference and stale status before copying. The
    # recipient should keep the slider and compute its own mask from its own image.
    node.selection = 'AUTO'
    cache = bpy.data.images.new('Portrait preview mask', width=512, height=512, float_buffer=True)
    retouch_node.apply_result(node, cache)
    node.status = 'Portrait preview'
    target, other_scene = make_photo(folder, 'warm-background', background)
    with bpy.context.temp_override(scene=scene):
        adjustments.copy(bpy.context, photo)
        assert adjustments.paste(bpy.context, [target]) == 1
        adjustments.clear()
    copied = native_effects.effect_node(other_scene.compositor_effects['Retouch'])
    assert copied.selection == 'AUTO' and copied.whitening == 65
    assert not copied.status and copied.node_tree.nodes[retouch_node.CACHE_NODE].image is None
    assert node.node_tree.nodes[retouch_node.CACHE_NODE].image == cache
    close(render(folder, 'warm-auto', target, other_scene), background, 'no skin in warm background')
    copied.selection = 'COLOR'
    color = render(folder, 'warm-color', target, other_scene)
    assert color[..., :3].mean() > background[..., :3].mean() + .005
    print('PASS native AUTO and FACE exports, manual mask, pasted cache isolation and Color Range', flush=True)


def eye_correction(folder, pixels):
    # Known cool shadows below both eyes. Measure recovery against the original.
    y, x = np.indices(pixels.shape[:2])
    cast = pixels.copy()
    for cy, cx in zip(*UNDER_EYES):
        falloff = np.exp(-(((x-cx)/6)**2 + ((y-cy)/3)**2))
        cast[..., :3] *= 1 - falloff[..., None] * [.48, .46, .21]
    photo, scene = make_photo(folder, 'under-eyes', cast)
    node = native_effects.effect_node(native_effects.create_effect(scene, retouch_node.TYPE))
    node.dark_circles = 100
    recovered = render(folder, 'corrected', photo, scene)
    diff = np.abs(recovered[UNDER_EYES] - pixels[UNDER_EYES]).sum(axis=1)
    original = np.abs(cast[UNDER_EYES] - pixels[UNDER_EYES]).sum(axis=1)
    assert (diff < .65 * original).all(), (diff, original)
    close(recovered[PROTECTED], cast[PROTECTED], 'eyes, lips and non-skin stay intact')
    close(recovered[NECK], cast[NECK], 'eye correction stays local')
    node.dark_circles, node.whitening = 0, 100
    lifted = render(folder, 'intelligent-lift', photo, scene)
    # Whitening alone should recover more than the maximum global midtone
    # boost at these pixels, and lessen the blue cast relative to green.
    assert (lifted[UNDER_EYES][:, 1] / cast[UNDER_EYES][:, 1] > 1.55).all()
    assert (lifted[UNDER_EYES][:, 2] / lifted[UNDER_EYES][:, 1] < .95).all()
    close(lifted[PROTECTED], cast[PROTECTED], 'whitening respects features')
    print('PASS targeted under-eye shadow and color recovery', flush=True)


if '--gpu' in sys.argv:
    assert not bpy.app.background, 'Use a real window for GPU compositor checks'
fixture = Path(__file__).with_name('fixtures') / 'astronaut.png'
rgb = oiio.ImageBuf(str(fixture)).get_pixels(oiio.FLOAT)
assert rgb.shape == (512, 512, 3)
warm = np.tile([.735, .537, .424], (256, 256, 1)).astype(np.float32)
masks(rgb, warm)
with TemporaryDirectory(prefix='photo-retouch-ai-') as temporary:
    mask_precision(Path(temporary))
    exports(Path(temporary), linear_rgba(rgb), linear_rgba(warm))
    eye_correction(Path(temporary), linear_rgba(rgb))
print('RETOUCH_AI_PASS', flush=True)
if '--gpu' in sys.argv:
    bpy.context.preferences.use_preferences_save = False
    bpy.context.preferences.view.use_save_prompt = False
    def close_window():
        bpy.ops.wm.quit_blender()

    bpy.app.timers.register(close_window, first_interval=.5)
