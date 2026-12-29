# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the old four-reduction graph with new Auto Level and check scope order.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/levels_reductions.py
Installed extension: omit --factory-startup and append -- --installed.
GPU FULL and actual AUTO Viewer: omit -b, add --enable-event-simulate and append --gpu.
"""
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='levels_helpers')
math, levels, effects = (helpers[k] for k in ('levels_math', 'levels_node', 'native_effects'))


def scopes():
    random = np.random.default_rng(853)
    image = random.random((513, 1025, 4), dtype=np.float32)
    image[..., 3] = 1.
    for low, high in ((0., .83), (1.1, 4.), (-2., -.1), (-1., 2.), (.37, .37)):
        a = image.copy()
        a[..., :3] = low + a[..., :3] * (high - low)
        assert math._opaque_bounds(a.reshape(-1, 4)) is not None
        compare_scopes(a)
    image[0, 0, :3] = [-0., 0., -0.]
    compare_scopes(image)
    image[2, 13, :3] = np.nan, .27, np.inf
    image[-1, -1, 3] = .3
    image[1, 9, 3] = 0.
    for data in (image, image[::3, ::-1], image.transpose(1, 0, 2), image.astype(np.float64)):
        compare_scopes(data)
    with patch.object(math, '_BLOCK_PIXELS', 13):
        compare_scopes(image[:8, :121])  # even rows wider than one block


def compare_scopes(a):
    for flip in (False, True):
        for limit in (1, 23, None):
            with patch.object(math, '_opaque_bounds', return_value=None):
                original = math.analyze(np.ascontiguousarray(a[::-1] if flip else a), limit)
            sample = math.analyze(a, limit, flip_y=flip)
            assert (sample.width, sample.height, sample.count) == (original.width, original.height, original.count)
            for field in ('low', 'high', 'values', 'rgb'):
                expected = np.asarray(getattr(original, field))
                actual = np.asarray(getattr(sample, field))
                assert actual.shape == expected.shape and actual.dtype == expected.dtype
                assert actual.tobytes() == expected.tobytes(), (field, flip, limit)
            assert not np.shares_memory(a, sample.rgb)


def restore_legacy(tree):
    # Only the test graph gets these two image-wide passes. The named nodes
    # and socket choices are those of the beta.8 template.
    assert sum(n.bl_idname == 'CompositorNodeLevels' for n in tree.nodes) == 2
    for kind, opposite in (('Minimum', 'Maximum'), ('Maximum', 'Minimum')):
        reduction = tree.nodes.new('CompositorNodeLevels')
        reduction.name = reduction.label = 'Unmasked ' + kind
        reduction.inputs['Channel'].default_value = 'Red'
        tree.links.new(tree.nodes[kind + ' RGB'].outputs[0], reduction.inputs['Image'])
        mask = tree.nodes['Mask ' + opposite]
        a = next(s for s in mask.inputs if s.enabled and s.name == 'A')
        assert not a.is_linked and a.default_value == float(kind == 'Maximum')
        tree.links.new(reduction.outputs[kind], a)
    assert not levels.upgrade_tree(tree)  # leave existing graphs alone


def fixtures():
    rng = np.random.default_rng(1265)
    image = rng.random((32, 127, 4), dtype=np.float32)
    image[..., 3] = 1.
    for name, low, high in (('opaque', .025, .84), ('hdr', -.8, 13.), ('negative', -4., -.05),
                            ('superwhite', 2., 8.), ('flat', .33333, .33333),
                            ('near-black', .0002, .07), ('alpha', .1, .71)):
        rgba = image.copy()
        rgba[..., :3] = low + rgba[..., :3] * (high - low)
        if name != 'opaque':
            rgba[1::4, :, 3] = .25
            rgba[..., :3] *= rgba[..., 3:]
            rgba[2, :3] = [8., -9., 0., 0.]
        if name == 'alpha':
            eps = np.float32(math.ALPHA_EPSILON)
            rgba[3, :3, 3] = np.nextafter(eps, np.float32(0)), eps, np.nextafter(eps, np.float32(1))
            rgba[3, :3, :3] = rgba[3, :3, 3:] * .012
        yield name, rgba
    image[..., 3] = 0
    yield 'hidden', image


def full_precision():
    with TemporaryDirectory(prefix='levels-reductions-') as temporary:
        folder = Path(temporary)
        bpy.context.scene.blender_raw.owner = True
        for name, rgba in fixtures():
            photo, scene = helpers['make_photo'](folder, name, rgba)
            node = effects.effect_node(effects.create_effect(scene, levels.TYPE))
            current = helpers['render'](folder, name + '-new', photo, scene)
            restore_legacy(node.node_tree)
            previous = helpers['render'](folder, name + '-old', photo, scene)
            np.testing.assert_array_equal(previous.view(np.uint32), current.view(np.uint32), err_msg=name)
            print('PASS Auto Level FULL', name, flush=True)


def half_precision():
    # An AUTO final render still uses full precision. Exercise Blender's
    # actual GPU Viewer and read each completed frame back as float32.
    from importlib import import_module
    gallery = import_module(levels.__package__ + '.gallery')
    window = bpy.context.window_manager.windows[0]
    window.event_simulate(type='ESC', value='PRESS')
    window.event_simulate(type='ESC', value='RELEASE')
    yield
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        assert bpy.ops.blender_raw.new_workspace() == {'FINISHED'}
    while not window.screen.get('photo_editor_navigation_default') or gallery._timers:
        yield
    scene = window.scene
    pixels = np.ones((48, 512, 4), np.float32)
    pixels[..., :3] = .0002 + .83 * np.linspace(0, 1, 512, dtype=np.float32)[None, :, None] ** 3
    pixels[6::7, :, 3] = .25
    pixels[..., :3] *= pixels[..., 3:]
    pixels[7:15, 10:30] = 0.
    image = bpy.data.images.new('Levels comparison', width=512, height=48, alpha=True, float_buffer=True)
    image.pixels.foreach_set(pixels.ravel())
    image.pack()
    image.colorspace_settings.name = 'Linear Rec.709'
    image.alpha_mode = 'PREMUL'
    source = effects.create_effect(scene, effects.CUSTOM_TYPE).node_group
    reader = source.nodes.new('CompositorNodeImage')
    reader.image = image
    source.links.new(reader.outputs['Image'], source.nodes['Effect Output'].inputs['Image'])
    effect = effects.create_effect(scene, levels.TYPE)
    scene.compositor_effects.active = effect
    for _ in range(4):
        yield
    reference = helpers['reference'](pixels)
    images = []
    for legacy in (False, True):
        if legacy:
            restore_legacy(effects.effect_node(effect).node_tree)
        yield from helpers['viewer_pixels_matches'](scene, reference)
        data = np.empty(pixels.size, np.float32)
        helpers['compositor'].viewer_image().pixels.foreach_get(data)
        images.append(data)
    np.testing.assert_array_equal(images[0].view(np.uint32), images[1].view(np.uint32))
    print('PASS Auto Level GPU AUTO Viewer bitwise equality', flush=True)


scopes()
print('PASS exact histogram samples and endpoints in both row orders', flush=True)
full_precision()
if '--gpu' in sys.argv:
    import os
    import time
    import traceback
    assert not bpy.app.background
    steps = half_precision()
    deadline = time.monotonic() + 120

    def tick():
        try:
            assert time.monotonic() < deadline
            next(steps)
            return .08
        except StopIteration:
            bpy.ops.wm.quit_blender()
        except BaseException:
            traceback.print_exc()
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(1)

    bpy.app.timers.register(tick, first_interval=.5, persistent=True)
