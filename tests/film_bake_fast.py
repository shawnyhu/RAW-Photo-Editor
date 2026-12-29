# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed six-stage export optimizations with real Metal or Vulkan."""
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, crop_geometry, film_bake as bake, film_node, native_effects as native,
    portrait_mask, retouch_node, spektrafilm_engine as engine, worker,
)


def make_scene(folder):
    path = folder / 'test.jpg'
    y, x = np.mgrid[:97, :145]
    rgb = np.stack([x * 1.6 + 7, 230 - y * 2.1, 120 + 95*np.sin((y+x)/22)], axis=2).astype(np.uint8)
    with closing(oiio.ImageOutput.create(str(path))) as out:
        assert out.open(str(path), oiio.ImageSpec(145, 97, 3, oiio.UINT8))
        assert out.write_image(rgb)
    photo, _ = catalog.add_photo(bpy.context, path)
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    request = catalog.request(photo, 'preview')
    worker.process_image(request)
    catalog.apply_image(photo, request)
    with bpy.context.temp_override(scene=scene):
        assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
    native.set_input_value(scene.compositor_effects[1], 'Exposure', -.25)
    retouch, transform, film, levels = map(native.effect_node, scene.compositor_effects[2:])
    retouch.selection, retouch.smoothing = 'AUTO', 8
    transform.orientation = crop_geometry.ACTIONS['FLIP_X']
    film_node.apply_stock_defaults(film, 'fujifilm_eterna_250')
    film.grain = True
    levels.auto_level = True
    scene.render.compositor_device = 'CPU'
    scene.render.compositor_precision = 'FULL'
    settings = scene.render.image_settings
    settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGBA'
    export = compositor.export_scene(scene)
    compositor._set_dimensions(export, photo, for_export=True)
    return export


def guards(scene, retouch, film):
    assert bake.standard_workflow(scene)
    assert retouch_node.empty_mask_switch(retouch).default_value
    effects = scene.compositor_effects
    custom = native.create_effect(scene, native.CUSTOM_TYPE)
    assert not bake.standard_workflow(scene)
    custom.enable_for_render = False
    assert bake.standard_workflow(scene)
    effects.remove(custom)
    retouch.node_tree.animation_data_create()
    assert not bake.standard_workflow(scene)
    assert retouch_node.empty_mask_switch(retouch) is None
    retouch.node_tree.animation_data_clear()
    retouch.mask_edits = '[{}]'
    assert retouch_node.empty_mask_switch(retouch) is None
    retouch.mask_edits = ''
    gate = retouch.node_tree.nodes['Retouch']
    gate.mute = True
    assert retouch_node.empty_mask_switch(retouch) is None
    gate.mute = False
    channels = retouch.node_tree.nodes['Detected Skin']
    channels.mode = 'YCC'
    assert retouch_node.empty_mask_switch(retouch) is None
    channels.mode = 'RGB'
    alias = bpy.data.node_groups.new('Second owner', 'CompositorNodeTree')
    ref = alias.nodes.new('CompositorNodeGroup')
    ref.node_tree = retouch.node_tree
    assert retouch_node.empty_mask_switch(retouch) is None
    ref.node_tree = film.node_tree
    with ExitStack() as stack:
        bake._detach_centered(scene, film.id_data, film, stack)
        assert all(e.enable_for_render for e in effects)
        assert film_source(film) == 'Film Input'
    bpy.data.node_groups.remove(alias)
    assert bake.standard_workflow(scene) and retouch_node.empty_mask_switch(retouch)
    print('PASS custom, disabled, animated, shared, edited and muted graph guards')


def film_source(film):
    return film.node_tree.nodes['Film Output'].inputs['Image'].links[0].from_node.name


def empty(rgb):
    # Make the empty mask deterministic across versions of the detector.
    zero = np.zeros(rgb.shape[:2], dtype=np.float32)
    return zero, zero.copy(), zero.copy(), [], .3


def neutral(scene, folder):
    cards = scene.compositor_effects
    retouch, transform, film = map(native.effect_node, cards[2:5])
    assert bake._linear_workflow_input(scene, film) is None
    retouch.smoothing = 0
    transform.orientation = 0
    assert bake._linear_workflow_input(scene, film) is None  # Exposure
    native.set_input_value(cards[1], 'Exposure', 0.)
    assert bake._linear_workflow_input(scene, film)
    scene.render.use_border = True
    assert bake._linear_workflow_input(scene, film) is None
    scene.render.use_border = False
    transform.orientation = crop_geometry.ACTIONS['FLIP_X']
    assert bake._linear_workflow_input(scene, film) is None
    transform.orientation = 0
    retouch.smoothing = 8
    assert bake._linear_workflow_input(scene, film) is None
    retouch.smoothing = 0
    with engine.export_session():
        frames = []
        for direct in (False, True):
            path = folder / f'neutral-{direct}.exr'
            with patch.object(bake, '_capture', wraps=bake._capture) as capture:
                with bake.prepared(scene, None, folder, optimize=direct):
                    assert capture.call_count == int(not direct)
                    scene.render.filepath = str(path)
                    assert bpy.ops.render.render(scene=scene.name, write_still=True) == {'FINISHED'}
            with closing(oiio.ImageInput.open(str(path))) as source:
                frames.append(source.read_image(format=oiio.FLOAT).tobytes())
        assert frames[0] == frames[1]
    print('PASS neutral direct scan and reference agree at full precision')
    native.set_input_value(cards[1], 'Exposure', -.25)
    retouch.smoothing = 8
    transform.orientation = crop_geometry.ACTIONS['FLIP_X']


def compare(folder, scene):
    effects = scene.compositor_effects
    retouch, transform, film = map(native.effect_node, effects[2:5])
    guards(scene, retouch, film)
    switch = retouch_node.empty_mask_switch(retouch)

    def state():
        return (tuple((e.enable_for_render, e.enable_for_preview) for e in effects),
                switch.default_value, film_source(film), film.node_tree.nodes['Film Result'].image,
                retouch.node_tree.nodes[retouch_node.CACHE_NODE].image, set(bpy.data.images))

    def render(name, optimize, centered, *, weak=False):
        before = state()
        path = folder / (name + '.exr')
        with bake.prepared(scene, None, folder, optimize=optimize) as has_film:
            assert has_film and switch.default_value == (weak or not optimize)
            if weak:
                image = retouch.node_tree.nodes[retouch_node.CACHE_NODE].image
                assert image is not None and image['retouch_skin'] == 0
            detached = optimize and centered
            assert film_source(film) == ('Film Result' if detached else 'Film Position')
            assert [e.enable_for_render for e in effects] == [not detached]*4 + [True, True]
            scene.render.filepath = str(path)
            assert bpy.ops.render.render(scene=scene.name, write_still=True) == {'FINISHED'}
        assert before == state()
        with closing(oiio.ImageInput.open(str(path))) as source:
            return source.read_image(format=oiio.FLOAT)

    with engine.export_session(), patch.object(portrait_mask, '_analyze', side_effect=empty):
        reference = render('reference', False, True)
        actual = render('optimized', True, True)
        assert actual.shape == (97, 145, 4) and np.ptp(actual[..., :3]) > .1
        assert actual.tobytes() == reference.tobytes()
        before = state()
        with np.testing.assert_raises_regex(RuntimeError, 'interrupted'):
            with bake.prepared(scene, None, folder, optimize=True):
                assert not switch.default_value and film_source(film) == 'Film Result'
                raise RuntimeError('interrupted')
        assert before == state()
        print('PASS centered render exactly matches EXR reference, failure restores all links and images')

        # The UI only reports skin above .5. Lower values still affect pixels.
        def weak_skin(rgb):
            face, skin, eyes, people, scale = empty(rgb)
            skin.fill(.25)
            return face, skin, eyes, people, scale

        with patch.object(portrait_mask, '_analyze', side_effect=weak_skin):
            weak = render('weak', False, True, weak=True)
            selected = render('selected', True, True, weak=True)
            assert not np.array_equal(weak, reference)
            assert weak.tobytes() == selected.tobytes()
        print('PASS nonzero masks below the detection threshold retain all retouch pixels')

        # Force a nonzero origin inside the Transform group. Image Info must
        # remain attached or the scan will shift back to the center.
        tree = transform.node_tree
        target = tree.nodes['Output'].inputs['Image']
        move = tree.nodes.new('CompositorNodeTranslate')
        move.inputs['X'].default_value = 3.
        tree.links.new(target.links[0].from_socket, move.inputs['Image'])
        tree.links.new(move.outputs['Image'], target)
        shifted = render('shifted', False, False)
        restored = render('offset', True, False)
        assert not np.array_equal(shifted, reference)
        assert shifted.tobytes() == restored.tobytes()
        print('PASS nonzero origin keeps the live position graph and exact shifted pixels')


assert bpy.app.background and not engine.backend_error(), engine.backend_error()
with TemporaryDirectory(prefix='film-bake-') as tmp, patch.object(catalog, 'cache_dir', return_value=Path(tmp)):
    folder = Path(tmp)
    scene = make_scene(folder)
    try:
        neutral(scene, folder)
        compare(folder, scene)
    finally:
        bpy.data.scenes.remove(scene)
