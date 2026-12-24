# SPDX-License-Identifier: GPL-3.0-or-later
"""Check a legacy compositor graph with no external renderer or proprietary assets.

blender -b --offline-mode --python-exit-code 1 -P tests/retired_film.py -- --installed
"""
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import film_node, native_effects, node_recovery


class OldFilm(bpy.types.CompositorNodeCustomGroup):
    bl_idname = 'BlenderPhotoSpektrafilmOFX'
    bl_label = 'Old film'
    ofx_filmExposureEv: bpy.props.FloatProperty()


class Unrelated(bpy.types.CompositorNodeCustomGroup):
    bl_idname = 'RawPhotoTestUnrelated'
    bl_label = 'Unrelated missing node'


def make_fixture(path):
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 48, 32
    scene.render.resolution_percentage = 100
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.display.render_aa = 'OFF'
    scene.render.compositor_device = 'CPU'
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_depth = '32'
    tree = native_effects.create_effect(scene, native_effects.CUSTOM_TYPE).node_group
    image = bpy.data.images.new('Chart', width=48, height=32, float_buffer=True, alpha=True)
    image.generated_color = (.4, .3, .2, 1.)
    image.pack()
    source = tree.nodes.new('CompositorNodeImage')
    source.image = image
    finish = next(n for n in tree.nodes if n.type == 'GROUP_OUTPUT')
    sub = tree.nodes.new('CompositorNodeGroup')
    inner = bpy.data.node_groups.new('Look', 'CompositorNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        inner.interface.new_socket(name='Image', in_out=direction, socket_type='NodeSocketColor')
    sub.node_tree = inner
    tree.links.new(source.outputs['Image'], sub.inputs[0])
    tree.links.new(sub.outputs[0], finish.inputs[0])
    start = inner.nodes.new('NodeGroupInput')
    end = inner.nodes.new('NodeGroupOutput')
    bpy.utils.register_class(OldFilm)
    bpy.utils.register_class(Unrelated)
    try:
        old = inner.nodes.new(OldFilm.bl_idname)
        old.node_tree = film_node._create_group()
        old.name = 'Renamed stock'
        old.ofx_filmExposureEv = 1.25
        inner.links.new(start.outputs[0], old.inputs[0])
        inner.links.new(old.outputs[0], end.inputs[0])
        other = inner.nodes.new(Unrelated.bl_idname)
        other.name = 'Spektrafilm OFX'  # Never identify a missing node by its display name.
        other.node_tree = film_node._create_group()
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
    finally:
        bpy.utils.unregister_class(Unrelated)
        bpy.utils.unregister_class(OldFilm)


with TemporaryDirectory() as directory:
    folder = Path(directory)
    assert bpy.types.Node.bl_rna_get_subclass_py(OldFilm.bl_idname) is None
    make_fixture(folder / 'old.blend')
    for filename in ('old.blend', 'saved.blend'):
        bpy.ops.wm.open_mainfile(filepath=str(folder / filename), load_ui=False, use_scripts=False)
        tree = bpy.data.node_groups['Look']
        node = tree.nodes['Renamed stock']
        assert node.mute and not tree.nodes['Spektrafilm OFX'].mute
        assert node.bl_system_properties_get()['ofx_filmExposureEv'] == 1.25
        assert len(tree.links) == 2 and node.inputs[0].is_linked and node.outputs[0].is_linked
        assert bpy.types.Node.bl_rna_get_subclass_py(OldFilm.bl_idname) is None
        node_recovery.repair_groups()
        scene = bpy.context.scene
        scene.render.filepath = str(folder / 'result.exr')
        assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
        pixels = oiio.ImageBuf(scene.render.filepath).get_pixels(oiio.FLOAT)
        assert np.isfinite(pixels).all() and pixels[..., :3].min() > .01
        if filename == 'old.blend':
            bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'saved.blend'))
print('PASS retired film bypass, preserved settings, pixels, wires, unrelated missing node and reopen')
