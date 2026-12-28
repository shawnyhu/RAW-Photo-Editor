# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender 5.3 installed UI. Run with --enable-event-simulate -P tests/retouch_mask_ui.py -- --installed.
Optional --photo GROUP.jpg --screenshots DIRECTORY for manual inspection.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import runpy
import sys
import traceback
from unittest.mock import patch

import bpy
import gpu
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    compositor, film_preview, native_effects, retouch_draw, retouch_editor as editor,
    retouch_node as retouch)

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='helpers')


def option(name):
    return Path(sys.argv[sys.argv.index(name)+1]) if name in sys.argv else None


def run(folder):
    window = bpy.context.window_manager.windows[0]
    original_scene = window.scene
    bpy.app.timers.unregister(film_preview._tick)
    window.event_simulate(type='ESC', value='PRESS')
    window.event_simulate(type='ESC', value='RELEASE')
    yield
    area = max(window.screen.areas, key=lambda a: a.width*a.height)
    area.type = 'IMAGE_EDITOR'
    region = next(r for r in area.regions if r.type == 'WINDOW')
    panel = next(a for a in window.screen.areas if a.type == 'PROPERTIES')
    controls = next(r for r in panel.regions if r.type == 'WINDOW')
    path = option('--photo')
    rgb = oiio.ImageBuf(str(path or Path(__file__).with_name('fixtures')/'astronaut.png')).get_pixels(oiio.FLOAT)
    if not path:
        rgb = np.tile(rgb, (1, 2, 1))
    pixels = np.ones((*rgb.shape[:2], 4), np.float32)
    pixels[..., :3] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055)**2.4)
    bpy.context.scene.blender_raw.owner = True
    photo, scene = helpers['make_photo'](folder, 'group', pixels)
    window.scene = scene
    photo.image['photo_editor_decode_cache'] = Path(photo.filepath).stem
    developer = native_effects.effect_node(scene.compositor_effects['Raw Developer'])
    compositor.apply_developer_image(developer, photo, photo.image)
    node = native_effects.effect_node(native_effects.create_effect(scene, retouch.TYPE))
    scene.compositor_effects.active = scene.compositor_effects['Raw Developer']
    original = area.spaces.active.image
    yield

    def invoke():
        with bpy.context.temp_override(window=window, area=panel, region=controls):
            assert bpy.ops.blender_raw.edit_skin_mask('INVOKE_DEFAULT', tree_name=node.id_data.name,
                                                     node_name=node.name) == {'RUNNING_MODAL'}

    def dormant():
        for _ in range(50):
            film_preview._tick()
            if node.status == film_preview._DEFERRED:
                assert not film_preview.busy() and not film_preview._result_image(node)
                return
            yield
        raise AssertionError(node.status)

    yield from dormant()
    invoke()
    frame = scene.frame_current
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='RIGHT_ARROW', value=value,
                              x=region.x+region.width//2, y=region.y+region.height//2)
    yield
    assert scene.frame_current == frame and editor._active and not editor._active.source
    print('PASS awaiting Retouch brush holds the timeline', flush=True)
    window.event_simulate(type='ESC', value='PRESS')
    window.event_simulate(type='ESC', value='RELEASE')
    for _ in range(20):
        yield
        if not editor._active:
            break
    assert not editor._active
    yield from dormant()
    invoke()
    for _ in range(50):
        film_preview._tick()
        if film_preview._job:
            break
        yield
    worker = film_preview._job
    assert worker and editor.editing(node)
    window.scene = original_scene
    for _ in range(50):
        yield
        film_preview._tick()
        if not film_preview.busy() and not editor._active:
            break
    assert worker.cancelled and not film_preview.busy() and not editor._active
    window.scene = scene
    yield
    yield from dormant()
    print('PASS Escape cancels the pending brush and switching photos stops detection', flush=True)

    def start():
        invoke()
        for _ in range(600):
            yield
            film_preview._tick()
            assert film_preview.preview_status(node)[0] != 'ERROR', node.status
            if editor._active and editor._active.buttons:
                return
        raise AssertionError('Missing mask controls')

    def capture(name):
        shot = []
        draw = retouch_draw.draw

        def read(operator):
            draw(operator)
            if bpy.context.region == region:
                w, h = region.width, region.height
                buf = gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 3, 0, 'FLOAT')
                shot.append(np.array(buf, dtype=np.float32).reshape(h, w, 3))

        with patch.object(retouch_draw, 'draw', side_effect=read):
            for _ in range(15):
                area.tag_redraw()
                yield
                if shot:
                    break
        assert shot and shot[0].max() > .5 and shot[0].std() > .05
        output = option('--screenshots')
        if output:
            output.mkdir(exist_ok=True, parents=True)
            frame = oiio.ImageBuf(np.ascontiguousarray(shot[0][::-1]))
            assert frame.write(str(output / (name+'.png')), oiio.UINT8)
        return shot[0]

    def event(kind, value, pt):
        x, y = pt
        window.event_simulate(type=kind, value=value, x=round(x+region.x), y=round(y+region.y))

    def click(pt, end=None, key='LEFTMOUSE'):
        event('MOUSEMOVE', 'NOTHING', pt)
        event(key, 'PRESS', pt)
        yield
        if end:
            event('MOUSEMOVE', 'NOTHING', end)
            yield
        event(key, 'RELEASE', end or pt)
        yield

    def button(name, fraction=.5):
        x, y, w, h = editor._active.buttons[name]
        yield from click((x+w*fraction, y+h*.5))

    yield from start()
    op = editor._active
    assert len(op.faces) >= 2
    print('Faces', len(op.faces), flush=True)
    yield from capture('group')
    idx = len(op.faces)//2
    x0, y0, x1, y1 = op.faces[idx]['box']
    yield from click(op.screen_point((x0+x1)/2, (y0+y1)/2))
    assert op.target == idx, op.target
    yield from button('ONLY')
    assert op.edits['rest'] == 0 and sum(op.edits['weights']) == 1
    yield from button('B&W')
    assert op.view == 1
    yield from capture('solo')
    yield from button('GUIDES')
    assert not op.guides
    yield from button('GUIDES')
    yield from button('weight', .55)
    assert abs(op.edits['weights'][idx] - .55) < .02
    yield from button('Overlay')
    zoom = op.zoom
    yield from button(idx)
    assert op.zoom > zoom and op.target == idx
    yield from button('NEXT')
    assert op.target == (idx+1) % len(op.faces)
    yield from button('PREV')
    assert op.target == idx
    yield from button('ERASE')
    assert op.tool == 'ERASE'
    center = (y0+y1)/2
    event('MOUSEMOVE', 'NOTHING', op.screen_point(x0+.25*(x1-x0), center))
    yield
    yield from capture('brush')
    start_pt = op.screen_point(x0, center)
    end_pt = op.screen_point(x1, center)
    before = op.mask.copy()
    yield from click(start_pt, end_pt)
    assert np.max(before-op.mask) > .25
    assert not node.mask_edits
    yield from button('UNDO')
    np.testing.assert_array_equal(op.mask, before)
    yield from button('REDO')
    assert np.max(before-op.mask) > .25
    yield from button('APPLY')
    assert editor._active is None and node.mask_edits and retouch.edited_image(node)
    assert area.spaces.active.image == original
    saved = node.mask_edits
    yield from start()
    yield from button('NONE')
    assert editor._active.mask.max() == 0.
    yield from button('ADD')
    yield from click(editor._active.screen_point(.5,.5))
    assert editor._active.mask.max() > .9
    yield from click((20,90), key='ESC')
    assert editor._active is None and node.mask_edits == saved
    assert area.spaces.active.image == original
    with bpy.context.temp_override(retouch_node=node):
        assert bpy.ops.blender_raw.reset_skin_mask() == {'FINISHED'}
    assert not node.mask_edits and not retouch.edited_image(node)
    print('PASS pick, solo, inspection, zoom, strength, brush, undo/redo, commit, cancel and reset', flush=True)


scratch = TemporaryDirectory()
steps = run(Path(scratch.name))


def tick():
    try:
        next(steps)
        return .12
    except StopIteration:
        print('RETOUCH_MASK_UI_PASS', flush=True)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    bpy.context.preferences.use_preferences_save = False
    bpy.context.preferences.view.use_save_prompt = False
    scratch.cleanup()
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
bpy.app.timers.register(tick, first_interval=.7)
