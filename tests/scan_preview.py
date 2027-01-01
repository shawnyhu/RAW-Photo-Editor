# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the centered Film scan shortcut in the installed extension.

blender -b --offline-mode --python-exit-code 1 -P tests/scan_preview.py
"""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, film_node, native_effects as effects, native_preview as preview,
    scan_preview, spektrafilm_engine, viewport_tile,
)


def chart(path, values):
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), oiio.ImageSpec(64, 48, 3, oiio.FLOAT))
        assert writer.write_image(values)
    image = bpy.data.images.load(str(path))
    image.colorspace_settings.name = 'Linear Rec.709'
    image.alpha_mode = 'PREMUL'
    return image


def run(folder):
    assert bpy.app.background and not preview.enabled()
    context = bpy.context
    context.scene.blender_raw.owner = True
    photo = catalog.library(context).photos.add()
    photo.uid = photo.name = 'scan preview'
    catalog.set_camera_input(photo, 0)
    scene = compositor.ensure_photo_scene(context, photo)
    with context.temp_override(scene=scene):
        assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
    stack = scene.compositor_effects
    cards = [effects.effect_node(e) for e in stack]
    reader, developer, _, transform, film, levels = cards

    # Two distinct asymmetric EXRs expose switching back to the input,
    # a missing scan, or even a single pixel of unwanted translation.
    y, x = np.mgrid[:48, :64]
    values = np.stack([x / 100., y / 100., (x + y) / 200.], axis=-1).astype(np.float32)
    path = folder / ('a' * 64 + '.exr')
    photo.image = decoded = chart(path, values)
    decoded[catalog._CACHE_KEY] = path.stem
    compositor._bind_node(reader, photo)
    compositor.apply_developer_image(developer, photo, decoded)
    levels.auto_level = False
    film.live_preview = True
    expected = spektrafilm_engine.render(values, **film_node.recipe(film), frame=scene.frame_current)
    assert np.max(abs(expected - values)) > .01
    scan = chart(folder / 'scan.exr', expected)
    film_node.apply_result(film, scan)
    assert scan.has_data
    for card in cards:
        assert preview.attach(card)
    proxies = [preview.output(c) for c in cards]
    assert viewport_tile._stack(scene)[:2] == (film, decoded)

    compositor.ensure_render_camera(scene)
    render = scene.render
    assert (render.resolution_x, render.resolution_y) == (64, 48)
    render.engine, render.compositor_device = 'BLENDER_WORKBENCH', 'CPU'
    render.compositor_precision = 'FULL'
    settings = render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGBA'

    def frame(name):
        render.filepath = str(folder / (name + '.exr'))
        assert bpy.ops.render.render(scene=scene.name, write_still=True) == {'FINISHED'}
        with closing(oiio.ImageInput.open(render.filepath)) as source:
            return source.read_image(format=oiio.FLOAT)

    def cold_reader():
        decoded.buffers_free()
        catalog._preview_headers[decoded.session_uid] = path, viewport_tile._file_id(path), (64, 48)
        assert catalog.preview_ready(decoded) and not decoded.has_data

    cold_reader()
    reference = frame('ordinary')
    # With the five handles at their defaults, Levels clips to [0, 1].
    np.testing.assert_allclose(reference[:, :, :3], np.clip(expected, 0., 1.), atol=2e-6)
    assert decoded.has_data
    cold_reader()

    def begin():
        return scan_preview.begin(scene, film, decoded, scan)

    def check(active):
        assert [p.mute for p in proxies] == [active, active, False, False, False, False]
        assert [preview._SKIP in p for p in proxies] == [p.mute for p in proxies]
        assert all(not c.mute and preview.output(c) == p and preview.control(p) == c
                   for c, p in zip(cards, proxies))

    with (patch.object(scan_preview, '_visible', return_value=True),
          patch.object(scan_preview, '_scene', return_value=scene) as visible_scene):
        assert not scan_preview.begin(scene, film, decoded, decoded)
        assert not scan_preview.begin(scene, film, scan, scan)
        assert begin()
        scan_preview.validate()
        check(True)
        # Evaluate the actual viewport graph in background Blender. Normal
        # renders restore both proxies on render_init, tested immediately after.
        handlers = bpy.app.handlers.render_init
        index = handlers.index(scan_preview.restore)
        try:
            del handlers[index]
            np.testing.assert_array_equal(frame('bypass'), reference)
        finally:
            handlers.insert(index, scan_preview.restore)
        check(True)
        assert not decoded.has_data
        np.testing.assert_array_equal(frame('restored'), reference)
        check(False)
        assert decoded.has_data
        cold_reader()

        # Undo can reintroduce a marked group after the original session
        # is gone. Exercise the registered recovery handler in isolation.
        assert scan_preview.reset in bpy.app.handlers.undo_post
        proxies[1][preview._SKIP] = True
        proxies[1].mute = True
        scan_preview.reset()
        check(False)

        assert begin()
        visible_scene.return_value = context.scene
        scan_preview.validate()
        check(False)
        visible_scene.return_value = scene

        assert begin()
        effects.set_input_value(stack[1], 'Exposure', .75)
        scan_preview.validate()
        check(False)
        effects.set_input_value(stack[1], 'Exposure', 0.)

        for flag in ('enable_for_preview', 'enable_for_render'):
            assert begin()
            setattr(stack[4], flag, False)
            scan_preview.validate()
            check(False)
            assert not begin()
            setattr(stack[4], flag, True)

        assert begin()
        extra = transform.id_data.nodes.new('NodeReroute')
        scan_preview.validate()
        assert not any(p.mute for p in proxies)
        assert not begin()
        transform.id_data.nodes.remove(extra)
        check(False)

        # Muting a shared effect root would change another user's graph.
        other = bpy.data.node_groups.new('Other graph', 'CompositorNodeTree')
        shared = other.nodes.new('CompositorNodeGroup')
        for card in (reader, developer, film):
            assert begin()
            shared.node_tree = card.id_data
            scan_preview.validate()
            check(False)
            assert not begin()
            shared.node_tree = None
        bpy.data.node_groups.remove(other)

        # An existing manual mute is never ours to undo.
        proxies[0].mute = True
        assert not preview.is_proxy(proxies[0]) and not begin()
        scan_preview.restore()
        assert proxies[0].mute and not proxies[1].mute
        proxies[0].mute = False

        assert begin()
        scene.view_settings.exposure = 1.
        scan_preview.validate()
        check(False)
        scene.view_settings.exposure = 0.

        assert begin()
        film_node.invalidate(film)
        scan_preview.validate()
        check(False)
        assert not begin()
        film_node.apply_result(film, scan)

        # Exercise Blender's save hooks with the shortcut still active.
        saved = str(folder / 'saved.blend')
        with patch.object(preview, 'enabled', return_value=True):
            assert begin()
            check(True)
            assert bpy.ops.wm.save_as_mainfile(filepath=saved, copy=True) == {'FINISHED'}
        assert all(preview.output(c) == c and not c.mute for c in cards)
        scan_preview.restore()

    with bpy.data.libraries.load(saved) as (_, data):
        data.node_groups = [c.id_data.name for c in cards]
    for tree in data.node_groups:
        assert len(tree.nodes) == 3
        card = next(n for n in tree.nodes if n.get(effects.PRIMARY_NODE_TAG))
        assert not card.mute and card.outputs['Image'].links[0].to_node.type == 'GROUP_OUTPUT'
    print('PASS scan preview: identical floats, cold Reader, edits, manual mute and save')


with TemporaryDirectory(prefix='scan-preview-') as temporary:
    run(Path(temporary))
