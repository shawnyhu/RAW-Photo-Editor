# SPDX-License-Identifier: GPL-3.0-or-later
"""Check pinned Viewer inspection across warm, cold and skipped photos.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 -P tests/viewer_keep_focus_ui.py -- /path/to/fresh-marker
"""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (adaptive_preview, catalog, crop_node, edited_preview,
                                                gallery, jobs, native_effects, native_preview, preview_view)


marker = Path(sys.argv[sys.argv.index('--') + 1])
assert not marker.exists() and not bpy.app.background


def test(folder):
    manager = bpy.context.window_manager
    assert not manager.blender_raw_keep_focus
    window = manager.windows[0]
    bpy.context.preferences.view.show_splash = False
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='ESC', value=value)
    yield
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        assert bpy.ops.blender_raw.new_workspace() == {'FINISHED'}
    while not window.workspace.get('blender_raw_workspace') or gallery._timers:
        yield
    lib = catalog.library(bpy.context)
    photos = lib.photos
    sizes = [(1920, 1080), (1440, 810), (1920, 1080), (1440, 810), (810, 1440)]
    for i, (w, h) in enumerate(sizes):
        path = folder / f'{i}.jpg'
        with closing(oiio.ImageOutput.create(str(path))) as writer:
            assert writer.open(str(path), oiio.ImageSpec(w, h, 3, oiio.UINT8))
            assert writer.write_image(np.full((h, w, 3), 30+i*43, np.uint8))
        assert bpy.ops.blender_raw.import_photos(filepath=str(path)) == {'FINISHED'}
        photos[i].scene.render.compositor_device = 'CPU'
    for i in (1, 3):
        effect = native_effects.create_effect(photos[i].scene, crop_node.TYPE, photo=photos[i])
        transform = native_effects.effect_node(effect)
        transform.orientation = 4 if i == 3 else 0
        crop_node.sync(transform, 16/9)

    assert bpy.ops.blender_raw.open_photo(uid=photos[0].uid) == {'FINISHED'}
    area = next(a for a in window.screen.areas if a.type == 'IMAGE_EDITOR')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active

    def context():
        return bpy.context.temp_override(window=window, area=area, region=region)

    def ready(index, *, actual=False):
        photo = photos[index]
        assert window.scene == photo.scene and lib.active_index == index
        while (adaptive_preview._visible() != photo or adaptive_preview._swap or not space.image
               or not space.image.has_data or bpy.app.is_job_running('COMPOSITE')
               or (actual and tuple(space.image.size) != sizes[index])):
            assert not photo.error, photo.error
            yield
        yield
        if native_preview.enabled():
            for effect in photo.scene.compositor_effects:
                control = native_effects.effect_node(effect)
                proxy = native_preview.output(control)
                assert proxy != control and proxy.node_tree == control.node_tree, (index, effect.name)
        with context():
            left, right = gallery.visible_horizontal_span(bpy.context)
        assert right > left
        u, v = region.view2d.region_to_view(0, 0)
        x, y = region.view2d.region_to_view(region.width, region.height)
        width = region.width / (x-u)
        assert preview_view.at_actual_pixels(width, sizes[index][0]) == actual, (index, width, actual)
        return u + (x-u)*(left+right)/(2*region.width), (v+y)/2

    def key(direction):
        with context():
            left, right = gallery.visible_horizontal_span(bpy.context)
        point = dict(x=region.x+(left+right)//2, y=region.y+region.height//2)
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', **point)
        for value in ('PRESS', 'RELEASE'):
            window.event_simulate(type=direction+'_ARROW', value=value, **point)

    def inspect():
        with context():
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
            assert bpy.ops.image.view_pan(offset=(104.5, -43.5)) == {'FINISHED'}

    # Leave Scopes visible when there is room to exercise an offset viewport.
    with context():
        left, right = gallery.visible_horizontal_span(bpy.context)
        if right - left < 32:
            space.show_region_ui = False
            space.show_region_toolbar = False
    yield from ready(0)
    inspect()
    yield from ready(0, actual=True)
    key('RIGHT')
    yield
    yield from ready(1)  # Pin defaults to off.
    manager.blender_raw_keep_focus = True
    key('LEFT')
    yield
    yield from ready(0)  # Fit stays Fit with the pin enabled.
    inspect()
    expected = yield from ready(0, actual=True)
    with context():
        lib.active_index = 1  # Another window selected a different photo.
        assert edited_preview.browse_focus(bpy.context) is None
        lib.active_index = 0
    key('RIGHT')
    key('RIGHT')
    yield
    errors = []
    for i in (2, 1):
        point = yield from ready(i, actual=True)
        error = max(abs(a-b)*n for a, b, n in zip(expected, point, sizes[i]))
        assert error < 1., (point, expected, i, error)
        errors.append(error)
        if i == 2:
            assert space.image.pixels[0] > .1  # Same dimensions as photo 0, different pixels.
            key('LEFT')
            yield
    # Unpin while an already-warm photo is still waiting for its first frame.
    with context():
        assert bpy.ops.blender_raw.browse_photo() == {'FINISHED'}
        assert edited_preview.fitting(photos[2].scene)
        manager.blender_raw_keep_focus = False
    yield from ready(2)
    manager.blender_raw_keep_focus = True
    inspect()
    yield from ready(2, actual=True)
    key('RIGHT')
    yield
    yield from ready(3)  # Reflected Transform has the same aspect but different axes.
    inspect()
    yield from ready(3, actual=True)
    with context():
        assert edited_preview.browse_focus(bpy.context) is None
    assert bpy.ops.blender_raw.open_photo(uid=photos[2].uid) == {'FINISHED'}
    yield from ready(2)
    inspect()
    yield from ready(2, actual=True)
    photos[3].rating = 0
    photos[4].rating = lib.min_rating = 1
    key('RIGHT')
    yield
    yield from ready(4)  # A portrait cannot be compared on these axes.
    print(f'PASS Viewer preserves pinned detail within {max(errors):.3f} px and fits incompatible views', flush=True)


scratch = TemporaryDirectory(prefix='viewer-keep-focus-')
steps = test(Path(scratch.name))
deadline = monotonic() + 120


def tick():
    try:
        assert monotonic() < deadline, edited_preview._fit_requests
        next(steps)
        return .08
    except StopIteration:
        marker.write_text('PASS')
    except Exception:
        traceback.print_exc()
    jobs.stop_previews()
    scratch.cleanup()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=.8)
