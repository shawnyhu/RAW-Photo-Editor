# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender test for Transform actions on asymmetric, odd-sized HDR data."""
from contextlib import closing, ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import catalog, compositor, crop_editor, crop_node, native_effects


def orient(node, action):
    assert bpy.ops.blender_raw.orient(tree_name=node.id_data.name, node_name=node.name,
                                      action=action) == {'FINISHED'}


def expected_view(arr, action):
    return {'CW': np.rot90(arr, -1), 'CCW': np.rot90(arr),
            'FLIP_X': arr[:, ::-1], 'FLIP_Y': arr[::-1]}[action]


def run(folder):
    width, height = 109, 82
    y, x = np.indices((height, width))
    chart = np.stack(((x+.5)/width, (y+.5)/height, 1.5+(x+y)%2, .5+.5*(x%2)), axis=2).astype(np.float32)
    src = folder / 'chart.exr'
    with closing(oiio.ImageOutput.create(str(src))) as writer:
        assert writer.open(str(src), oiio.ImageSpec(width, height, 4, oiio.FLOAT))
        assert writer.write_image(chart)
    image = bpy.data.images.load(str(src))
    image.colorspace_settings.name = 'Linear Rec.709'
    scene = bpy.context.scene
    scene.render.compositor_device = 'CPU'
    scene.render.compositor_precision = 'FULL'
    settings = scene.render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGBA'
    photo = catalog.library(bpy.context).photos.add()
    photo.uid, photo.name, photo.image = 'test-transform', 'Orientation chart', image
    tree = bpy.data.node_groups.new('Input chart', 'CompositorNodeTree')
    tree.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    source = tree.nodes.new('CompositorNodeImage')
    source.image = image
    tree.links.new(source.outputs[0], tree.nodes.new('NodeGroupOutput').inputs[0])
    scene.compositor_effects.new('Source').node_group = tree
    effect = native_effects.create_effect(scene, crop_node.TYPE)
    node = native_effects.effect_node(effect)
    assert node.bl_label == 'Transform' and node.bl_idname == 'BlenderRawCropPerspective'
    assert node.orientation == 0
    original = crop_node.parameters(node)

    def render(label):
        path = folder / (label+'.exr')
        compositor.export_photo(bpy.context, photo, path, scene)
        with closing(oiio.ImageInput.open(str(path))) as reader:
            return reader.read_image(format=oiio.FLOAT)

    np.testing.assert_array_equal(render('original'), chart)
    expected = chart
    seen = set()
    actions = ('CW',)*4 + ('FLIP_X',) + ('CCW',)*4 + ('FLIP_Y', 'FLIP_X', 'FLIP_Y')
    for i, action in enumerate(actions):
        orient(node, action)
        seen.add(node.orientation)
        expected = expected_view(expected, action)
        h, w = expected.shape[:2]
        for mode in ('PREVIEW', 'RENDER'):
            assert crop_node.terminal_dimensions(scene, width, height, mode) == (w, h)
        np.testing.assert_array_equal(render(str(i)), expected)
        with ExitStack() as resources:
            reference = crop_editor.oriented_image(image, node.orientation, resources)
            assert tuple(reference.size) == (w, h)
            pixels = np.empty(expected.size, dtype=np.float32)
            reference.pixels.foreach_get(pixels)
            np.testing.assert_array_equal(pixels.reshape(h, w, 4)[::-1], expected)
    assert len(seen) == 8 and crop_node.parameters(node) == original
    assert not any(i.name.startswith('.Transform Reference') for i in bpy.data.images)

    guides = (.15,.14,.85,.18,.72,.86,.23,.79)
    for direction in ('VERTICAL', 'HORIZONTAL', 'BOTH'):
        crop_node.apply(node, bpy.context, dict(original, mode='MANUAL', direction=direction,
                        guides=guides, preset='WIDE', size=.72, position=(.4,.56), angle=.16), width/height)
        node.edit_direction = direction
        framed = crop_node.parameters(node)
        expected = render(direction)
        for i, action in enumerate(('CW', 'FLIP_X', 'CCW', 'FLIP_Y', 'CW')):
            orient(node, action)
            expected = expected_view(expected, action)
            assert node.edit_direction == node.direction
            np.testing.assert_allclose(render(direction+str(i)), expected, atol=.0001)
            if i == 3:
                assert crop_node.parameters(node) == framed
    second = native_effects.duplicate_effect(scene, effect)
    duplicate = native_effects.effect_node(second)
    assert crop_node.parameters(node) == crop_node.parameters(duplicate)
    assert node.node_tree != duplicate.node_tree
    crop_node.reset(duplicate, bpy.context)
    assert crop_node.parameters(duplicate) == original and node.orientation != 0
    orient(duplicate, 'CCW')
    second.enable_for_preview = False
    h, w = expected.shape[:2]
    assert crop_node.terminal_dimensions(scene, width, height, 'PREVIEW') == (w, h)
    assert crop_node.terminal_dimensions(scene, width, height, 'RENDER') == (h, w)
    np.testing.assert_allclose(render('stacked'), np.rot90(expected), atol=.0001)
    crop_node.reset(duplicate, bpy.context)
    saved = crop_node.parameters(node)
    path = str(folder/'transform.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    photo = catalog.library(bpy.context).photos[0]
    node = native_effects.effect_node(scene.compositor_effects[1])
    assert crop_node.parameters(node) == saved
    np.testing.assert_allclose(render('reopened'), expected, atol=.0001)


with TemporaryDirectory() as folder:
    run(Path(folder))
print('PASS Transform eight orientations, exact HDR/alpha, editor, perspective, duplicate, reset and reopen')
