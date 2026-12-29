# SPDX-License-Identifier: GPL-3.0-or-later
"""Check native group evaluation and restoration with the installed extension.

blender -b --offline-mode --python-exit-code 1 -P tests/native_preview.py
"""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, export_memory, native_effects as effects, native_preview as preview,
)


def chart(folder):
    y, x = np.mgrid[:48, :64]
    values = np.stack([x/100., y/100., (x+y)/200., np.ones_like(x)], axis=-1).astype(np.float32)
    path = str(folder / 'input.exr')
    with closing(oiio.ImageOutput.create(path)) as writer:
        assert writer.open(path, oiio.ImageSpec(64, 48, 4, oiio.FLOAT))
        assert writer.write_image(values)
    image = bpy.data.images.load(path)
    image.colorspace_settings.name = 'Linear Rec.709'
    return image, values


def ordinary(tree):
    assert len(tree.nodes) == 3
    card = next(n for n in tree.nodes if n.get(effects.PRIMARY_NODE_TAG))
    assert card.outputs['Image'].links[0].to_node.type == 'GROUP_OUTPUT'
    assert preview.output(card) == card


def check_platforms():
    # Keep platform simulation local to this module. Never change sys.platform
    # for Blender itself or the Film and RAW backends.
    app = SimpleNamespace(version=(5, 3, 0), background=False)
    for platform in ('win32', 'darwin'):
        with (patch.object(preview, 'sys', SimpleNamespace(platform=platform)),
              patch.object(preview, 'bpy', SimpleNamespace(app=app))):
            for version in ((5, 3, 0), (5, 3, 1), (5, 4, 0)):
                app.version = version
                app.background = False
                assert preview.enabled() == (version[:2] == (5, 3))
                app.background = True
                assert not preview.enabled()


def run(folder):
    check_platforms()
    assert bpy.app.background and not preview.enabled()
    context = bpy.context
    context.scene.blender_raw.owner = True
    photo = catalog.library(context).photos.add()
    photo.uid = photo.name = 'native preview'
    catalog.set_camera_input(photo, 0)
    scene = compositor.ensure_photo_scene(context, photo)
    with context.temp_override(scene=scene):
        assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
    stack = scene.compositor_effects
    cards = [effects.effect_node(e) for e in stack]
    reader, developer, retouch, transform, film, levels = cards
    photo.image, values = chart(folder)
    compositor._bind_node(reader, photo)
    compositor.apply_developer_image(developer, photo, photo.image)
    # Exercise the actual compositor. An unbaked Film passes its input
    # through. The film worker is covered in the separate workflow tests.
    levels.auto_level = False
    compositor.ensure_render_camera(scene)
    render = scene.render
    render.resolution_x, render.resolution_y = 64, 48
    render.engine, render.compositor_device = 'BLENDER_WORKBENCH', 'CPU'
    render.compositor_precision = 'FULL'
    settings = render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGBA'

    def frame(name):
        render.filepath = str(folder / (name + '.exr'))
        assert export_memory._independent_reader(scene)
        with export_memory.prepare(scene, photo):
            assert bpy.ops.render.render(scene=scene.name, write_still=True) == {'FINISHED'}
        with closing(oiio.ImageInput.open(render.filepath)) as source:
            return source.read_image(format=oiio.FLOAT)

    reference = frame('reference')
    np.testing.assert_allclose(reference, values, atol=2e-6)
    for card in cards:
        ordinary(card.id_data)
        assert preview.attach(card) and not preview.attach(card)
        proxy = preview.output(card)
        assert proxy != card and proxy.node_tree == card.node_tree
        assert preview.control(proxy) == card and preview.simple(card)
        assert card.id_data.user_of_id(card.node_tree) == 2
    assert effects.ensure_independent_effects() == 0
    np.testing.assert_array_equal(frame('native'), reference)
    effects.set_input_value(stack[1], 'Exposure', .75)
    adjusted = frame('native-edited')
    assert np.max(abs(adjusted - reference)) > .1

    # Native duplication initially shares the entire root. Isolate that
    # copy but keep the two references inside the source card together.
    duplicate = stack.new('Duplicate')
    duplicate.node_group = developer.id_data
    effects.ensure_independent_effects()
    clone = effects.effect_node(duplicate)
    assert clone.node_tree != developer.node_tree and preview.output(developer) != developer
    ordinary(duplicate.node_group)
    stack.remove(duplicate)
    copy = effects.duplicate_effect(scene, stack[4])
    assert effects.effect_node(copy).node_tree != film.node_tree
    ordinary(copy.node_group)
    stack.remove(copy)

    transform.mute = True
    assert not preview.simple(transform)
    preview.restore_tree(transform.id_data)
    assert transform.mute and not preview.attach(transform)
    transform.mute = False
    extra = transform.id_data.nodes.new('NodeReroute')
    assert not preview.attach(transform)
    transform.id_data.nodes.remove(extra)
    retouch.inputs['Mask'].default_value = .5
    assert not preview.simple(retouch)
    preview.restore_tree(retouch.id_data)
    assert retouch.inputs['Mask'].default_value == .5 and not preview.attach(retouch)
    retouch.inputs['Mask'].default_value = 1.
    preview.restore_all()
    np.testing.assert_array_equal(frame('reference-edited'), adjusted)

    # Simulate the platform decision only. Use Blender's real save hooks
    # and inspect a second copy loaded from disk, not just the live graph.
    with patch.object(preview, 'enabled', return_value=True):
        for effect in stack:
            preview.prepare(scene, effect)
        assert all(preview.output(n) != n for n in cards)
        path = str(folder / 'saved.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=path, copy=True) == {'FINISHED'}
        for card in cards:
            ordinary(card.id_data)
        assert not preview._saving
    with bpy.data.libraries.load(path) as (_, data):
        data.node_groups = [card.id_data.name for card in cards]
    assert len(data.node_groups) == 6
    for tree in data.node_groups:
        ordinary(tree)
    print('PASS native preview: six cards, identical float output, edits, ownership, copy and save')


with TemporaryDirectory(prefix='native-preview-') as temporary:
    run(Path(temporary))
