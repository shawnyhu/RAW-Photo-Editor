# SPDX-License-Identifier: GPL-3.0-or-later
"""Retouch controls, rendered scene-linear pixels and private copies in Blender 5.3.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/retouch.py
Installed copy: omit --factory-startup and append -- --installed.
GPU FULL: omit -b and append -- --gpu.
"""
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy
import sys

import bpy
import numpy as np

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='photo_helpers')
adjustments, catalog, native_effects = (helpers[name] for name in ('adjustments', 'catalog', 'native_effects'))
make_photo, render, close = (helpers[name] for name in ('make_photo', 'render', 'close'))
retouch_node = import_module(native_effects.__package__ + '.retouch_node')


def chart():
    pixels = np.ones((192, 256, 4), np.float32)
    pixels[..., :3] = (.5, .25, .15)
    # Fine luminance texture above, alternating warm hues below.
    y, x = np.indices((96, 96))
    pixels[:96, :96, :3] *= (1 + .04 * (-1.) ** (x + y))[..., None]
    pixels[96:, :96, :3] = np.where((x % 4 < 2)[..., None], (.53, .24, .16), (.47, .26, .14))
    pixels[:64, 96:192, :3] = (.12, .055, .035)
    pixels[128:, 96:192, 3] = .25
    pixels[..., :3] *= pixels[..., 3:4]
    pixels[:48, 192:, :3] = (.05, .1, .7)
    pixels[48:96, 192:, :3] = (.3, .3, .3)
    pixels[96:144, 192:, :3] = (-.1, 2., .4)
    pixels[144:, 192:] = (.5, .25, .15, 0.)  # Hidden RGB
    return pixels


def values(node):
    return node.smoothing, node.whitening, node.even_tone


def run(folder):
    bpy.context.scene.blender_raw.owner = True
    pixels = chart()
    photo, scene = make_photo(folder, 'portrait', pixels)
    effect = native_effects.create_effect(scene, retouch_node.TYPE)
    node = native_effects.effect_node(effect)
    assert node.selection == 'AUTO'
    node.selection = 'COLOR'  # Deliberately test the manual color fallback on a synthetic chart.
    assert values(node) == (0, 0, 0)
    close(render(folder, 'neutral', photo, scene), pixels, 'default passthrough')

    node.smoothing = 100
    smooth = render(folder, 'smooth', photo, scene)
    texture = np.s_[16:80, 16:80, 1]
    assert smooth[texture].std() < pixels[texture].std() * .95, 'fine texture did not soften'
    close(smooth[63, 144], pixels[63, 144], 'dark edge protected from bright neighbour')
    close(smooth[128:, 144, :3], pixels[128:, 144, :3], 'opacity edge has no dark fringe')
    node.smoothing, node.whitening = 0, 100
    bright = render(folder, 'bright', photo, scene)
    for row in (32, 96):
        assert bright[row, 144, :3].mean() > pixels[row, 144, :3].mean(), 'skin did not brighten'
    close(bright[160, 144, :3], bright[96, 144, :3] * .25, 'whitening respects premultiplication')

    def color_spread(image):
        rgb = image[112:176, 16:80, :3]
        return (rgb[..., 0] / rgb[..., 1]).std()

    node.whitening, node.even_tone = 0, 100
    even = render(folder, 'tone', photo, scene)
    assert color_spread(even) < color_spread(pixels) * .95, 'local color variation did not decrease'
    weights = [.2126, .7152, .0722]
    close(even[..., :3] @ weights, pixels[..., :3] @ weights, 'tone preserves scene-linear luminance')
    node.smoothing, node.whitening, node.even_tone = 45, 55, 65
    effect.enable_for_render = False
    close(render(folder, 'disabled', photo, scene), pixels, 'render off')
    effect.enable_for_preview, effect.enable_for_render = False, True
    result = render(folder, 'combined', photo, scene)
    assert result[96, 144, 1] > pixels[96, 144, 1], 'preview off must not disable rendering'
    for image in (smooth, bright, even, result):
        close(image[..., 3], pixels[..., 3], 'unchanged alpha')
        close(image[:, 192:], pixels[:, 192:], 'non-skin and transparent pixels')

    node.inputs['Mask'].default_value = 0
    close(render(folder, 'zero-mask', photo, scene), pixels, 'manual exclusion')
    node.inputs['Mask'].default_value = .3
    output = effect.node_group.nodes['Effect Output'].inputs['Image']
    effect.node_group.links.new(node.outputs['Skin Mask'], output)
    selection = render(folder, 'selection', photo, scene)
    close(selection[[32, 96, 160], 144, :3], .3, 'mask independent of skin brightness and opacity')
    close(selection[:, 192:, :3], 0., 'non-skin mask')
    effect.node_group.links.new(node.outputs['Image'], output)
    node.inputs['Mask'].default_value = 1

    other_pixels = np.tile([.06, .12, .4, 1.], (31, 49, 1)).astype(np.float32)
    target, other_scene = make_photo(folder, 'background', other_pixels)
    original = target.image
    with bpy.context.temp_override(scene=scene):
        adjustments.copy(bpy.context, photo)
        assert adjustments.paste(bpy.context, [target]) == 1
        adjustments.clear()
    copied = native_effects.effect_node(other_scene.compositor_effects['Retouch'])
    assert target.image == original and copied.node_tree != node.node_tree
    assert values(copied) == (45, 55, 65)
    close(render(folder, 'pasted', target, other_scene), other_pixels, 'destination image and colors')
    copied.whitening = 10

    duplicate = native_effects.duplicate_effect(scene, effect)
    other = native_effects.effect_node(duplicate)
    assert other.node_tree != node.node_tree and values(other) == (45, 55, 65)
    scene.compositor_effects.active = effect
    with bpy.context.temp_override(scene=scene):
        assert bpy.ops.blender_raw.reset_native_effect(effect_name=duplicate.name) == {'FINISHED'}
    assert values(other) == (0, 0, 0) and values(node) == (45, 55, 65)

    path = str(folder / 'retouch.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path) == {'FINISHED'}
    photo = catalog.lookup_photo(None, 'portrait')
    target = catalog.lookup_photo(None, 'background')
    assert values(native_effects.effect_node(photo.scene.compositor_effects['Retouch'])) == (45, 55, 65)
    assert values(native_effects.effect_node(target.scene.compositor_effects['Retouch'])) == (45, 10, 65)
    close(render(folder, 'reopened', photo, photo.scene), result, 'saved private graph')
    check_whitening_bypass(folder, photo)


def check_whitening_bypass(folder, photo):
    node = native_effects.effect_node(photo.scene.compositor_effects['Retouch'])
    tree = node.node_tree
    tone = tree.nodes['Tone Repair'].inputs[1]
    selected = next(s for s in tree.nodes['Apply Selection'].inputs if s.enabled and s.name == 'B')

    def inputs():
        return tone.links[0].from_node.name, selected.links[0].from_node.name

    original = ('Whitening Correction', 'Bright Skin')
    assert node.whitening > 0 and inputs() == original
    with ExitStack() as stack:
        retouch_node.prepare_render(node, stack)
        assert inputs() == original
    node.whitening = 0
    reference = render(folder, 'zero-whitening', photo, photo.scene)
    try:
        with ExitStack() as stack:
            retouch_node.prepare_render(node, stack)
            assert inputs() == ('No Detection', 'Balance Color')
            actual = render(folder, 'zero-whitening-bypass', photo, photo.scene)
            close(actual, reference, 'bypass preserves color and alpha')
            raise RuntimeError('test interrupted render')
    except RuntimeError as error:
        assert str(error) == 'test interrupted render'
    assert inputs() == original
    node.id_data.animation_data_create()
    with ExitStack() as stack:
        retouch_node.prepare_render(node, stack)
        assert inputs() == original
    node.id_data.animation_data_clear()
    shared = node.id_data.nodes.new('CompositorNodeGroup')
    shared.node_tree = tree
    with ExitStack() as stack:
        retouch_node.prepare_render(node, stack)
        assert inputs() == original
    node.id_data.nodes.remove(shared)
    tree.links.new(tree.nodes['No Detection'].outputs[0], tone)
    with ExitStack() as stack:
        retouch_node.prepare_render(node, stack)
        assert inputs() == ('No Detection', 'Bright Skin')
    tree.links.new(tree.nodes['Whitening Correction'].outputs[0], tone)
    node.whitening = 55
    assert inputs() == original
    print('PASS zero-whitening pixels, restoration, animated, shared and custom graphs', flush=True)


def detail_controls(folder):
    # Known independent pore-scale detail, narrow crease, red mark, dark spot and bump.
    y, x = np.indices((300, 400))

    def bump(cx, cy, width):
        return np.exp(-((x-cx)**2 + (y-cy)**2) / width**2)

    base = np.array([.49, .24, .14])
    pixels = np.ones((300, 400, 4), np.float32)
    light = (1 + .04*(-1.)**(y+x) - .16*np.exp(-((y-100)/2)**2)
             + .09*bump(285, 225, 2.4) - .225*bump(100, 225, 3.8))
    pixels[..., :3] = base * light[..., None] + np.array([.075, -.041, -.015])*bump(200, 225, 3.5)[..., None]
    photo, scene = make_photo(folder, 'detail', pixels)
    node = native_effects.effect_node(native_effects.create_effect(scene, retouch_node.TYPE))
    node.selection = 'COLOR'
    weights = [.2126, .7152, .0722]
    region = np.s_[12:65, 40:90]
    original = pixels[..., :3] @ weights
    node.smoothing, node.texture = 100, 100
    kept = render(folder, 'preserve', photo, scene)[..., :3] @ weights
    node.texture = 0
    softened = render(folder, 'reduce', photo, scene)[..., :3] @ weights
    assert kept[region].std() > .90 * original[region].std()
    assert softened[region].std() < .4 * kept[region].std()
    assert kept[225, 100] > original[225, 100] + .015
    node.smoothing, node.wrinkles = 0, 100
    lines = render(folder, 'lines', photo, scene)[..., :3] @ weights
    assert lines[100, 35:87].mean() > original[100, 35:87].mean() + .01
    close(lines[region], original[region], 'fine lines leaves even texture intact')
    node.wrinkles, node.blemishes = 0, 100
    healed = render(folder, 'blemishes', photo, scene)[..., :3]
    assert healed[225, 100] @ weights > original[225, 100] + .03
    assert healed[225, 285] @ weights < original[225, 285] - .002
    assert abs(healed[225, 200, 0]/healed[225, 200, 1] - base[0]/base[1]) < .3
    node.blemishes, node.whitening = 0, 100
    tones = {}
    for tint in ('NATURAL', 'ROSE', 'COOL', 'WARM'):
        node.tint = tint
        result = render(folder, tint, photo, scene)[..., :3]
        tones[tint] = result[42, 20]
        if tint == 'NATURAL':
            assert result[225, 200, 0] / result[225, 200, 1] < 2.5
        close(tones[tint] @ weights, tones['NATURAL'] @ weights, 'tint preserves brightness')
    assert tones['ROSE'][0] > tones['NATURAL'][0]
    assert tones['COOL'][2] > tones['NATURAL'][2] > tones['WARM'][2]
    with bpy.context.temp_override(retouch_node=node):
        assert bpy.ops.blender_raw.natural_retouch() == {'FINISHED'}
    assert (node.smoothing, node.texture, node.blemishes, node.wrinkles) == (8, 98, 10, 4)
    assert (node.even_tone, node.whitening, node.dark_circles, node.tint) == (8, 0, 0, 'NATURAL')
    retouch_node.reset(node)
    assert node.texture == 85 and node.selection == 'AUTO' and not retouch_node.enabled(node)
    print('PASS frequency separation, spot repair, fine lines, color correction and tints', flush=True)


def cropped_domain():
    crop_node = import_module(native_effects.__package__ + '.crop_node')
    scene = bpy.data.scenes.new('Cropped Portrait')
    crop = native_effects.create_effect(scene, crop_node.TYPE)
    native_effects.effect_node(crop).preset = 'SQUARE'
    native_effects.create_effect(scene, helpers['levels_node'].TYPE)
    native_effects.create_effect(scene, retouch_node.TYPE)
    for mode in ('PREVIEW', 'RENDER'):
        assert crop_node.terminal_dimensions(scene, 256, 192, mode) == (192, 192)
    bpy.data.scenes.remove(scene)


if '--gpu' in sys.argv:
    assert not bpy.app.background, 'Use a real window for GPU compositor checks'
cropped_domain()
with TemporaryDirectory(prefix='photo-retouch-') as temporary:
    run(Path(temporary))
    detail_controls(Path(temporary))
print('RETOUCH_PASS', flush=True)
if '--gpu' in sys.argv:
    # Rendering after reopening can mark this temporary test file as modified.
    bpy.context.preferences.use_preferences_save = False
    bpy.context.preferences.view.use_save_prompt = False
    bpy.ops.wm.quit_blender()
