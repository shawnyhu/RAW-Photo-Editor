# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the installed workflow. Append -- --real-film to compare rendered pixels."""
from contextlib import closing, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, crop_node, film_node, levels_node, native_effects as native,
    retouch_node, spektrafilm_engine as engine, worker,
)


KINDS = [compositor.READER_TYPE, compositor.DEVELOPER_TYPE, retouch_node.TYPE,
         crop_node.TYPE, film_node.FILM_TYPE, levels_node.TYPE]
add = bpy.ops.blender_raw.add_photo_workflow


def kinds(scene):
    return [e.node_group.get(native.KIND_TAG) if e.node_group else None for e in scene.compositor_effects]


def snapshot(scene):
    stack = scene.compositor_effects
    return (stack.active, [(e.as_pointer(), e.node_group, e.name, e.enable_for_preview, e.enable_for_render)
                           for e in stack], set(bpy.data.node_groups))


def run(folder):
    context = bpy.context
    assert not add.poll()
    context.scene.blender_raw.owner = True
    gallery = catalog.library(context)
    photo, other = gallery.photos.add(), gallery.photos.add()
    photo.uid = photo.name = 'Current'
    other.uid = other.name = 'Other'
    scene = compositor.ensure_photo_scene(context, photo)
    untouched = compositor.ensure_photo_scene(context, other)
    gallery.active_index = 1
    original = snapshot(untouched)[:2]
    effects = scene.compositor_effects
    reader, developer = effects
    developer.name = 'My exposure'
    developer.enable_for_render = False
    native.set_input_value(developer, 'Exposure', -1.25)
    custom = native.create_effect(scene, native.CUSTOM_TYPE, photo=photo)
    custom.name = 'Retouch'  # Display names must not affect detection.
    transform = native.create_effect(scene, crop_node.TYPE, photo=photo)
    transform.name = 'Framing'
    transform.enable_for_preview = False
    extra = effects.new('Unassigned asset')
    effects.active = custom
    with context.temp_override(scene=scene):
        assert add.poll()
        assert bpy.ops.scene.move_compositor_effect_to_index(name=reader.name, index=3) == {'FINISHED'}
        before = snapshot(scene)
        with patch.object(engine, 'backend_error', return_value='no GPU'):
            try:
                add()
            except RuntimeError as exc:
                assert 'no GPU' in str(exc)
            else:
                raise AssertionError('An unavailable film engine must cancel before editing')
        assert snapshot(scene) == before

        # Simulate failure after both allocation and a native move.
        place = native._place_effects

        def fail_once(target, order):
            if len(target.compositor_effects) > len(before[1]):
                place(target, order[:1])
                raise RuntimeError('interrupted ordering')
            place(target, order)

        with patch.object(native, '_place_effects', fail_once):
            try:
                native._add_photo_workflow(scene, photo)
            except RuntimeError as exc:
                assert 'interrupted ordering' in str(exc)
            else:
                raise AssertionError('Expected rollback')
        assert snapshot(scene) == before
        print('PASS unavailable backend and partial move rollback')

        assert add() == {'FINISHED'}
        assert kinds(scene) == [*KINDS, native.CUSTOM_TYPE, None]
        assert effects[:2] == [reader, developer] and effects[3] == transform
        assert effects[6:] == [custom, extra] and effects.active == custom
        assert not transform.enable_for_preview and not developer.enable_for_render
        assert native.get_input_value(developer, 'Exposure') == -1.25
        assert native.effect_node(effects[4]).use_stock_calibration
        ordered = snapshot(scene)
        assert add() == {'CANCELLED'} and snapshot(scene) == ordered
        assert snapshot(untouched)[:2] == original
        print('PASS missing cards, native inputs, disabled and renamed cards, active and repeat')

        # All six already exist. Only move existing instances, including duplicates.
        duplicate = native.create_effect(scene, crop_node.TYPE, photo=photo)
        assert bpy.ops.scene.move_compositor_effect_to_index(name=reader.name, index=5) == {'FINISHED'}
        groups = set(bpy.data.node_groups)
        with patch.object(engine, 'backend_error', side_effect=AssertionError('Film already exists')):
            assert add() == {'FINISHED'}
        assert effects[3:5] == [transform, duplicate] and effects.active == duplicate
        assert kinds(scene) == [*KINDS[:4], crop_node.TYPE, *KINDS[4:], native.CUSTOM_TYPE, None]
        assert set(bpy.data.node_groups) == groups
        print('PASS order-only repair, stable existing duplicates and unrelated effects')

        for effect in list(effects):
            effects.remove(effect)
        assert add() == {'FINISHED'}
        assert kinds(scene) == KINDS and effects.active == effects[1]
        for effect in effects[:2]:
            assert native.effect_node(effect).photo_uid == photo.uid
        assert compositor.developer_source(native.effect_node(effects[1])) == photo
        assert snapshot(untouched)[:2] == original
        print('PASS empty stack, current photo binding independent of Gallery selection')

        # A Reader may deliberately reference another photo. Replacing its
        # missing Developer should keep that camera recipe and Reader intact.
        reader = native.effect_node(effects[0])
        compositor._bind_node(reader, other)
        effects.remove(effects[1])
        assert add() == {'FINISHED'}
        assert native.effect_node(effects[0]) == reader and reader.photo_uid == other.uid
        assert native.effect_node(effects[1]).photo_uid == other.uid
        assert compositor.developer_source(native.effect_node(effects[1])) == other
        assert snapshot(untouched)[:2] == original
        print('PASS existing Reader keeps its chosen source')

    filepath = str(folder / 'workflow.blend')
    name = scene.name
    effects[4].name = 'Spektrafilm Lite'
    bpy.ops.wm.save_as_mainfile(filepath=filepath)
    bpy.ops.wm.open_mainfile(filepath=filepath)
    scene = bpy.data.scenes[name]
    with bpy.context.temp_override(scene=scene):
        assert scene.compositor_effects[4].name == 'Film Simulation'
        assert kinds(scene) == KINDS and add() == {'CANCELLED'}
    print('PASS saved workflow remains complete on reopen')


def compare_exports(folder):
    """Use the actual film backend for two independent builds of the same stack."""
    path = folder / 'chart.jpg'
    y, x = np.mgrid[:96, :144]
    pixels = np.stack([x*1.6+7, y*2.4+10, 120+95*np.sin((y+x)/22)], axis=2).astype(np.uint8)
    with closing(oiio.ImageOutput.create(str(path))) as out:
        assert out.open(str(path), oiio.ImageSpec(144, 96, 3, oiio.UINT8))
        assert out.write_image(pixels)
    photo, _ = catalog.add_photo(bpy.context, path)
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    effects = scene.compositor_effects
    native.set_input_value(effects[1], 'Exposure', -.5)
    request = catalog.request(photo, 'preview')
    worker.process_image(request)
    catalog.apply_image(photo, request)
    settings = scene.render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGBA'
    scene.render.compositor_precision = 'FULL'

    def render(filename):
        export = compositor.export_scene(scene)
        output = folder / filename
        try:
            compositor.export_photo(bpy.context, photo, output, export)
        finally:
            bpy.data.scenes.remove(export)
        with closing(oiio.ImageInput.open(str(output))) as source:
            return source.read_image(format=oiio.FLOAT)

    with bpy.context.temp_override(scene=scene):
        for kind in KINDS[2:]:
            assert bpy.ops.blender_raw.add_native_effect(kind=kind) == {'FINISHED'}
    manual = render('manual.exr')
    for effect in effects[2:]:
        effects.remove(effect)
    with bpy.context.temp_override(scene=scene):
        assert add() == {'FINISHED'} and add() == {'CANCELLED'}
    workflow = render('workflow.exr')
    assert workflow.shape == (96, 144, 4) and np.ptp(workflow[..., :3]) > .2
    np.testing.assert_array_equal(manual, workflow)
    print('PASS one-click and manual workflow renders match exactly', workflow.size)


# Headless CI can construct the stock node without starting a GPU renderer.
graph_only = '--real-film' not in sys.argv
with (
    TemporaryDirectory(prefix='photo-workflow-') as temporary,
    patch.object(engine, 'backend_error', return_value='') if graph_only else nullcontext(),
    patch.multiple(engine, default_film=lambda: 'kodak_portra_400', validate_parameter=lambda *args: None)
    if graph_only and sys.platform == 'linux' else nullcontext(),
):
    run(Path(temporary))
    if not graph_only:
        compare_exports(Path(temporary))
