# SPDX-License-Identifier: GPL-3.0-or-later
"""Check point-centered 1:1, Reader refinement, double-click and real Z events.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 -P tests/focus_zoom_ui.py -- /path/to/fresh-marker
Append a local landscape photo and its expected developed width and height
to exercise the actual decoder instead of the built-in JPEG chart.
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

from bl_ext.user_default.raw_photo_editor import adaptive_preview, catalog, edited_preview, gallery, jobs


args = sys.argv[sys.argv.index('--') + 1:]
assert len(args) in {1, 4}
marker = Path(args[0])
assert not marker.exists() and not bpy.app.background


def test(folder):
    from bl_ext.user_default.raw_photo_editor.preview_view import at_actual_pixels
    assert at_actual_pixels(1921.5, 1920) and not at_actual_pixels(1924, 1920)
    assert at_actual_pixels(400.8, 400) and not at_actual_pixels(401.2, 400)
    window = bpy.context.window_manager.windows[0]
    bpy.context.preferences.use_preferences_save = False
    bpy.context.preferences.view.show_splash = False
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='ESC', value=value)
    yield
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        assert bpy.ops.blender_raw.new_workspace() == {'FINISHED'}
    while not window.workspace.get('blender_raw_workspace') or gallery._timers:
        yield
    if len(args) == 4:
        path = Path(args[1]).resolve(strict=True)
        size = int(args[2]), int(args[3])
    else:
        path = folder / 'test.jpg'
        size = (1920, 1080)
        with closing(oiio.ImageOutput.create(str(path))) as writer:
            assert writer.open(str(path), oiio.ImageSpec(*size, 3, oiio.UINT8))
            assert writer.write_image(np.full((*size[::-1], 3), 128, np.uint8))
    assert bpy.ops.blender_raw.import_photos(filepath=str(path)) == {'FINISHED'}
    photo = catalog.library(bpy.context).photos[0]
    photo.scene.render.compositor_device = 'CPU'
    assert bpy.ops.blender_raw.open_photo(uid=photo.uid) == {'FINISHED'}
    area = next(a for a in window.screen.areas if a.type == 'IMAGE_EDITOR')
    space = area.spaces.active
    region = next(r for r in area.regions if r.type == 'WINDOW')

    def context():
        return bpy.context.temp_override(window=window, area=area, region=region)

    def framing():
        a, b = region.view2d.region_to_view(0, 0)
        c, d = region.view2d.region_to_view(region.width, region.height)
        return ((a+c)/2, (b+d)/2), region.width / (c-a)

    def focus(x, y):
        # Blender's event_simulate only accepts PRESS, RELEASE or NOTHING.
        # Verify the merged double-click keymap, then invoke at a real mouse position.
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=region.x+x, y=region.y+y)
        yield
        with context():
            result = bpy.ops.blender_raw.focus_at_cursor('INVOKE_DEFAULT')
        yield
        return result

    def press_z(x, y):
        point = dict(x=region.x+x, y=region.y+y)
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', **point)
        for value in ('PRESS', 'RELEASE'):
            window.event_simulate(type='Z', value=value, **point)
        yield

    def image_bindings():
        return bpy.context.window_manager.keyconfigs.user.keymaps['Image'].keymap_items

    while (adaptive_preview._visible() != photo or edited_preview.fitting(photo.scene)
           or not space.image or not space.image.has_data or bpy.app.is_job_running('COMPOSITE')):
        assert not photo.error, photo.error
        yield
    yield
    keys = [k for k in image_bindings() if k.idname == 'blender_raw.focus_at_cursor']
    assert sorted((k.type, k.value) for k in keys) == [('LEFTMOUSE', 'DOUBLE_CLICK'), ('Z', 'PRESS')]
    assert all(k.active and not (k.repeat or k.ctrl or k.alt or k.shift or k.oskey or k.any) for k in keys)
    assert adaptive_preview._focus_z_bound(bpy.context)
    assert max(space.image.size) < max(size)
    assert adaptive_preview.source_edge(photo) == max(size), (adaptive_preview.source_edge(photo), size)
    center, fit = framing()
    assert abs(center[0]-.5) < .01 and abs(center[1]-.5) < .01
    assert (yield from focus(60, 45)) == {'PASS_THROUGH'}
    yield from press_z(60, 45)
    assert abs(framing()[1] - fit) < .1
    with context():
        assert bpy.ops.wm.tool_set_by_id(name='builtin.annotate') == {'FINISHED'}
        assert not bpy.ops.blender_raw.focus_at_cursor.poll()
        assert bpy.ops.wm.tool_set_by_id(name='builtin.sample') == {'FINISHED'}
        space.show_repeat = True
        assert not bpy.ops.blender_raw.focus_at_cursor.poll()
        space.show_repeat = False
        assert bpy.ops.blender_raw.focus_at_cursor.poll()
        assert bpy.ops.image.view_pan(offset=(37.5, -21.5)) == {'FINISHED'}
    yield
    # In overlap mode Scopes may cover the native center of the Viewer.
    panel = next(r for r in area.regions if r.type == 'UI')
    right = min(region.width, panel.x-region.x) if space.show_region_ui and panel.width > 2 else region.width
    tools = next(r for r in area.regions if r.type == 'TOOLS')
    left = max(0, tools.x+tools.width-region.x) if space.show_region_toolbar and tools.width > 2 else 0
    cx, cy = (left+right)//2, region.height//2
    x, y = round(left+.6*(right-left)), cy-28
    expected = region.view2d.region_to_view(x, y)
    yield from press_z(x, y)
    while (tuple(space.image.size) != size or adaptive_preview._swap or bpy.app.is_job_running('COMPOSITE')):
        assert not photo.error, photo.error
        yield
    yield
    center = region.view2d.region_to_view(cx, cy)
    _, width = framing()
    print(f'FOCUS_VIEW {size} displayed width {width:.3f} px', flush=True)
    error = max(abs(old-new)*n for old, new, n in zip(expected, center, size))
    assert abs(width-size[0]) < 1. and error < 1., (center, expected, width, error)
    yield from press_z(cx, cy)
    center, width = framing()
    assert abs(width-fit) < .02 * fit and max(abs(c-.5) for c in center) < .01, (center, width, fit)

    def z_binding():
        return next(k for k in image_bindings() if k.idname == 'blender_raw.focus_at_cursor' and k.type == 'Z')

    z_binding().active = False
    try:
        yield
        assert not adaptive_preview._focus_z_bound(bpy.context)
        yield from press_z(cx, cy)
        assert abs(framing()[1] - fit) < .02 * fit
    finally:
        z_binding().active = True
    yield
    assert adaptive_preview._focus_z_bound(bpy.context)

    # A custom unmodified Z must still work, even when added after registration.
    # Use a non-modal Blender command so we can observe which action won.
    image_bindings().new('image.view_zoom_ratio', 'Z', 'PRESS').properties.ratio = .5
    try:
        yield
        assert not adaptive_preview._focus_z_bound(bpy.context)
        yield from press_z(cx, cy)
        assert abs(space.zoom_percentage - 50.) < .1, space.zoom_percentage
    finally:
        bindings = image_bindings()
        custom, = [k for k in bindings if k.idname == 'image.view_zoom_ratio' and k.type == 'Z']
        bindings.remove(custom)
    yield
    assert adaptive_preview._focus_z_bound(bpy.context)
    assert (yield from focus(cx, cy)) == {'FINISHED'}
    assert abs(framing()[1] - size[0]) < 1.
    assert (yield from focus(cx, cy)) == {'FINISHED'}
    assert abs(framing()[1] - fit) < .02 * fit
    print(f'PASS Z and double-click centered to {error:.3f} px after refinement, Fit and custom Z', flush=True)


scratch = TemporaryDirectory(prefix='focus-zoom-')
steps = test(Path(scratch.name))
deadline = monotonic() + 70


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
