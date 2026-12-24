# SPDX-License-Identifier: GPL-3.0-or-later
"""Editable portrait masks in the native preview, export and saved project.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/retouch_mask.py
Installed copy: omit --factory-startup and append -- --installed.
"""
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy
import sys

import bpy
import numpy as np
import OpenImageIO as oiio

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='photo_helpers')
adjustments, catalog, native = (helpers[key] for key in ('adjustments', 'catalog', 'native_effects'))
make_photo, render, close = (helpers[key] for key in ('make_photo', 'render', 'close'))
bake, detect, masks, retouch = (import_module(native.__package__ + '.' + module) for module in
                                ('film_bake', 'portrait_mask', 'retouch_mask', 'retouch_node'))


def stroke(mode, target, *points):
    # Pixel centres in the top-down double portrait. A six-pixel radius
    # keeps the test patches well inside each cheek.
    return dict(mode=mode, target=target, radius=6/1024, strength=1., hardness=.8,
                points=[[(x+.5)/1024, (y+.5)/512] for x, y in points])


def preview_pixels(folder, scene, node):
    """Capture a consumer of the live graph without rebaking Retouch."""
    folder.mkdir()
    root = node.id_data
    downstream = root.nodes.new('CompositorNodeExposure')
    root.links.new(node.outputs['Image'], downstream.inputs['Image'])
    try:
        path = bake._capture(scene, root, downstream, (), folder, mode='PREVIEW')
        return oiio.ImageBuf(str(path)).get_pixels(oiio.FLOAT)
    finally:
        root.nodes.remove(downstream)


def run(folder):
    rgb = oiio.ImageBuf(str(Path(__file__).with_name('fixtures') / 'astronaut.png')).get_pixels(oiio.FLOAT)
    portrait = np.ones((512, 512, 4), np.float32)
    portrait[..., :3] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    pixels = np.tile(portrait, (1, 2, 1))
    photo, scene = make_photo(folder, 'pair', pixels)
    effect = native.create_effect(scene, retouch.TYPE)
    node = native.effect_node(effect)
    output = effect.node_group.nodes['Effect Output'].inputs['Image']
    effect.node_group.links.new(node.outputs['Skin Mask'], output)

    path = folder / 'detection.exr'
    detect.process(photo.filepath, path)
    image = bpy.data.images.load(str(path), check_existing=False)
    retouch.configure_image(image, path)
    people = retouch.people(image)
    assert len(people) == 2 and people[0]['box'][2] < .5 < people[1]['box'][0]
    original = render(folder, 'all-faces', photo, scene)
    assert original[120, [212, 249, 724, 761], 0].min() > .95
    assert original[300, 124, 0] < .01

    # Selecting a single face works before a preview cache is bound and
    # with all image adjustments off. Only Skin Mask is consumed here.
    edits = masks.new(people)
    edits['weights'], edits['rest'] = [1., 0.], 0.
    retouch.set_edits(node, masks.encode(edits))
    assert node.node_tree.nodes[retouch.CACHE_NODE].image is None
    solo = render(folder, 'left-only', photo, scene)
    assert solo[120, 249, 0] > .95
    close(solo[:, 512:, :3], 0., 'second portrait excluded')

    # Even a stroke crossing both faces must only erase the selected face.
    # Add back one patch and use the global tool outside the face mesh.
    edits['weights'][1] = .25
    edits['strokes'] = [
        stroke('ERASE', 0, (212, 120), (761, 120)),
        stroke('ADD', 0, (212, 120)),
        stroke('ADD', -1, (124, 300)),
    ]
    text = masks.encode(edits)
    retouch.apply_result(node, image)
    retouch.set_edits(node, text)
    assert node.mask_edits == text
    painted = render(folder, 'painted', photo, scene)
    close(painted[120, 249, :3], 0., 'erased cheek')
    assert painted[120, 212, 0] > .95
    close(painted[120, [724, 761], 0], .25, 'per-face weight and brush isolation')
    assert painted[300, 124, 0] > .95 and painted[300, 636, 0] < .01
    close(painted[145, 223, :3], 0., 'mouth stays protected')
    node.selection = 'FACE'
    face = render(folder, 'face-only', photo, scene)
    close(face[120, [212, 249, 724, 761], :3], painted[120, [212, 249, 724, 761], :3],
          'switching areas preserves edits')
    node.selection = 'AUTO'

    # A linked Blender mask is still the outer limit, including hand additions.
    external = np.zeros_like(pixels)
    external[:256, :, 3] = .5
    limit = effect.node_group.nodes.new('CompositorNodeImage')
    limit.image = helpers['write_image'](folder / 'external.exr', external)
    effect.node_group.links.new(limit.outputs['Alpha'], node.inputs['Mask'])
    limited = render(folder, 'limited', photo, scene)
    # Independent detector passes write HALF. Allow half of its smallest
    # normal value for the 50% multiplier in feathered coverage.
    np.testing.assert_allclose(limited[..., :3], painted[..., :3] * external[..., 3:4],
                               atol=np.finfo(np.float16).tiny / 2, rtol=2e-5)
    close(limited[256:, :, :3], 0., 'linked Mask blocks additions outside its selection')
    effect.node_group.nodes.remove(limit)
    print('PASS individual selection, weights, scoped strokes, manual additions and linked Mask', flush=True)

    effect.node_group.links.new(node.outputs['Image'], output)
    node.whitening = 70
    corrected = render(folder, 'retouched', photo, scene)
    close(corrected[120, 249], pixels[120, 249], 'erased skin unchanged')
    assert corrected[120, 761, 1] > pixels[120, 761, 1] + .003
    assert corrected[300, 124, 1] > pixels[300, 124, 1] + .003
    close(corrected[..., 3], pixels[..., 3], 'alpha preserved')
    close(preview_pixels(folder / 'live', scene, node), corrected, 'live mask matches fresh export')

    # Gallery transfer keeps the recipe but starts with the recipient's own
    # detection. An ordinary duplicate within this photo keeps private edits.
    target, other_scene = make_photo(folder, 'single', portrait)
    target_image = target.image
    with bpy.context.temp_override(scene=scene):
        adjustments.copy(bpy.context, photo)
        assert adjustments.paste(bpy.context, [target]) == 1
        adjustments.clear()
    copied = native.effect_node(other_scene.compositor_effects['Retouch'])
    assert target.image == target_image and not copied.mask_edits and copied.whitening == 70
    assert copied.node_tree.nodes[retouch.CACHE_NODE].image is None
    shared = render(folder, 'pasted', target, other_scene)
    assert shared[120, 249, 1] > portrait[120, 249, 1] + .003
    close(shared[300, 124], portrait[300, 124], 'destination has no source strokes')
    duplicate = native.duplicate_effect(scene, effect)
    duplicate.enable_for_render = duplicate.enable_for_preview = False
    other = native.effect_node(duplicate)
    assert other.node_tree != node.node_tree and other.mask_edits == text
    retouch.set_edits(other, '')
    assert not other.mask_edits and node.mask_edits == text
    close(preview_pixels(folder / 'duplicate', scene, node), corrected, 'clearing a duplicate leaves preview intact')

    retouch.apply_result(node, None)
    blend = str(folder / 'edited.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=blend) == {'FINISHED'}
    photo = catalog.lookup_photo(None, 'pair')
    scene = photo.scene
    node = native.effect_node(scene.compositor_effects['Retouch'])
    assert node.mask_edits == text
    close(render(folder, 'reopened', photo, scene), corrected, 'saved edits survive a cold export')
    retouch.set_edits(node, '')
    assert not node.mask_edits and node.whitening == 70
    clean = render(folder, 'cleared', photo, scene)
    assert clean[120, 249, 1] > pixels[120, 249, 1] + .003
    close(clean[300, 124], pixels[300, 124], 'clearing edits restores unpainted area')
    print('PASS edited preview and export, paste, duplicate, save, reopen and clear', flush=True)


def no_detection(folder):
    # Manual additions must still work when the automatic selection is empty.
    # Use a smaller image to check normalized coordinates and top-down origin.
    pixels = np.tile([.5, .25, .15, 1.], (128, 256, 1)).astype(np.float32)
    photo, scene = make_photo(folder, 'blank', pixels)
    node = native.effect_node(native.create_effect(scene, retouch.TYPE))
    node.whitening = 70
    close(render(folder, 'empty', photo, scene), pixels, 'no skin on a solid chart')
    edits = masks.new([])
    edits['strokes'] = [stroke('ADD', -1, (257, 129))]
    text = masks.encode(edits)
    retouch.set_edits(node, text)
    result = render(folder, 'manual-only', photo, scene)
    assert result[32, 64, 1] > pixels[32, 64, 1] + .003
    close(result[64:], pixels[64:], 'manual brush at a different resolution')
    node.selection = 'COLOR'
    color = render(folder, 'color', photo, scene)
    assert color[96, 64, 1] > pixels[96, 64, 1] + .003
    assert node.mask_edits == text
    node.selection = 'AUTO'
    close(render(folder, 'manual-again', photo, scene), result, 'manual mask after Color Range')
    print('PASS manual selection without a detection and independent Color Range', flush=True)


if '--gpu' in sys.argv:
    assert not bpy.app.background, 'Use a real window for GPU compositor checks'
with TemporaryDirectory(prefix='photo-retouch-mask-') as temporary:
    bpy.context.scene.blender_raw.owner = True
    no_detection(Path(temporary))
    run(Path(temporary))
print('RETOUCH_MASK_PASS', flush=True)
if '--gpu' in sys.argv:
    bpy.context.preferences.use_preferences_save = False
    bpy.context.preferences.view.use_save_prompt = False

    def close_window():
        bpy.ops.wm.quit_blender()

    bpy.app.timers.register(close_window, first_interval=.5)
