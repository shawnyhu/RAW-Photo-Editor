# SPDX-License-Identifier: GPL-3.0-or-later
"""Bound the pinned Viewer cache independently of screen size or GPU.

blender -b --offline-mode --python-exit-code 1 -P tests/focus_cache_limits.py
"""
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import numpy as np

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview, edited_preview, focus_cache as cache, focus_memory, jobs,
)


def check_large_refresh():
    active = Obj(enable_for_preview=True, node_group=Mock())
    muted = Obj(enable_for_preview=False, node_group=Mock())
    scene = Obj(compositor_effects=[active, muted, Obj(node_group=None)])
    with patch.object(cache.preview_guard, 'busy', return_value=False) as busy:
        request = edited_preview._FitRequest(1, 2, 'test')
        cache._refresh_large(scene, request)
        active.node_group.update_tag.assert_called_once_with()
        muted.node_group.update_tag.assert_not_called()
        assert not request.interrupted and not request.refresh_large
        for pending in (True, False):
            busy.return_value = pending
            cache._refresh_large(scene, request)
            assert request.interrupted and request.refresh_large
        active.node_group.update_tag.assert_called_once_with()
    print('PASS large Viewer refresh waits for idle and skips disabled groups')


def check_large_revisit():
    scene = Obj(session_uid=7)
    window = Obj(scene=scene)
    context = Obj(window=window, area=Mock(), space_data=Obj(),
                  window_manager=Obj(blender_raw_keep_focus=True, windows=[window]))
    photo = Obj(status='Ready')
    request = Obj(matches=lambda w: w == window, decode_key='',
                  focus=Obj(matches=lambda c: c == context))
    with (patch.object(cache, '_display', return_value=True),
          patch.object(cache, '_controls', return_value=()),
          patch.object(cache.focus_stamp, 'stamp', return_value=('current',)),
          patch.object(cache, '_refresh_large') as refresh):
        for guarded, size, saved, expected in (
                (True, (6048, 4032), 'current', True),
                (False, (6048, 4032), 'current', False),
                (True, (4000, 3000), 'current', False),
                (True, (6048, 4032), 'stale', False),
                (True, (6048, 4032), None, False)):
            cache.clear()
            refresh.reset_mock()
            request.focus.size = size
            if saved:
                view = Obj(size=size, image_width=size[0], image_height=size[1])
                cache._entries[scene.session_uid] = Obj(view=view, stamp=(saved,))
            with patch.object(cache, '_MAC_LARGE_REVISIT', guarded):
                cache.show(context, photo, request)
            assert bool(cache._overlay) == (saved == 'current')
            if expected:
                refresh.assert_called_once_with(scene, request)
            else:
                refresh.assert_not_called()
    cache.clear()
    print('PASS large Viewer refresh only on supported systems and validated warm crops above 12 MP')


def check():
    check_large_refresh()
    check_large_revisit()
    viewer = Obj(size=(128, 96))
    area = Obj(spaces=Obj(active=Obj(image=viewer)))
    manager = Obj(blender_raw_keep_focus=True, windows=[object()])
    photo = Obj(image=Obj(size=(128, 96)))
    view = Obj(size=photo.image.size, zoom=1., width=48, height=32, center=(.5, .5), key=(1, 2))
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
            view.width += 40
            capture(12)
            assert list(cache._entries) == [10, 11]
            view.width -= 40
        screen = Obj(size=(6048, 4032), width=1920, height=1080, center=(.5, .5))
        left, bottom, right, top = cache._bounds(screen)
        assert right-left >= 1924 and top-bottom >= 1084
        screen.width = 3000
        assert not cache._bounds(screen)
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
        with (patch.object(cache.preview_guard, 'busy', return_value=False),
              patch.object(jobs, 'export_running', return_value=False),
              patch.object(adaptive_preview, 'running', return_value=False),
              patch.object(focus_memory, 'available', return_value=0) as available,
              patch.object(cache, '_read_crop', wraps=cache._read_crop) as read):
            # Use a tiny buffer to exercise the large-Viewer code path.
            viewer.pixels = Obj(foreach_get=lambda out: np.copyto(out, source.ravel()))
            scene = Obj(session_uid=1)
            cache.remember(scene, photo, (), None, viewer)
            read.assert_not_called()
            assert not cache._entries
            available.return_value = 8 << 30
            cache.await_redraw([view])
            cache.remember(scene, photo, (), None, viewer)
            read.assert_not_called()
            assert not cache._entries
            cache.clear()
            for _ in range(3):
                cache.remember(scene, photo, (), None, viewer)
            read.assert_called_once()
            crop = cache._entries[1].pixels
            assert crop.flags.owndata and np.array_equal(crop, source[72:, :32])
            view.center = (.5, .5)
            cache.remember(scene, photo, (), None, viewer)
            assert read.call_count == 2 and cache._entries[1].origin == (32, 24)
            with patch.object(cache.focus_stamp, 'stamp', return_value=(2,)):
                cache.remember(scene, photo, (), None, viewer)
                assert read.call_count == 3
            cache.clear()
            for size in ((6048, 4032), (9504, 6336)):
                needed = 16*size[0]*size[1]
                available.return_value = needed + max(512 << 20, needed)
                assert focus_memory.permits(size)
                available.return_value -= 1
                assert not focus_memory.permits(size)
            available.return_value = 8 << 30
            assert not focus_memory.permits((12000, 8000))
            assert not focus_memory.permits((0, 0))
    print('PASS one large read per crop, independent storage, pressure and staging limits')
    print('PASS pinned cache ownership, eviction, byte limits, alpha, finite pixels and Viewer guards')


check()
