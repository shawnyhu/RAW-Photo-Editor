# SPDX-License-Identifier: GPL-3.0-or-later
"""Reject stale crops in the installed six-effect pinned Viewer.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 -P tests/focus_cache_guards.py -P tests/adaptive_preview_ui.py \
    -- /path/to/fresh-marker --pinned-paint
"""
from pathlib import Path
import os
import sys
from unittest.mock import patch

import bpy

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview, catalog, edited_preview, film_preview, focus_cache, focus_stamp,
    native_effects, preview_guard, preview_view,
)


assert not bpy.app.background and sys.argv[-1] == '--pinned-paint'
assert any(Path(arg).name == 'adaptive_preview_ui.py' for arg in sys.argv)


def check(context, photo):
    scene, window = context.scene, context.window
    assert photo.scene == scene and not preview_guard.busy()
    assert context.window_manager.blender_raw_keep_focus and not edited_preview._fit_requests
    focus = preview_view.capture_focus(context, photo)
    assert focus and not focus_cache.active()
    entry = focus_cache._entries[scene.session_uid]
    assert entry.pixels.flags.owndata and entry.pixels.flags.c_contiguous
    assert sum(item.pixels.nbytes for item in focus_cache._entries.values()) <= focus_cache._MAX_BYTES
    # The cache must retain the final post-Level pixels, including the
    # exact grain realization. Compare five full-float samples in the Viewer.
    viewer = context.space_data.image
    x, y = entry.origin
    height, width = entry.pixels.shape[:2]
    for i, j in ((0, 0), (0, height-1), (width-1, 0), (width-1, height-1), (width//2, height//2)):
        k = 4*((y+j)*viewer.size[0]+x+i)
        assert tuple(entry.pixels[j, i]) == tuple(viewer.pixels[k:k+4])
    baseline = focus_stamp.stamp(scene, photo)
    assert baseline is not None
    # Simulate normal byte-budget trimming on a different, idle photo.
    # Checking the file identity must neither fault the full EXR back in
    # nor allow a fresh capture that lacks a resident completed scan.
    other = next(p for p in catalog.library(context).photos if p.name == 'blue.jpg')
    scan = film_preview._result_image(native_effects.effect_node(other.scene.compositor_effects[4]))
    original = focus_cache._entries[other.scene.session_uid].stamp
    assert other.scene != scene and not preview_guard.busy()
    scan.buffers_free()
    assert not scan.has_data
    assert focus_stamp.stamp(other.scene, other) == original and not scan.has_data
    assert focus_stamp.stamp(other.scene, other, stack=original[0]) is None
    fingerprint = focus_stamp._file
    path = Path(bpy.path.abspath(scan.filepath))
    with patch.object(focus_stamp, '_file', side_effect=lambda p: ('changed',) if p == path else fingerprint(p)):
        assert focus_stamp.stamp(other.scene, other) != original
    assert not scan.has_data
    print('PASS unloaded Film scan verified without reloading, changed scan rejected', flush=True)
    request = edited_preview._FitRequest(window.screen.session_uid, scene.session_uid, photo.uid, focus=focus)

    def offer():
        # Replay a real cached crop and matching keyboard request without
        # launching a new compositor job or drawing from a test timer.
        focus_cache.clear()
        focus_cache._entries[scene.session_uid] = entry
        focus_cache.show(context, photo, request)
        # active() is false until GPU upload. Check whether a draw has
        # been armed, without trying to allocate a texture in a timer.
        return focus_cache._overlay is not None

    def reject(reason):
        assert focus_stamp.stamp(scene, photo) != baseline, reason
        assert not offer(), 'Stale crop accepted after ' + reason

    with patch.dict(edited_preview._fit_requests, {window.as_pointer(): request}):
        for handlers in (bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre, bpy.app.handlers.load_pre):
            assert offer(), 'Unchanged photo did not hit the cache'
            assert focus_cache._position(context, focus_cache._overlay) is not None
            # Invoke only the registered cache handler. Never undo the actual
            # test scene while the harness is holding its RNA references.
            assert focus_cache.clear in handlers
            focus_cache.clear(None)
            assert focus_cache._overlay is None and not focus_cache._entries

        developer = native_effects.effect_node(scene.compositor_effects[1])
        levels = native_effects.effect_node(scene.compositor_effects[5])
        for owner, key, value in ((scene.view_settings, 'gamma', 1.25),
                                  (scene.view_settings, 'exposure', .5),
                                  (scene.render, 'resolution_percentage', 90),
                                  (scene.render, 'pixel_aspect_x', 1.1),
                                  (levels, 'mute', True),
                                  (developer, 'exposure', developer.exposure + .5),
                                  (levels, 'auto_level', not levels.auto_level)):
            initial = getattr(owner, key)
            assert initial != value and offer(), key
            try:
                setattr(owner, key, value)
                # Reproduce the draw's checks for a change made after show().
                focus_cache.reap()
                state = focus_cache._overlay
                assert state is None or focus_cache._position(context, state) is None, key
                reject(key)
            finally:
                setattr(owner, key, initial)

        # The source is a generated JPEG. Keep the path, size, loaded Reader
        # and Film result unchanged while making only the file stamp differ.
        assert offer()
        path = catalog.linked_file(photo)
        assert path.name == 'red.jpg' and path.parent.name.startswith('photo-preview-ui-')
        before = path.stat()
        try:
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 5_000_000_000))
            reject('source replacement')
        finally:
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            focus_cache.clear()
    print('PASS pinned crop rejects display, exposure, levels and changed source, clears on history and load',
          flush=True)


# Run after the six real switches have settled and before the companion
# script writes its success marker. A failed assertion must suppress it.
stop = film_preview._stop


def check_before_shutdown():
    film_preview._stop = stop
    try:
        photo = adaptive_preview._visible()
        assert photo and photo.name == 'red.jpg'
        window, area, region = tuple(preview_view._viewers(photo.scene))[0]
        with bpy.context.temp_override(window=window, area=area, region=region):
            check(bpy.context, photo)
    finally:
        stop()


film_preview._stop = check_before_shutdown
