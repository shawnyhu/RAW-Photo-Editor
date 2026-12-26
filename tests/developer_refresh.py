# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed Developer preview cache and native Reader bindings."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, jobs, native_effects, scene_pipeline, worker,
)


def add_photo(path, rgb):
    with closing(oiio.ImageOutput.create(str(path))) as out:
        assert out.open(str(path), oiio.ImageSpec(80, 48, 3, oiio.UINT8))
        assert out.write_image(np.full((48, 80, 3), rgb, dtype=np.uint8))
    photo, _ = catalog.add_photo(bpy.context, path)
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    return photo, native_effects.effect_node(scene.compositor_effects[1])


def preview(photo, node):
    req = catalog.request(photo, 'preview')
    assert catalog.request(photo, 'preview', recipe=node)['key'] == req['key']
    worker.process_image(req)
    nodes = node.node_tree.nodes
    with patch.object(jobs, 'developer_later') as queued:
        base = catalog.apply_image(photo, req)
        queued.assert_not_called()
        assert nodes['As Shot RAW'].image == nodes['Developed RAW'].image == base
        assert compositor.developer_status(node)[0] == 'READY'
        node.white_balance = 'CUSTOM'
        node.temperature = 7100
        compositor.refresh_photo(photo, preview=True)
        queued.assert_called_once_with(photo, node)
        assert node.get('recipe_dirty')
        variant = catalog.request(photo, 'preview', recipe=node)
        assert variant['key'] != req['key']
        worker.process_image(variant)
        custom = catalog.apply_developer_image(photo, node, variant)
        assert custom != base and nodes['Developed RAW'].image == custom
        queued.reset_mock()
        node.white_balance = 'CAMERA'
        compositor.refresh_photo(photo, preview=False)
        assert nodes['Developed RAW'].image == custom
        compositor.refresh_photo(photo, preview=True)
        queued.assert_not_called()
        assert nodes['Developed RAW'].image == base and not node.get('recipe_dirty')

        # A LUT and a changed preview resolution both require a new decode.
        cube = Path(__file__).resolve().parent / 'fixtures' / 'half-green.cube'
        node.image_look, node.lut_path = 'LUT', str(cube)
        compositor.refresh_photo(photo, preview=True)
        queued.assert_called_once_with(photo, node)
        queued.reset_mock()
        node.image_look = 'NONE'
        lib = catalog.library(bpy.context)
        previous = lib.preview_resolution
        lib.preview_resolution = '50' if previous != '50' else '100'
        compositor.refresh_photo(photo, preview=True)
        queued.assert_called_once_with(photo, node)
        lib.preview_resolution = previous
        queued.reset_mock()
        compositor.refresh_photo(photo, preview=True)
        queued.assert_not_called()

        # Equal cache stems cannot guarantee that separately packed pixels agree.
        packed = bpy.data.images.load(req['output'], check_existing=False)
        packed.pack()
        compositor.apply_developer_image(node, photo, packed)
        node['recipe_dirty'] = True
        compositor.refresh_photo(photo, preview=True)
        queued.assert_called_once_with(photo, node)
        assert nodes['Developed RAW'].image == packed
    print('PASS same-key JPEG preview, changed WB/LUT/resolution and packed variants')


def upstream_pixels(folder):
    photo, node = add_photo(folder/'edited.jpg', (54, 112, 139))
    tree = node.id_data
    exposure = tree.nodes.new('CompositorNodeExposure')
    exposure.inputs['Exposure'].default_value = 1
    tree.links.new(node.inputs[0].links[0].from_socket, exposure.inputs['Image'])
    tree.links.new(exposure.outputs['Image'], node.inputs[0])
    req = catalog.request(photo, 'preview')
    worker.process_image(req)
    with patch.object(jobs, 'developer_later') as queued:
        catalog.apply_image(photo, req)
        queued.assert_not_called()
    assert node.node_tree.nodes['Developed RAW'].image == photo.image
    # Reusing the decoded image must not bypass upstream RGB changes.
    settings = photo.scene.render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGBA'
    photo.scene.render.compositor_precision = 'FULL'
    scene = compositor.export_scene(photo.scene)
    output = folder/'edited.exr'
    compositor.export_photo(bpy.context, photo, output, scene)
    bpy.data.scenes.remove(scene)
    with closing(oiio.ImageInput.open(req['output'])) as source, closing(oiio.ImageInput.open(str(output))) as result:
        expected = source.read_image(format=oiio.FLOAT)[..., :3] * 2
        np.testing.assert_allclose(result.read_image(format=oiio.FLOAT)[..., :3], expected, atol=2e-5)
    print('PASS JPEG fast binding preserves upstream exposure in an actual render')


def bindings(first, a, second, b):
    def check(photo, expected):
        with patch.object(scene_pipeline, 'node_instances', wraps=scene_pipeline.node_instances) as walk:
            assert set(compositor.developers_for(photo)) == expected
            assert walk.call_count == sum(bool(s.get(compositor.STUDIO_TAG)) for s in bpy.data.scenes)

    reader_effect, dev_effect = second.scene.compositor_effects[:2]
    reader = native_effects.effect_node(reader_effect)
    check(first, {a})
    check(second, {b})
    reader_effect.enable_for_preview = False
    check(second, set())
    assert compositor.developer_source(b, mode='RENDER') == second
    reader_effect.enable_for_preview = True
    reader_effect.enable_for_render = False
    check(second, {b})
    assert compositor.developer_source(b, mode='RENDER') is None
    reader_effect.enable_for_render = True
    reader.mute = True
    check(second, set())
    reader.mute = False

    # The effect's owner is not necessarily its input. Follow nested groups.
    wrapper = bpy.data.node_groups.new('Nested Developer', 'CompositorNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        wrapper.interface.new_socket(name='Image', in_out=direction, socket_type='NodeSocketColor')
    group = wrapper.nodes.new('CompositorNodeGroup')
    group.node_tree = dev_effect.node_group
    wrapper.links.new(wrapper.nodes.new('NodeGroupInput').outputs[0], group.inputs[0])
    wrapper.links.new(group.outputs[0], wrapper.nodes.new('NodeGroupOutput').inputs[0])
    dev_effect.node_group = wrapper
    compositor._bind_node(reader, first)
    check(first, {a, b})
    check(second, set())

    # Even a standalone (non-effect) group may have a direct Reader path.
    tree = bpy.data.node_groups.new('Standalone', 'CompositorNodeTree')
    source = tree.nodes.new(compositor.READER_TYPE)
    compositor._bind_node(source, second)
    reroute = tree.nodes.new('NodeReroute')
    developer = tree.nodes.new(compositor.DEVELOPER_TYPE)
    tree.links.new(source.outputs[0], reroute.inputs[0])
    tree.links.new(reroute.outputs[0], developer.inputs[0])
    check(second, {developer})

    # A second Reader on the same input branch must stay ambiguous.
    mix = wrapper.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    extra = wrapper.nodes.new(compositor.READER_TYPE)
    compositor._bind_node(extra, second)
    wrapper.links.new(group.inputs[0].links[0].from_socket, mix.inputs[6])
    wrapper.links.new(extra.outputs[0], mix.inputs[7])
    wrapper.links.new(mix.outputs[2], group.inputs[0])
    assert compositor.developer_source(b) is None
    check(first, {a})
    check(second, {developer})
    print('PASS one traversal per scene, cross-photo, nested, disabled and ambiguous Reader paths')


with TemporaryDirectory() as temp:
    folder = Path(temp)
    catalog.library(bpy.context).owner = True
    first, a = add_photo(folder/'a.jpg', (160, 120, 70))
    second, b = add_photo(folder/'b.jpg', (85, 103, 120))
    preview(first, a)
    bindings(first, a, second, b)
    upstream_pixels(folder)
