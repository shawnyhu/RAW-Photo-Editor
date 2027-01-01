# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise pan scheduling without starting another renderer.

blender -b --offline-mode --python-exit-code 1 -P tests/viewport_queue.py
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

from bl_ext.user_default.raw_photo_editor import film_preview, focus_memory, jobs, preview_guard, viewport_tile as queue


def preparation(folder):
    worker = Mock(folder=folder, last=0.)
    worker.process.poll.return_value = None
    hint = folder / 'prepare-detail'
    scene = Mock()
    view = Mock(zoom=1., size=(1200, 800))
    node = Mock(status='Ready')
    with (patch.object(film_preview, '_session', worker),
          patch.object(film_preview, '_result_image', return_value=None) as image,
          patch.object(film_preview, '_worker_phase', return_value='PROCESSING') as phase,
          patch.object(film_preview, 'busy', return_value=True) as busy,
          patch.object(queue, '_stack', return_value=(node,)),
          patch.object(jobs, '_start', side_effect=AssertionError('extra process'))):
        assert not queue.waiting_for_fit(scene, [view], 3600, 1.)
        view.zoom = 3.
        assert queue.waiting_for_fit(scene, [view], 3600, 1.)
        job = Mock(interactive=True, draft=False, key=film_preview._key(node))
        job.process.poll.return_value = None
        with patch.object(film_preview, '_job', job):
            assert queue.waiting_for_fit(scene, [view], 3600, 9.)
            assert not queue.waiting_for_fit(scene, [view], 3600, 25.)
            phase.return_value = 'QUEUED'
            assert not queue.waiting_for_fit(scene, [view], 3600, 9.)
            phase.return_value = 'PROCESSING'
            job.key = ('other', 'film')
            assert not queue.waiting_for_fit(scene, [view], 3600, 9.)
        phase.return_value = None  # An unrelated job cannot block this Reader.
        assert not queue.waiting_for_fit(scene, [view], 3600, 1.)
        image.return_value = Mock()
        queue.prepare(scene, [view], 3600)
        assert not hint.exists()
        busy.return_value = False
        queue.prepare(scene, [view], 3600)
        assert hint.is_file() and worker.last > 0.
        hint.unlink()
        worker.process.poll.return_value = 1
        queue.prepare(scene, [view], 3600)
        assert not hint.exists()
    print('PASS detail preparation in an idle child, matching Fit scan only')


def staged_timeout(folder):
    detail = queue._Detail((), None, (), (3600, 2400), {}, {}, 5., preview_guard.detail_revision)
    queue._detail = detail
    assert not queue.wait_for_paint(5.1)
    detail.staged = (1, folder, (), ())
    assert queue.wait_for_paint(5.1)
    assert not queue.wait_for_paint(7.5)  # Hidden image editor.
    detail.tiles = [queue._Tile((1, 2, 5, 6), folder / 'a.npy', texture=object())]
    detail.first_paint = 5.4
    assert queue.wait_for_paint(5.45) and not queue.wait_for_paint(5.6)
    detail.warm_pan = True
    assert queue.wait_for_paint(5.9)
    for platform, limit in (('darwin', 2.5), ('win32', 10.)):
        with patch.object(queue, 'sys', Mock(platform=platform)):
            assert queue.wait_for_paint(detail.started + limit - .01)
            assert not queue.wait_for_paint(detail.started + limit)
    detail.warm_pan = False
    detail.tiles.append(queue._Tile((6, 2, 9, 6), folder / 'b.npy'))
    assert queue.wait_for_paint(6.)
    detail.tiles[-1].texture = object()
    detail.pan_paint = 6.
    assert queue.wait_for_paint(6.02) and not queue.wait_for_paint(6.1)
    with patch.object(queue, 'sys', Mock(platform='win32')):
        assert not queue.wait_for_paint(7.51)  # No pending pan. Do not wait for the cap.
    preview_guard.invalidate_focus()
    assert detail.invalidated()
    queue.during_composite()
    assert not queue.active()
    print('PASS staged zoom, warm pan, deadline and grade invalidation while busy')


def pan_deadlines(folder):
    detail = queue._Detail((), None, (), (3600, 2400), {}, {}, 1., preview_guard.detail_revision)
    queue._detail = detail
    origin = (.1, .5), (320, 240)
    queue._move(detail, origin, 1.)
    assert detail.due == 1.065
    detail.slot = folder / 'test.slot'
    detail.slot.mkdir()
    detail.tiles = [queue._Tile((0, 1000, 512, 1400), folder / 'uploaded.npy')]
    detail.demand = ()
    detail.responsive_until = 2.32
    with patch.object(queue.time, 'monotonic', return_value=2.):
        assert queue.next_poll(.06) == .024
        queue._move(detail, origin, 2.)
        assert .017 < queue.next_poll(.06) < .019
    with patch.object(jobs, '_start', side_effect=AssertionError('cold child mid-drag')):
        # A new view every 10 ms must neither postpone the offer forever
        # nor enqueue all the intermediate positions.
        for i in range(13):
            now = 2. + i / 100
            queue._move(detail, ((.1 + .05*i, .5), origin[1]), now)
            assert not detail.pending
            queue._pan(detail, now)
        assert detail.pending and detail.pending.box[0] < .7*3600 < detail.pending.box[2]
        with patch.object(queue.time, 'monotonic', return_value=2.2):
            assert queue.next_poll(.06) == .016
        with patch.object(queue.time, 'monotonic', return_value=4.2):
            assert queue.next_poll(.06) == .06
        assert queue.film_session._take_pan(folder / 'test.slot')['name'] == detail.pending.path.stem
        detail.pending = None
        detail.slot = folder / 'expired.slot'
        queue._move(detail, ((.8, .5), origin[1]), 3.)
        queue._pan(detail, 3.025)
        assert not detail.pending and detail.demand and detail.due == 3.065
    queue.clear()
    assert queue.next_poll(.06) == .06
    print('PASS coalesced continuous pan, latest location at deadline and normal idle cadence')


def reverse_pan(folder):
    size = (3600, 2400)
    origin = ((.5, .5), (800., 600.))
    box = queue.film_tile.visible_box(size, *origin)
    cached = queue._Tile(box, folder / 'cached.npy', texture=object())
    stale = queue._Tile(queue.film_tile.visible_box(size, (.58, .5), origin[1]), folder / 'late.npy')
    x, y, r, t = stale.box
    np.save(stale.path, np.ones((t-y, r-x, 4), dtype=np.float32))
    detail = queue._Detail((), None, (), size, {}, {}, 1., preview_guard.detail_revision,
                           pending=stale, tiles=[cached], demand=origin, due=2.)
    visible = (1400., 900., 2200., 1500.)
    with (patch.object(queue, '_detail', detail),
          patch.object(queue.film_tile, 'plan', side_effect=AssertionError('replanned a cached pan'))):
        queue.load()
        assert not detail.pending and detail.tiles[-1] is cached and detail.demand == origin
        assert queue._draw_tiles(detail.tiles, size, visible) == (cached,)
        assert stale.texture is None and stale.pixels is not None
        queue._pan(detail, 2.1)
        assert not detail.demand and not detail.pending

    # Preserve the exact blend order for an unfinished upload, fractional
    # pans into any feather region and the opposite side of a photo edge.
    tiles = detail.tiles
    cached.texture = Mock(complete=False)
    assert queue._draw_tiles(tiles, size, visible) is tiles
    cached.texture = None
    assert queue._draw_tiles(tiles, size, visible) is tiles
    cached.texture = Mock(complete=True)
    margin = queue.film_tile.FEATHER
    x, y, r, t = box
    inner = (x + margin, y + margin, r - margin, t - margin)
    assert queue._draw_tiles(tiles, size, inner) == (cached,)
    for i in range(4):
        moved = list(inner)
        moved[i] += -.125 if i < 2 else .125
        assert queue._draw_tiles(tiles, size, moved) is tiles
    cached.box = (0, 0, 600, 500)
    assert queue._draw_tiles(tiles, size, (-18., -42., 500., 400.)) == (cached,)
    assert queue._draw_tiles(tiles, size, (-18., -42., 590., 400.)) is tiles
    assert detail.tiles == [stale, cached]
    print('PASS reverse pan before debounce, opaque occlusion, unfinished mosaic and feather fallback')


def large_pan(folder):
    # A single serial handoff costs one bounded region, not a second
    # concurrent full-resolution renderer. Try both a live and a closed slot.
    for accepting in (True, False):
        recipe = dict(grain=True, grain_model=1)
        detail = queue._Detail((), None, (), (7008, 4672), recipe, {}, 1., preview_guard.detail_revision)
        queue._detail = detail
        plan = queue.film_tile.plan(recipe, detail.size, (.2, .5), (320, 240))
        assert plan and not queue._can_pan(plan) and queue._can_pan(plan, shared=True)
        oversized = dict(plan, padded=(0, 0, 2000, 1501))
        assert not queue._can_pan(oversized, shared=True)
        shared = Mock()
        queue._send(detail, plan, folder, shared, first=True)
        slot = detail.slot
        assert slot and slot.is_dir()
        (folder / 'detail.json').unlink()
        detail.tiles = [detail.pending]
        detail.pending = None
        if not accepting:
            slot.rmdir()
        with patch.object(jobs, '_start', side_effect=AssertionError('large concurrent render')):
            detail.demand = ((.7, .5), (320, 240))
            queue._pan(detail, 2.)
            assert detail.warm_pan == accepting and not detail.worker
            if accepting:
                assert detail.pending.process is shared
                assert queue.film_session._take_pan(slot)['name'] == detail.pending.path.stem
                detail.pending = None
            detail.demand = ((.9, .5), (320, 240))
            queue._pan(detail, 3.)
            assert not detail.pending and not detail.worker
        queue.clear()
    print('PASS large-photo serial pan limit and no extra renderer after expiry or reuse')


def run(folder):
    detail = queue._Detail((), None, (), (3600, 2400), {}, {}, 1., preview_guard.detail_revision)
    worker = Mock()
    worker.poll.return_value = None
    detail.worker = (worker, folder)
    queue._detail = detail

    def next_view(x, now=2.):
        detail.demand = ((x, .5), (320, 240))
        queue._pan(detail, now)

    def complete(retained=True):
        request = detail.pending
        x, y, r, t = request.box
        np.save(request.path, np.zeros((t-y, r-x, 4), dtype=np.float32))
        queue.load()
        assert (request in detail.tiles) == retained
        assert not request.path.exists() and not detail.pending

    assert queue.awaiting_first()
    detail.due = 1.5
    next_view(.4, 1.4)
    assert not detail.pending
    with patch.object(jobs, 'export_running', return_value=True):
        next_view(.7)
        assert not detail.pending
    next_view(.15)
    first = detail.pending
    assert first and first.box[0] < 540 < first.box[2]
    next_view(.35)
    next_view(.55)
    assert detail.pending is first
    complete()
    assert not queue.awaiting_first()
    queue._pan(detail, 3.)
    assert detail.pending.box[0] < 1980 < detail.pending.box[2]
    complete()
    second = detail.tiles[-1]

    for x in (.35, .75):
        next_view(x)
        complete()
    next_view(.151)
    assert detail.tiles[-1] is first and not detail.pending
    next_view(.95)
    complete()
    assert len(detail.tiles) == 4 and first in detail.tiles and second not in detail.tiles

    # While a fifth tile renders, return to the least recently used
    # texture. The upload must survive even before the next pan deadline.
    visible = detail.tiles[0]
    next_view(.55)
    assert detail.pending
    # Exercise the feather limit with a fractional span drift. Both the
    # eviction check and the later dispatch must use the same stable span.
    detail.demand = ((.35 + 48.7 / detail.size[0], .5), (320.01, 240))
    queue._pan(detail, 2.)
    complete()
    assert len(detail.tiles) == 4 and detail.tiles[-1] is visible
    queue._pan(detail, 3.)
    assert not detail.pending

    detail.size = (7008, 4672)
    next_view(.35)
    assert not detail.pending
    detail.size = (6000, 4000)
    detail.demand = ((.5, .5), (1800, 1400))
    queue._pan(detail, 4.)
    assert not detail.pending

    # Force the pixel limit before reaching the count limit.
    detail.tiles.clear()
    with patch.object(queue, '_MAX_PIXELS', 170_000):
        next_view(.3)
        complete()
        next_view(.5)
        complete()
        assert len(detail.tiles) == 1
        visible = detail.tiles[0]
        next_view(.7)
        next_view(.5)
        complete(retained=False)
        queue._pan(detail, 3.)
        assert detail.tiles == [visible] and not detail.pending
    next_view(.7)
    assert detail.pending
    detail.revision -= 1
    queue.load()
    assert queue._detail is None
    worker.kill.assert_called_once_with()
    assert queue._reap() and Path(folder.name).exists()
    worker.poll.return_value = 1
    assert queue._reap() is None and not Path(folder.name).exists()


def abrupt_exit(folder):
    detail = queue._Detail((), None, (), (3600, 2400), {}, {}, 1., preview_guard.detail_revision)
    plan = queue.film_tile.plan({}, detail.size, (.1, .5), (320, 240))
    shared = Mock()
    shared.poll.return_value = None
    queue._detail = detail
    queue._send(detail, plan, folder, shared, first=True)
    queue.load()
    assert detail.pending and queue.awaiting_first()
    shared.poll.return_value = 1
    queue.load()
    assert not queue.active() and not detail.slot.exists()

    def publish(tile):
        x, y, right, top = tile.box
        np.save(tile.path, np.zeros((top-y, right-x, 4), dtype=np.float32))

    # A warm pan may die after the first tile was successfully published.
    shared = Mock()
    shared.poll.return_value = None
    queue._detail = detail
    queue._send(detail, plan, folder, shared, first=True)
    first = detail.pending
    publish(first)
    queue.load()
    detail.demand = ((.35, .5), (320, 240))
    queue._pan(detail, 2.)
    assert detail.warm_pan and queue.awaiting_first()
    shared.poll.return_value = 1
    queue.load()
    assert not detail.pending and not queue.awaiting_first() and detail.tiles == [first]

    # A secondary worker can also exit with no marker. Preserve a newer
    # demand for the next safe poll, without automatically retrying the crash.
    worker = Mock()
    worker.poll.return_value = None
    scratch = TemporaryDirectory(dir=folder)
    detail.worker = (worker, scratch)
    detail.demand = ((.55, .5), (320, 240))
    queue._pan(detail, 3.)
    assert detail.pending
    detail.demand = ((.8, .5), (320, 240))
    worker.poll.return_value = 1
    replacement = Mock()
    replacement.poll.return_value = None
    with patch.object(jobs, '_start', return_value=(replacement, TemporaryDirectory(dir=folder))) as start:
        queue.load()
        assert not detail.pending and detail.tiles == [first]
        start.assert_not_called()
        queue._pan(detail, 4.)
        start.assert_called_once()
    assert not Path(scratch.name).exists()
    last = detail.pending
    assert last.box[0] < .8 * detail.size[0] < last.box[2]
    publish(last)
    replacement.poll.return_value = 1
    queue.load()
    assert detail.tiles == [first, last] and not detail.pending
    queue.clear()
    assert queue._reap() is None
    print('PASS missing crash marker, retained demand, replacement worker and last publication')


def restart_pressure(folder):
    # A temporary file may still be locked even though its worker exited.
    # Reap all exited workers and allow new demands through the guard.
    exited, locked, other = Mock(), Mock(), Mock()
    exited.poll.return_value = 0
    locked.cleanup.side_effect = PermissionError('simulated file lock')
    queue._retired.extend([(exited, locked), (exited, other)])
    assert queue._reap() is None and not queue._retired
    locked.cleanup.assert_called_once_with()
    other.cleanup.assert_called_once_with()

    # The first tile is visible but the independent worker timed out while
    # the full renderer was still busy. Recheck memory before a new launch.
    detail = queue._Detail((), None, (), (3600, 2400), {}, {}, 1., preview_guard.detail_revision)
    queue._detail = detail
    first = queue._Tile((0, 1000, 512, 1400), folder / 'uploaded.npy', texture=object())
    detail.tiles = [first]
    detail.worker = exited, locked
    with (patch.object(focus_memory, 'available', return_value=128 << 20) as memory,
          patch.object(jobs, '_start', side_effect=AssertionError('worker under memory pressure'))):
        detail.demand = ((.8, .5), (320, 240))
        queue._pan(detail, 2.)
        memory.assert_called_once_with()
        assert locked.cleanup.call_count == 2 and not detail.worker and not detail.pending
        assert not detail.demand and detail.tiles == [first]
    queue.clear()
    print('PASS locked temporary files, retired queue progress and low-memory restart guard')


def handoff(folder):
    session = queue.film_session
    slot = folder / 'detail-first.slot'
    slot.mkdir()
    inputs = dict(previous='fit.exr', levels='auto')
    first = dict(inputs, name='detail-first')
    detail = queue._Detail((), None, (), (3600, 2400), {}, inputs, 1., preview_guard.detail_revision)
    detail.tiles = [queue._Tile((0, 0, 512, 384), folder / 'first.npy')]
    detail.slot = slot
    detail.span = (319.99, 240.)
    detail.demand = ((.6, .5), (320.01, 240.02))
    queue._detail = detail
    assert queue.awaiting_first()
    with patch.object(jobs, '_start', side_effect=AssertionError('duplicate worker')):
        queue._pan(detail, 2.)
    target = detail.pending
    assert target and target.box[2] - target.box[0] == 417
    assert detail.warm_pan and queue.awaiting_first()
    bounds = (.1, .3, .5, .7, .9)
    with patch.object(session, '_detail', side_effect=[bounds, None]) as render:
        session._serve_details(folder, first, Mock())
    assert render.call_count == 2 and not slot.exists()
    assert render.call_args.args[1]['levels'] == bounds
    assert target.path.with_suffix('.failed').is_file()
    queue.load()
    assert queue.active() and not queue.awaiting_first() and not detail.pending
    assert not target.path.with_suffix('.failed').exists()
    queue.clear()

    # At the deadline either the worker closes an empty slot or the parent
    # has moved a complete request into it. A later pan can't go missing.
    slot.mkdir()
    (folder / 'next.json').touch()
    with patch.object(session, '_PAN_WINDOW', 0):
        assert session._take_pan(slot) is None
    assert not session.offer_pan(slot, first) and not slot.exists()
    slot.mkdir()
    detail.slot = slot
    queue._detail = detail
    queue.clear()
    assert not slot.exists()

    detail.tiles.clear()
    detail.pending = target
    queue._detail = detail
    with patch.object(session, '_detail', side_effect=ValueError('invalid tile')):
        with np.testing.assert_raises(ValueError):
            session._serve_details(folder, dict(first, name=target.path.stem), Mock())
    queue.load()
    assert not queue.active() and not queue.awaiting_first()
    print('PASS warm pan, stable dimensions, inherited endpoints, failed tile, timeout and switch')


def acknowledge(folder):
    clock = Mock()
    slot = folder / 'detail-busy.slot'
    path = slot.with_suffix('.npy')
    session = queue.film_session
    def tick(seconds):
        clock.now += seconds
        if clock.now > 15.1:
            raise AssertionError("A hidden area blocked the full scan")

    clock.sleep.side_effect = tick
    clock.monotonic.side_effect = lambda: clock.now
    for mode in ('late', 'hidden', 'cancel', 'busy', 'resume', 'lost'):
        full = folder / 'next.json'
        if mode in ('late', 'hidden'):
            full.touch()
        else:
            full.unlink(missing_ok=True)
        detail = queue._Detail((), None, (), (200, 200), {}, {}, 1., preview_guard.detail_revision)
        detail.slot = slot
        slot.mkdir()
        np.save(path, np.zeros((32, 32, 4), dtype=np.float32))
        detail.pending = queue._Tile((0, 0, 32, 32), path)
        queue._detail = detail
        queue.load()
        assert path.exists() and detail.awaiting_draw == path
        clock.now = 0.

        def step(delay):
            tick(delay)
            if mode == 'resume' and clock.now >= 2.5:
                full.touch()
            if mode == 'busy' and clock.now >= 2.5:
                detail.drawn = True
                detail.size = (3600, 2400)
                detail.demand = ((.7, .5), (320, 240))
                queue.during_composite()
                assert detail.pending and detail.warm_pan
            if mode == 'cancel':
                queue.clear()
            if mode == 'late' and clock.now >= .56:
                detail.drawn = True
                queue.load()
                assert not path.exists() and not detail.awaiting_draw
                if clock.now >= .83:
                    assert session.offer_pan(slot, {'name': 'late'})

        clock.sleep.side_effect = step
        with (patch.object(session, 'time', clock),
              patch.object(jobs, '_start', side_effect=AssertionError('unexpected Blender child')),
              patch.object(queue, '_current', side_effect=AssertionError('graph traversal'))):
            result = session._take_pan(slot)
        if mode == 'busy':
            assert result['name'] == detail.pending.path.stem
        elif mode == 'late':
            assert result == {'name': 'late'}
        else:
            assert result is None
            if mode == 'resume':
                assert 2.5 <= clock.now < 2.55
            elif mode == 'lost':
                assert 15. <= clock.now < 15.05
            elif mode == 'hidden':
                assert 1. <= clock.now < 1.06
            else:
                assert clock.now < .05
        queue.clear()
        assert not path.exists() and not slot.exists()
    # The slot can expire just before a timer tick. The next idle
    # poll still needs to see the unserved demand.
    detail.slot = slot
    detail.size = (3600, 2400)
    demand = ((.7, .5), (320, 240))
    detail.demand = demand
    queue._detail = detail
    with patch.object(jobs, '_start', side_effect=AssertionError('unexpected Blender child')):
        queue.during_composite()
    assert detail.demand == demand and not detail.pending and not detail.slot
    queue.clear()
    print('PASS busy pan without graph access, inbox resume, idle expiry and lost race')
    print('PASS first paint, delayed pan, hidden area deadline and switch before draw')


with TemporaryDirectory() as root, patch.object(queue, '_redraw'):
    assert not queue.active()
    preparation(Path(root))
    staged_timeout(Path(root))
    pan_deadlines(Path(root))
    reverse_pan(Path(root))
    large_pan(Path(root))
    acknowledge(Path(root))
    handoff(Path(root))
    with patch.object(focus_memory, 'available', return_value=3 << 30) as memory:
        abrupt_exit(Path(root))
        memory.assert_called_once_with()  # Replacement only, never a live child or shared slot.
    restart_pressure(Path(root))
    run(TemporaryDirectory(dir=root))
print('PASS pan coalescing, in-flight request, LRU, memory guards, invalidation and async cleanup')
