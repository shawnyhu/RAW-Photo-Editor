# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Quick Cull, real GPU drawing and keyboard/pointer event routing.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1320 900 \
    --python-exit-code 1 -P tests/quick_cull_ui.py -- /path/to/fresh-marker [screenshot.png]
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

from bl_ext.user_default.raw_photo_editor import catalog, gallery, jobs, quick_cull as cull

args = sys.argv[sys.argv.index('--')+1:]
marker = Path(args[0])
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
    with closing(oiio.ImageInput.open(str(Path(__file__).parent/'fixtures'/'astronaut.png'))) as reader:
        pixels = reader.read_image(oiio.UINT8)
    lib = catalog.library(bpy.context)
    for i in range(5):
        path = folder / f'Portrait_{i+1:03}.jpg'
        image = pixels[i*5:512-i*27, i*16:512-i*16, :3].copy()
        with closing(oiio.ImageOutput.create(str(path))) as writer:
            assert writer.open(str(path), oiio.ImageSpec(image.shape[1], image.shape[0], 3, oiio.UINT8))
            assert writer.write_image(image)
        assert bpy.ops.blender_raw.import_photos(filepath=str(path)) == {'FINISHED'}
        photo = lib.photos[i]
        photo.scene.render.compositor_device = 'CPU'
        photo.rating = 1 if i == 1 else 4
        photo.tags = 'keepers' if i != 3 else ''
    lib.min_rating, lib.query = 4, 'keepers'
    photos = lib.photos
    assert [i for i, _ in gallery._filtered(lib)] == [0, 2, 4]
    assert bpy.ops.blender_raw.open_photo(uid=photos[0].uid) == {'FINISHED'}
    canvas = next(a for a in window.screen.areas if a.type == 'IMAGE_EDITOR')
    space = canvas.spaces.active
    region = next(r for r in canvas.regions if r.type == 'WINDOW')
    while not space.image or not space.image.has_data or bpy.app.is_job_running('COMPOSITE'):
        yield
    space.show_region_ui = space.show_region_toolbar = False
    while any(r.type in {'UI', 'TOOLS'} and r.width > 2 and r.height > 2 for r in canvas.regions):
        yield
    yield

    def start(from_gallery=False):
        area = next(a for a in window.screen.areas if a.ui_type == gallery.GALLERY_TYPE) if from_gallery else canvas
        target = next(r for r in area.regions if r.type == ('HEADER' if from_gallery else 'WINDOW'))
        with bpy.context.temp_override(window=window, area=area, region=target):
            assert bpy.ops.blender_raw.quick_cull('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        assert cull._active

    def send(key, **mods):
        point = dict(x=region.x+region.width//2, y=region.y+region.height//2)
        if key in ('done', 'select', 'cancel'):
            x, y, w, h = cull._active.buttons[key]
            point = dict(x=int(region.x+x+w/2), y=int(region.y+y+h/2))
            key = 'LEFTMOUSE'
        for value in ('PRESS', 'RELEASE'):
            window.event_simulate(type=key, value=value, **point, **mods)

    def ready(index):
        for _ in range(240):
            yield
            op = cull._active
            assert op and not op.draw_error, getattr(op, 'draw_error', 'stopped')
            if op.drawn == index and op.review.entries[index].uid in op.textures:
                return
        raise AssertionError((op.drawn, op.review.index, list(op.cache.frames), list(op.textures)))

    def selected():
        return [i for i, p in enumerate(photos) if p.selected]

    opened = []
    original = jobs.open_preview

    def track(photo, **kwargs):
        opened.append(photo.uid)
        original(photo, **kwargs)

    photos[1].selected = True
    before = selected()
    jobs.open_preview = track
    try:
        start(from_gallery=True)
        yield from ready(0)
        send('P')
        send('ONE')  # This candidate has not been drawn yet.
        yield from ready(1)
        state = cull._active.review
        assert state.values(0) == (4, True) and state.values(1) == (4, False)
        send('Z', ctrl=True)
        yield from ready(0)
        assert not state.picks
        send('Z', ctrl=True, shift=True)
        yield from ready(0)
        assert state.picks == 1
        send('C')
        yield from ready(1)
        assert state.reference == 0
        send('FIVE', shift=True)
        yield from ready(1)
        assert state.values(1) == (5, False)
        if len(args) > 1:
            with bpy.context.temp_override(window=window, area=canvas, region=region):
                bpy.ops.screen.screenshot(filepath=args[1])
        a, b, w, h = cull._active.image_boxes[0]
        point = dict(x=int(region.x+a+w*.44), y=int(region.y+b+h*.8))
        window.event_simulate(type='LEFTMOUSE', value='PRESS', **point)
        yield
        assert np.allclose(cull._active.inspect, (.44, .8), atol=.015)
        window.event_simulate(type='LEFTMOUSE', value='RELEASE', **point)
        yield
        assert cull._active.inspect is None
        send('TAB')
        yield from ready(0)
        assert state.reference == 1
        send('RIGHT_ARROW')
        yield from ready(2)
        send('ONE')
        yield from ready(2)
        assert len(state.entries) == 3 and state.values(2) == (1, False)
        assert not opened and window.scene == photos[0].scene and lib.active_index == 0
        assert not photos[0].flagged and photos[4].rating == 4 and selected() == before
        send('ESC')
        yield
        assert cull._active.discard
        send('ESC')
        yield
        assert not cull._active and not photos[0].flagged and photos[2].rating == 4
        assert photos[4].rating == 4 and selected() == before
        start()
        yield from ready(0)
        send('A')
        yield
        send('P')
        yield from ready(0)
        send('TWO', shift=True)
        yield from ready(1)
        send('done')
        yield
        assert not cull._active and photos[0].flagged and photos[0].rating == 2
        assert [i for i, _ in gallery._filtered(lib)] == [2, 4] and selected() == before
        start()
        yield from ready(0)
        send('P')
        yield from ready(1)
        send('select')
        yield
        assert not cull._active and selected() == [2] and photos[0].flagged
        assert not opened and window.scene == photos[0].scene
        start()
        yield from ready(0)
        send('RIGHT_ARROW')
        yield from ready(1)
        send('RET')
        yield
        assert not cull._active and opened == [photos[4].uid] and window.scene == photos[4].scene
        assert selected() == [4]
        while not photos[4].image or bpy.app.is_job_running('COMPOSITE'):
            yield
        with bpy.context.temp_override(window=window, area=canvas, region=region):
            assert bpy.ops.ed.undo_push(message='Before review') == {'FINISHED'}
        start()
        yield from ready(1)
        send('P')
        yield from ready(1)
        send('ZERO')
        yield from ready(1)
        send('done')
        yield
        assert photos[4].flagged and photos[4].rating == 0
        with bpy.context.temp_override(window=window, area=canvas, region=region):
            assert bpy.ops.ed.undo() == {'FINISHED'}
        yield
        photo = catalog.library(bpy.context).photos[4]
        assert not photo.flagged and photo.rating == 4
    finally:
        jobs.open_preview = original
    print('PASS Quick Cull comparison, ratings, session undo, filter, cancel, select and single activation', flush=True)


scratch = TemporaryDirectory(prefix='quick-cull-')
steps = test(Path(scratch.name))
deadline = monotonic() + 100


def tick():
    try:
        assert monotonic() < deadline
        next(steps)
        return .075
    except StopIteration:
        marker.write_text('PASS')
    except Exception:
        traceback.print_exc()
    cull.stop()
    jobs.stop_previews()
    scratch.cleanup()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=.8)
