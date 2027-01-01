# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender. Exercise physical center selection and the single warm continuation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bl_ext.user_default.raw_photo_editor import jobs, preview_guard, viewport_tile as tiles


def check(folder, move=False, closed=False):
    view = SimpleNamespace(center=(.46, .51), key=(7, 2, 3, 4, 101))
    size, span = (3600, 2400), (1000, 860)
    recipe = dict(grain=True, grain_model=1, parameters=dict(filmFormat=4))
    scene, region = SimpleNamespace(session_uid=7), SimpleNamespace(as_pointer=lambda: 101)
    detail = tiles._Detail((), view, (), size, recipe, {}, 1., preview_guard.detail_revision)
    shared = Mock()
    shared.poll.return_value = None
    full = tiles.film_tile.plan(recipe, size, view.center, span)
    first = tiles._priority_plan(detail, full, view.center)
    assert first['box'] == detail.pilot != full['box']
    x, y, r, t = detail.pilot
    assert x <= 3600*.46 <= r and y <= 2400*.51 <= t and r-x == t-y == 512
    for plan in first, full:
        l, b, right, top = plan['padded']
        assert plan['recipe']['_tile'] == (3600, 2400, l, 2400-top)
    with (patch.object(tiles, '_detail', detail), patch.object(tiles, 'sys', SimpleNamespace(platform='darwin')),
          patch.object(jobs, '_start', side_effect=AssertionError('extra renderer'))):
        tiles._send(detail, first, folder, shared, first=True)
        (folder / 'detail.json').unlink()
        assert tiles.progress(scene, region) == (0, 5)
        assert tiles.progress(SimpleNamespace(session_uid=8), region) is None
        assert tiles.progress(scene, SimpleNamespace(as_pointer=lambda: 102)) is None
        detail.tiles.append(detail.pending)
        detail.pending = None
        slot = detail.slot
        detail.span = span
        tiles._move(detail, (view.center, span), 1.)
        tiles._pan(detail, 2.)
        assert not detail.pending and detail.expand
        detail.drawn = True
        detail.staged = ('source',)
        tiles._pan(detail, 2.)
        assert not detail.pending and detail.expand
        assert tiles.progress(scene, region) == (1, 5)
        detail.prebind, detail.staged = detail.staged, ()
        if move:
            tiles._move(detail, ((.85, .7), span), 2.)
        if closed:
            slot.rmdir()
        tiles._pan(detail, 2.2)
        assert not detail.expand
        if closed:
            assert not detail.pending and not detail.worker
        else:
            item = tiles.film_session._take_pan(slot)
            expected = tiles.film_tile.visible_box(size, (.85, .7) if move else view.center, span)
            assert tuple(item['plan']['box']) == expected == detail.pending.box
            assert detail.pending.process is shared and not detail.worker
            assert tiles.progress(scene, region) == ((0 if move else 1), 5)
        detail.revision -= 1
        assert tiles.progress(scene, region) is None
        tiles.clear()

    for center in ((0., 1.), (1., 0.)):
        edge = tiles.film_tile.plan(recipe, size, center, span)
        first = tiles._priority_plan(detail, edge, center)
        assert all(start <= c * n <= end for start, c, n, end in zip(first['box'], center, size, first['box'][2:]))
    small = tiles.film_tile.plan(recipe, size, view.center, (220, 280))
    assert tiles._priority_plan(detail, small, view.center) is small
    wide = tiles.film_tile.plan(recipe, size, view.center, (1700, 1350))
    assert not tiles._can_pan(wide, shared=True) and tiles._priority_plan(detail, wide, view.center) is wide
    for option in (dict(halation=True), dict(effects=dict(cameraDiffusionEnabled=True))):
        assert tiles.film_tile.plan(dict(recipe, **option), size, view.center, span) is None


with TemporaryDirectory() as scratch:
    for move, closed in ((False, False), (True, False), (False, True)):
        check(Path(scratch), move, closed)
print('PASS center-first render, exact pitch, latest pan, Mac handoff, expiry, progress and no extra renderer')
