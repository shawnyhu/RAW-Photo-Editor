# SPDX-License-Identifier: GPL-3.0-or-later
"""Bound the pinned Viewer cache independently of screen size or GPU.

blender -b --offline-mode --python-exit-code 1 -P tests/focus_cache_limits.py
"""
from types import SimpleNamespace as Obj
from unittest.mock import patch

import numpy as np

from bl_ext.user_default.raw_photo_editor import adaptive_preview, edited_preview, focus_cache as cache


def check():
    viewer = object()
    area = Obj(spaces=Obj(active=Obj(image=viewer)))
    manager = Obj(blender_raw_keep_focus=True, windows=[object()])
    photo = Obj(image=Obj(size=(128, 96)))
    view = Obj(size=photo.image.size, zoom=1., width=48, height=32, center=(.5, .5))
    source = np.ones((96, 128, 4), dtype=np.float32)
    box_bytes = 64 * 48 * 16

    def capture(i, shown=viewer):
        cache.remember(Obj(session_uid=i), photo, (), source, shown)

    with (patch.object(cache, 'bpy', Obj(context=Obj(window_manager=manager))),
          patch.object(cache, '_display', return_value=True),
          patch.object(cache.preview_view, '_viewers', return_value=[(None, area, None)]),
          patch.object(cache.preview_view, '_snapshot', return_value=view),
          patch.object(edited_preview, 'fitting', return_value=False),
          patch.object(adaptive_preview, 'source_edge', return_value=128),
          patch.object(cache.focus_stamp, 'stamp', return_value=(1,))):
        cache.clear()
        for i in range(10):
            capture(i)
        assert list(cache._entries) == [6, 7, 8, 9]
        assert cache._entries[9].pixels.nbytes == box_bytes
        assert not np.shares_memory(cache._entries[9].pixels, source)
        capture(6)
        capture(10)
        assert list(cache._entries) == [8, 9, 6, 10]
        with patch.object(cache, '_MAX_BYTES', 2*box_bytes):
            capture(11)
            assert list(cache._entries) == [10, 11]
            view.width += 1
            capture(12)
            assert list(cache._entries) == [10, 11]
            view.width -= 1
        cache.clear()
        for channel, value in ((3, .5), (1, np.nan), (0, np.inf)):
            source[48, 64, channel] = value
            capture(1)
            assert not cache._entries
            source[48, 64, channel] = 1.
        capture(1, object())
        assert not cache._entries
        manager.windows.append(object())
        capture(1)
        assert not cache._entries
        manager.windows.pop()
        view.zoom = .5
        capture(1)
        assert not cache._entries
        view.zoom = 1.
        view.center = (0., 1.)
        capture(1)
        assert cache._entries[1].origin == (0, 72)
        assert cache._entries[1].pixels.shape == (24, 32, 4)
        cache.clear()
    print('PASS pinned cache ownership, eviction, byte limits, alpha, finite pixels and Viewer guards')


check()
