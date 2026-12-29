# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed photo Viewer keyboard navigation in a real Blender window.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 -P tests/viewer_navigation_ui.py -- /path/to/fresh-marker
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

from bl_ext.user_default.raw_photo_editor import catalog, edited_preview, gallery, jobs


marker = Path(sys.argv[sys.argv.index('--') + 1])
assert not marker.exists() and not bpy.app.background


def test(folder):
    window = bpy.context.window_manager.windows[0]
    bpy.context.preferences.view.show_splash = False
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='ESC', value=value)
    yield
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        assert bpy.ops.blender_raw.new_workspace() == {'FINISHED'}
    while not window.workspace.get('blender_raw_workspace') or gallery._timers:
        yield
    lib = catalog.library(bpy.context)
    for i, name in enumerate(('red', 'other', 'green', 'low', 'blue')):
        path = folder / (name + '.jpg')
        w = 360 + 20*i
        with closing(oiio.ImageOutput.create(str(path))) as writer:
            assert writer.open(str(path), oiio.ImageSpec(w, 240, 3, oiio.UINT8))
            assert writer.write_image(np.full((240, w, 3), 50+i*38, np.uint8))
        assert bpy.ops.blender_raw.import_photos(filepath=str(path)) == {'FINISHED'}
        photo = lib.photos[i]
        photo.scene.render.compositor_device = 'CPU'
        photo.rating = 1 if name == 'low' else 5
        photo.tags = '' if name == 'other' else 'keepers'
    lib.min_rating, lib.query = 4, 'keepers'
    photos = lib.photos
    assert [i for i, _ in gallery._filtered(lib)] == [0, 2, 4]
    assert bpy.ops.blender_raw.open_photo(uid=photos[0].uid) == {'FINISHED'}
    canvas = next(a for a in window.screen.areas if a.type == 'IMAGE_EDITOR')
    cards = next(a for a in window.screen.areas if a.ui_type == gallery.GALLERY_TYPE)
    space = canvas.spaces.active
    region = next(r for r in canvas.regions if r.type == 'WINDOW')
    browse = bpy.ops.blender_raw.browse_photo

    def context(area=canvas, kind='WINDOW'):
        target = next(r for r in area.regions if r.type == kind)
        return bpy.context.temp_override(window=window, area=area, region=target)

    def ready(index):
        photo = photos[index]
        while (not photo.image or edited_preview.fitting(photo.scene) or not space.image or not space.image.has_data
               or tuple(space.image.size) != (360+20*index, 240) or bpy.app.is_job_running('COMPOSITE')):
            assert not photo.error, photo.error
            yield

    yield from ready(0)
    # The default Scopes sidebar can cover nearly all of a narrow canvas
    # with large system fonts. Keep simulated key presses over real pixels.
    space.show_region_ui = False
    space.show_region_toolbar = False
    while any(r.type in {'UI', 'TOOLS'} and r.width > 2 and r.height > 2 for r in canvas.regions):
        yield
    yield
    with context():
        assert browse.poll()
        left, right = gallery.visible_horizontal_span(bpy.context)
        point = dict(x=region.x+(left+right)//2, y=region.y+region.height//2)
        viewer = space.image
        space.image = photos[0].image
        assert not browse.poll()
        space.image = viewer
        workspace = window.workspace
        workspace['blender_raw_workspace'] = False
        assert not browse.poll()
        workspace['blender_raw_workspace'] = True
        space.show_repeat = True
        assert not browse.poll()
        space.show_repeat = False
        assert bpy.ops.wm.tool_set_by_id(name='builtin.annotate') == {'FINISHED'}
        assert not browse.poll()
        assert bpy.ops.wm.tool_set_by_id(name='builtin.sample') == {'FINISHED'}
    with context(kind='HEADER'):
        assert not browse.poll()
    with context(cards):
        assert not browse.poll()
        assert bpy.ops.blender_raw.gallery_click('INVOKE_DEFAULT', wait_for_input=True) == {'RUNNING_MODAL'}
    with context():
        assert not browse.poll(), 'Do not switch photos during modal editing'
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='ESC', value=value, **point)
    window.event_simulate(type='MOUSEMOVE', value='NOTHING', **point)
    yield
    with context():
        assert browse.poll()
    keys = bpy.context.window_manager.keyconfigs.user.keymaps['Image Editor Tool: Sample'].keymap_items
    bindings = [k for k in keys if k.idname == browse.idname_py()]
    assert sorted(k.type for k in bindings) == ['DOWN_ARROW', 'LEFT_ARROW', 'RIGHT_ARROW', 'UP_ARROW']
    assert {k.type for k in bindings if k.properties.previous} == {'LEFT_ARROW', 'UP_ARROW'}
    assert all(k.active and k.value == 'PRESS' and k.repeat and not (
        k.ctrl or k.shift or k.alt or k.oskey or k.any) for k in bindings)
    # A new unmodified Image binding should take precedence immediately.
    image_keys = bpy.context.window_manager.keyconfigs.user.keymaps['Image'].keymap_items
    conflict = image_keys.new('image.view_all', 'DOWN_ARROW', 'PRESS')
    try:
        assert gallery._viewer_arrow_reserved(bpy.context, 'DOWN_ARROW')
        assert not gallery._viewer_arrow_reserved(bpy.context, 'UP_ARROW')
        conflict.shift = True
        assert not gallery._viewer_arrow_reserved(bpy.context, 'DOWN_ARROW')
        conflict.shift = False
        conflict.active = False
        assert not gallery._viewer_arrow_reserved(bpy.context, 'DOWN_ARROW')
    finally:
        image_keys.remove(conflict)
    frames = [p.scene.frame_current for p in photos]
    opened = []
    original = jobs.open_preview

    def track(photo, **kwargs):
        opened.append(photo.uid)
        original(photo, **kwargs)

    def press(direction):
        for value in ('PRESS', 'RELEASE'):
            window.event_simulate(type=direction+'_ARROW', value=value, **point)

    def check(index, expected):
        assert window.scene == photos[index].scene and lib.active_index == index, (index, lib.active_index, opened)
        assert opened == [photos[i].uid for i in expected], opened
        assert frames == [p.scene.frame_current for p in photos]
        assert [i for i, p in enumerate(photos) if p.selected] == [index]
        assert gallery._anchors[cards.as_pointer()] == photos[index].uid

    jobs.open_preview = track
    try:
        # Both key presses arrive before the intermediate Reader can finish.
        press('DOWN')
        press('RIGHT')
        yield
        check(4, [2, 4])
        yield from ready(4)
        press('DOWN')
        yield
        check(4, [2, 4])
        # A second window can choose a different active thumbnail while
        # this Viewer still displays the last photo.
        lib.active_index = 0
        press('UP')
        yield
        check(2, [2, 4, 2])
        yield from ready(2)
        photos[2].rating = 1
        press('LEFT')
        yield
        check(0, [2, 4, 2, 0])
        yield from ready(0)
        press('UP')
        yield
        check(0, [2, 4, 2, 0])
        lib.query = 'no matches'
        press('DOWN')
        yield
        check(0, [2, 4, 2, 0])
    finally:
        jobs.open_preview = original
    print('PASS all four Viewer arrows respect filters, bindings, modal tools, rapid navigation, endpoints and frames',
          flush=True)


scratch = TemporaryDirectory(prefix='viewer-navigation-')
steps = test(Path(scratch.name))
deadline = monotonic() + 95


def tick():
    try:
        assert monotonic() < deadline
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
