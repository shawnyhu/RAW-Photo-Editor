# SPDX-License-Identifier: GPL-3.0-or-later
"""blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/quick_cull_state.py"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import bpy
import numpy as np

if "bl_ext.user_default.raw_photo_editor" in bpy.context.preferences.addons:
    from bl_ext.user_default.raw_photo_editor import cull_preview, filters, quick_cull
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from blender_raw import cull_preview, filters, quick_cull


def gallery():
    # Duplicate filenames and a hidden, selected pick must not confuse identity.
    photos = [Obj(uid=str(i), name='same.jpg', filepath=f'{i}/same.jpg', scene=object(),
                  tags='Portrait' if i != 1 else '', rating=1 if i == 3 else 3,
                  flagged=i == 5, selected=i in {1, 5}, capture_date='', packed=False,
                  source_absolute='') for i in range(7)]
    return Obj(photos=photos, query='portrait', min_rating=3, flag_filter='UNFLAGGED',
               format_filter='JPG', date_filter='ALL', date_start='', date_end='', active_index=6)


def decisions(lib):
    return [(p.uid, p.rating, p.flagged, p.selected) for p in lib.photos]


def review():
    lib = gallery()
    original = decisions(lib)
    shown = filters.filtered(lib)
    state = quick_cull.Review(shown, lib.photos[2].scene)
    assert [e.index for e in state.entries] == [0, 2, 4, 6] and state.index == 1
    assert quick_cull.Review(shown, lib.photos[5].scene).index == 0
    state.compare()
    assert (state.reference, state.index) == (1, 2)
    state.move(-1)
    assert state.index == 0 and state.neighbor(-1) is None
    state.move(-1)
    assert state.index == 0
    state.mark('pick')
    assert state.picks == 1 and state.index == 2  # Skip the reference in both directions.
    state.mark('0', shift=True)
    assert state.index == 2 and state.values(2) == (0, False)
    state.mark('5')
    state.mark('pick')
    assert state.index == 3 and state.picks == 2 and state.neighbor(1) is None
    state.compare()
    state.compare()
    assert (state.reference, state.index) == (3, 2)
    state.history(False)
    assert state.reference is None and state.index == 3 and state.picks == 1
    state.history(False)
    assert state.index == 2 and state.values(2) == (0, False)
    state.history(True)
    assert state.values(2) == (5, False)
    state.advance = False
    state.mark('3')
    assert state.index == 2 and 2 not in state.changes and not state.redo
    state.mark('pick', shift=True)
    assert state.index == 3 and state.picks == 2
    # The review order remains fixed even when decisions would hide a photo.
    assert decisions(lib) == original and filters.filtered(lib) == shown
    state.commit(lib)
    assert [i for i, _ in filters.filtered(lib)] == [2, 6]
    assert [i for i, p in enumerate(lib.photos) if p.selected] == [1, 5]
    assert [i for i, p in enumerate(lib.photos) if p.flagged] == [0, 4, 5]
    assert lib.active_index == 6

    single = quick_cull.Review(shown[:1], None)
    single.compare()
    single.mark('unpick')
    assert single.reference is None and single.index == 0 and single.picks == 0
    single.history(False)
    assert not single.changes and single.picks == 1
    single.history(True)
    assert single.picks == 0
    print('PASS Quick Cull frozen filters, comparison, boundaries, advance, undo and redo')


def commit():
    lib = gallery()
    lib.flag_filter = 'ALL'
    state = quick_cull.Review(filters.filtered(lib), lib.photos[2].scene)
    assert state.picks == 1
    state.mark('pick')
    state.mark('5')
    state.commit(lib, select_picks=True)
    assert [i for i, p in enumerate(lib.photos) if p.selected] == [2, 5]
    assert lib.photos[4].rating == 5 and lib.active_index == 6

    for conflict in ('rating', 'flag', 'path', 'reorder', 'remove', 'unchanged_pick'):
        lib = gallery()
        state = quick_cull.Review(filters.filtered(lib), lib.photos[0].scene)
        state.mark('pick')
        state.mark('4')
        if conflict == 'rating':
            lib.photos[2].rating = 0
        elif conflict == 'flag':
            lib.photos[2].flagged = True
        elif conflict == 'path':
            lib.photos[2].filepath = 'other.jpg'
        elif conflict == 'reorder':
            lib.photos[2], lib.photos[4] = lib.photos[4], lib.photos[2]
        elif conflict == 'remove':
            del lib.photos[2:]
        else:
            lib.photos[6].flagged = True  # Affects selection, even though we didn't edit it.
        before = decisions(lib)
        try:
            state.commit(lib, select_picks=conflict == 'unchanged_pick')
        except ValueError:
            assert decisions(lib) == before, conflict
        else:
            raise AssertionError(f'Accepted conflicting Quick Cull commit ({conflict})')
    print('PASS Quick Cull pick selection and atomic conflict handling')


def preview(folder):
    a, b, c = gallery().photos[:3]
    for photo in (a, b, c):
        photo.filepath = str(folder / f'{photo.uid}.jpg')
        Path(photo.filepath).write_bytes(b'photo')

    def start(request):
        assert request['mode'] == 'cull_previews'
        worker = Mock()
        worker.poll.return_value = None
        return worker, TemporaryDirectory(dir=folder)

    cache = cull_preview.Cache()
    pixels = np.full((2, 3, 3), 42, dtype=np.uint8)
    with (patch.object(cull_preview.jobs, '_start', side_effect=start) as launch,
          patch.object(cull_preview.jobs, '_terminate_worker') as terminate):
        cache.focus([a, b])
        assert not cache.tick() and launch.call_count == 1
        first = Path(cache.scratch.name)
        np.save(first / '0.npy', pixels)
        assert cache.tick() and cache.process is not None
        np.testing.assert_array_equal(cache.frames[a.uid], pixels)
        # Move while B is still being prepared. Only B survives from the old batch.
        cache.focus([b, c])
        assert a.uid not in cache.frames and not terminate.called
        np.save(first / '1.npy', pixels)
        cache.process.poll.return_value = 0
        assert cache.tick() and not first.exists() and launch.call_count == 2
        # macOS temporary directories may start under /var, a symlink to /private/var.
        assert launch.call_args.args[0]['items'] == [{'source': str(Path(c.filepath).resolve())}]
        np.testing.assert_array_equal(cache.frames[b.uid], pixels)
        second = Path(cache.scratch.name)
        np.save(second / '0.npy', pixels)
        Path(c.filepath).write_bytes(b'new original')
        cache.process.poll.return_value = 0
        assert cache.tick() and cache.frames[c.uid] is None and not second.exists()
        assert c.uid in cache.changed and not cache.current(c)
        Path(b.filepath).write_bytes(b'changed after load')
        cache.focus([b, c])
        assert not cache.frames and not cache.tick()
        interrupted, abandoned = cache.process, Path(cache.scratch.name)
        cache.focus([a])
        interrupted.kill.assert_called_once()
        assert not terminate.called and not cache.pending
        interrupted.poll.return_value = -9
        cache.focus([])
        cache.tick()
        assert not abandoned.exists() and not cache.pending and cache.process is None

        cache.focus([a, b, c])
        cache.tick()
        third = Path(cache.scratch.name)
        (third / '0.failed').write_text('failed', encoding='utf-8')
        np.save(third / '1.npy', pixels.astype(np.float32))
        assert cache.tick() and cache.frames == {a.uid: None, b.uid: None}
        cache.process.poll.return_value = 1  # Worker exited without writing slot two.
        assert cache.tick() and cache.frames[c.uid] is None and not third.exists()
        assert not cache.tick() and cache.process is None and not cache.pending

        cache.focus([])
        cache.focus([a])
        launch.side_effect = OSError('failed to start')
        assert cache.tick() and cache.frames[a.uid] is None and not cache.pending
        launch.side_effect = start
        cache.focus([c])
        cache.tick()
        overdue, expired = cache.process, Path(cache.scratch.name)
        with patch.object(cull_preview, 'monotonic', return_value=cache.started + 31):
            assert cache.tick() and cache.frames[c.uid] is None
        terminate.assert_called_with(overdue)
        assert not expired.exists() and not cache.pending and cache.process is None
        cache.focus([b])
        cache.tick()
        pending, scratch = cache.process, Path(cache.scratch.name)
        cache.close()
        cache.close()
        terminate.assert_called_with(pending)
        assert not scratch.exists() and cache.scratch is cache.process is None
        assert not cache.frames and not cache.sources and not cache.pending
    print('PASS Quick Cull partial batches, stale originals, switching, failed frames and cleanup')


review()
commit()
with TemporaryDirectory() as root:
    preview(Path(root))
