# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise native history and capture a fresh pinned crop after each step.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 -P tests/focus_history_ui.py -P tests/adaptive_preview_ui.py \
    -- /path/to/fresh-marker --pinned-paint
"""
from pathlib import Path
import sys
from time import monotonic

import bpy

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview, focus_cache, focus_stamp, native_effects, preview_guard,
)


assert not bpy.app.background and sys.argv[-1] == '--pinned-paint'
assert any(Path(arg).name == 'adaptive_preview_ui.py' for arg in sys.argv)


def editor():
    window = bpy.context.window_manager.windows[0]
    area = next(a for a in window.screen.areas if a.type == 'IMAGE_EDITOR')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(window=window, area=area, region=region)


def levels():
    scene = bpy.context.window_manager.windows[0].scene
    return native_effects.effect_node(scene.compositor_effects[5])


def current_crop():
    # Read all RNA anew. Only a boolean escapes into the generator.
    if preview_guard.busy():
        return False
    photo = adaptive_preview._visible()
    if not photo or photo.name != 'red.jpg':
        return False
    saved = focus_cache._entries.get(photo.scene.session_uid)
    return bool(saved and saved.pixels.size and saved.stamp == focus_stamp.stamp(photo.scene, photo))


def recapture(expected, stage):
    assert levels().auto_level == expected, stage
    with editor():
        # A history change can restore the exact same active card. Request
        # a fresh native composite even when Blender has kept the old Viewer.
        bpy.context.scene.compositor_effects.active = bpy.context.scene.compositor_effects[5]
        bpy.context.area.tag_redraw()
    start = monotonic()
    yield
    while not current_crop():
        assert monotonic() - start < 120, ('No fresh pinned crop after', stage)
        yield
    assert levels().auto_level == expected, stage
    print('FOCUS_HISTORY', stage, 'Auto Level', expected, 'new crop', flush=True)


def with_history(chart_steps):
    yield from chart_steps
    # The fixture generator is exhausted, so its scene, effects and window
    # references do not survive the first native undo.
    assert current_crop(), 'The six switches did not leave a reusable red Viewer'
    bpy.context.preferences.edit.use_global_undo = True
    initial = levels().auto_level
    with editor():
        assert bpy.ops.ed.undo_push(message='Before pinned Levels change') == {'FINISHED'}
        levels().auto_level = not initial
        assert bpy.ops.ed.undo_push(message='Change pinned Levels') == {'FINISHED'}
    yield from recapture(not initial, 'edit')
    for action, expected in (('undo', initial), ('redo', not initial)):
        assert current_crop()
        with editor():
            assert getattr(bpy.ops.ed, action)() == {'FINISHED'}
        # Check synchronously before the timer can quietly repopulate the
        # cache. The next step must rebuild it from a completed Viewer.
        assert not focus_cache._entries and focus_cache._overlay is None, action
        yield
        yield from recapture(expected, action)
    print('PASS real undo and redo clear pinned crops and rebuild the edited Viewer', flush=True)


# Extend only the companion script's generator, preserving its normal
# marker, exception reporting, cleanup and exit. Restore the timer API
# immediately, before the window opens or any operator runs.
register = bpy.app.timers.register


def register_fixture(callback, *args, **kwargs):
    code = getattr(callback, '__code__', None)
    if code and code.co_name == 'tick' and Path(code.co_filename).name == 'adaptive_preview_ui.py':
        bpy.app.timers.register = register
        state = callback.__globals__
        state['steps'] = with_history(state['steps'])
    return register(callback, *args, **kwargs)


bpy.app.timers.register = register_fixture
