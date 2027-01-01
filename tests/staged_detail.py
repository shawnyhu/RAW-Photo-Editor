# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the early detail and Reader handoff without a window or GPU.

blender -b --offline-mode --python-exit-code 1 -P tests/staged_detail.py
"""
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview as adaptive, catalog, film_node, film_preview, focus_memory, jobs,
    native_effects, preview_guard, preview_view, viewport_tile as tile,
)


class ID(dict):
    """Stand in for the subset of custom properties and RNA used by the probe."""
    def __init__(self, **attributes):
        super().__init__()
        self.__dict__.update(attributes)

    def __bool__(self):
        return True


@contextmanager
def fixture(folder):
    source, full = folder / 'source.jpg', folder / 'full.exr'
    fit = ID(size=(384, 256), session_uid=1, has_data=True, filepath=str(folder / 'fit.exr'), library=None)
    fit.update(photo_editor_source_edge=768, photo_editor_preview_limit=384)
    render = Obj(resolution_x=384, resolution_y=256)
    scene = ID(session_uid=4, frame_current=1, frame_subframe=0., frame_current_final=1, render=render)
    scene[adaptive.compositor.PHOTO_TAG] = 'photo'
    photo = Obj(scene=scene, image=fit, uid='photo', decode_key='fit', packed=False)
    developer = ID(auto_exposure='AS_SHOT', photo_uid=photo.uid, error='')
    film = ID(status='Ready', bl_idname=film_node.FILM_TYPE, id_data=scene, instance_uid='film')
    last = ID(session_uid=3, size=fit.size, packed_file=None, filepath=str(folder / 'scan.exr'), library=None)
    last['photo_editor_decode_cache'] = 'scan'
    film[film_preview._stamp_key(film)] = 'fit:scan'
    view = preview_view.ViewerSnapshot((4, 2, 3, 4, 5, 6), 96, 64, 2., 384, 256, (.5, .5))
    reader = dict(key='full', settings={'camera_input': 'IMAGE'}, source=str(source), output=str(full))
    requests = [(None, reader), (developer, reader.copy())]
    worker = Obj(folder=folder, process=Mock())
    worker.process.poll.return_value = None
    state = Obj(photo=photo, film=film, developer=developer, requests=requests, view=view,
                source=source, full=full, exposure=.25, signature='fit', inbox=folder / 'detail.json')
    with (patch.object(tile, 'sys', Obj(platform='darwin')),
          patch.object(tile, '_stack', side_effect=lambda _: (film, photo.image, state.exposure, 'auto')),
          patch.object(tile, '_redraw'),
          patch.object(tile, '_controls', return_value=('fixed',)),
          patch.object(catalog, 'request', return_value={'key': 'fit'}),
          patch.object(film_node, 'recipe', return_value={'grain': True, 'grain_model': 1}),
          patch.object(film_preview, '_result_image', return_value=last),
          patch.object(film_preview, '_signature', side_effect=lambda *_: ((state.signature, True), False)),
          patch.object(film_preview, '_recent_results', {}),
          patch.object(film_preview, 'warm_session', return_value=worker),
          patch.object(jobs, '_start', side_effect=AssertionError('Unexpected child'))):
        try:
            yield state
        finally:
            tile.clear()
            state.inbox.unlink(missing_ok=True)


def start(s):
    assert tile.stage(s.photo, [s.view], s.requests)
    assert tile.staged() and adaptive.running()
    request = json.loads(s.inbox.read_text())
    s.inbox.unlink()  # Simulate the serial worker taking the request.
    assert request['source'] == str(s.full.resolve()) and request['exposure'] == s.exposure
    assert request['plan']['size'] == [768, 512] and s.photo.image.size == (384, 256)
    return tile._detail


def bind(s):
    s.photo.image = ID(size=(768, 512), session_uid=2, filepath=str(s.full), library=None)
    s.photo.scene.render.resolution_x, s.photo.scene.render.resolution_y = s.photo.image.size
    s.signature = s.photo.decode_key = 'full'
    preview_guard.invalidate_focus()  # The normal Reader rebind updates Developer metering.
    tile.request(s.photo.scene, [s.view])
    assert not tile.staged()


def admission(s):
    def refused():
        assert not tile.stage(s.photo, [s.view], s.requests)
        assert not tile.active() and not s.inbox.exists()

    for mode in ('SMART', 'GLOBAL', 'CENTER'):
        with patch.object(s.developer, 'auto_exposure', mode):
            refused()
    with patch.dict(s.requests[1][1], key='other'):
        refused()
    with patch.object(s, 'signature', 'changed-before-fit'):
        refused()
    with patch.object(s.photo, 'packed', True):
        refused()
    with patch.object(tile, 'sys', Obj(platform='win32')):
        refused()  # Already zoomed. Keep the existing first-tile path.
        assert tile.full_source(s.photo, (s.view,), s.requests)
        with patch.dict(s.requests[0][1], source=str(s.source.with_suffix('.png'))):
            assert not tile.full_source(s.photo, (s.view,), s.requests)
        with patch.dict(s.requests[1][1], key='other'):
            assert not tile.full_source(s.photo, (s.view,), s.requests)
    with patch.object(s, 'view', replace(s.view, detail_visible=False)):
        refused()
    assert not tile.stage(s.photo, [s.view, s.view], s.requests)
    print('PASS automatic exposure, split recipes, stale Fit and unsupported view guards')


def late_tile(folder):
    with fixture(folder) as s:
        detail = start(s)
        tile_item = detail.pending
        session = Obj(process=tile_item.process, folder=folder, rendered=True)
        detail.started = 128.
        detail.controls = (tuple(range(6)),)
        detail.size = 6048, 4032
        with patch.object(film_preview, '_session', session):
            assert tile.wait_for_paint(130.5) and tile.wait_for_paint(131.99)
            assert not tile.wait_for_paint(132.)
            s.inbox.touch()
            assert not tile.wait_for_paint(131.)
            s.inbox.unlink()
            with patch.object(detail, 'size', (6000, 4000)):
                assert not tile.wait_for_paint(131.)
            with patch.object(detail, 'size', (8120, 5520)):
                assert not tile.wait_for_paint(131.)
            with patch.object(detail, 'staged', (1, folder / 'source.dng', (), ())):
                assert not tile.wait_for_paint(131.)
            with patch.object(session, 'process', Mock()):
                assert not tile.wait_for_paint(131.)
            with patch.object(session.process, 'poll', return_value=1):
                assert not tile.wait_for_paint(131.)
            detail.pending = None
            assert not tile.wait_for_paint(131.)
            detail.tiles.append(tile_item)
            assert tile.wait_for_paint(131.)
            detail.first_paint = 130.99
            assert not tile.wait_for_paint(131.)
    print('PASS bounded grace only for an accepted and unpainted large Mac JPEG crop')


def raw_handoff(folder):
    for platform in ('darwin', 'win32'):
        with fixture(folder) as s, patch.object(tile, 'sys', Obj(platform=platform)):
            settings = dict(camera_input='AUTO', white_balance='CAMERA', look='NONE', preview=False)
            s.requests[0][1]['settings'] = settings
            s.requests[1][1]['settings'] = settings.copy()
            for change in (dict(camera_input='APPLE'), dict(white_balance='AUTO'), dict(look='LUT'),
                           dict(preview=True), dict(preview_limit=384)):
                with patch.dict(settings, change), patch.dict(s.requests[1][1]['settings'], change):
                    assert not tile.stage(s.photo, [s.view], s.requests)
            with patch.dict(s.requests[1][1]['settings'], white_balance='DAYLIGHT'):
                assert not tile.stage(s.photo, [s.view], s.requests)
            old = start(s)
            # Real monotonic timestamps can round (t + 10) - t just below
            # 10 when crossing a power of two. Exercise both sides and the
            # exact deadline with a representable synthetic start instead.
            deadline = 10. if platform == 'win32' else 2.5
            with patch.object(old, 'started', 128.):
                assert tile.wait_for_paint(old.started + deadline - 1. / 1024)
                assert not tile.wait_for_paint(old.started + deadline)
                assert not tile.wait_for_paint(old.started + deadline + 1. / 1024)
                assert tile.wait_for_paint(old.started + 3.) == (platform == 'win32')
                with patch.object(old, 'pending', None):
                    assert not tile.wait_for_paint(old.started + 3.)  # no draw or live request
            bind(s)
            assert tile._detail is old and not s.inbox.exists()
    print('PASS shared full LibRaw decode on Mac and Windows, no proxy or separate WB')


def display_modes():
    image = Obj(type='COMPOSITING', use_view_as_render=True)
    space = Obj(mode='VIEW', image=image, show_repeat=False, display_channels='COLOR_ALPHA')
    assert preview_view.detail_visible(space)
    for attr, value in (('show_repeat', True), ('display_channels', 'ALPHA'), ('mode', 'PAINT')):
        with patch.object(space, attr, value):
            assert not preview_view.detail_visible(space)
    with patch.object(image, 'use_view_as_render', False):
        assert not preview_view.detail_visible(space)
    print('PASS disabled overlay for channels, tiling, painting and non-rendered display')


def first_draw(folder):
    # The zoom control already reports 1:1 while View2D still describes Fit.
    image = Obj(session_uid=6, size=(384, 256), type='COMPOSITING', use_view_as_render=True)
    space = Obj(mode='VIEW', image=image, show_repeat=False, display_channels='COLOR', zoom_percentage=200.)
    window = Obj(scene=Obj(session_uid=4), screen=Obj(session_uid=3), as_pointer=lambda: 2)
    area = Obj(spaces=Obj(active=space), as_pointer=lambda: 4)
    region = Obj(width=96, height=64, as_pointer=lambda: 5, view2d=Obj())

    def snapshot(scale, cx, cy):
        region.view2d.region_to_view = lambda x, y: (cx + (x-48)/(384*scale), cy + (y-32)/(256*scale))
        return preview_view._snapshot(window, area, region)

    stale = snapshot(.25, .5, .5)
    live = snapshot(2., .615, .385)
    assert not stale.zoom_drawn and live.zoom_drawn
    assert stale == snapshot(2., .5, .5)  # Draw readiness is not part of the cache identity.
    for case in ('cached', 'fresh', 'timeout', 'fit', 'drawn', 'cold'):
        with fixture(folder) as s:
            intent = (4, s.photo.uid, s.photo.decode_key, 0)
            reader = Mock(bl_idname=adaptive.compositor.READER_TYPE, photo_uid=s.photo.uid)
            film = Mock(bl_idname=film_node.FILM_TYPE)
            branch = [(None, reader, ()), (None, film, ())]
            fresh = (intent, s.full) if case == 'fresh' else None

            def apply(photo, req, **kwargs):
                photo.image = ID(size=(768, 512), session_uid=2, filepath=str(s.full), library=None)
                photo.scene.render.resolution_x, photo.scene.render.resolution_y = photo.image.size
                s.signature = photo.decode_key = 'full'

            with (patch.object(adaptive, '_visible', return_value=s.photo),
                  patch.object(adaptive, '_intent', intent), patch.object(adaptive, '_due', 0.),
                  patch.object(adaptive, '_fresh', fresh), patch.object(adaptive, '_worker', None),
                  patch.object(adaptive, '_swap', None), patch.object(adaptive, '_draw_wait', None),
                  patch.object(adaptive, '_modal', return_value=False), patch.object(jobs, 'redraw'),
                  patch.object(adaptive.scene_pipeline, 'upstream', return_value=branch),
                  patch.object(preview_view, 'capture_views', return_value=(stale,)) as capture,
                  patch.object(catalog, 'request', return_value=s.requests[0][1]) as request,
                  patch.object(catalog, 'apply_image', side_effect=apply) as bind_reader,
                  patch.object(tile, 'stage', return_value=True) as stage,
                  patch.object(tile, '_send', wraps=tile._send) as send):
                if case == 'cold':
                    request.return_value = {'output': str(folder / 'missing.exr')}
                    with (patch.object(catalog, 'packed_decode', return_value=False),
                          patch.object(adaptive, '_start_decode') as decode):
                        adaptive._update(1., True)
                        decode.assert_called_once()
                        assert not adaptive._draw_wait and not send.called
                    continue
                if case != 'drawn':
                    assert 0 < adaptive._update(1., True) <= .016
                    assert not send.called and not bind_reader.called and not stage.called
                    assert adaptive._fresh == fresh
                if case == 'timeout':
                    adaptive._update(1.07, True)
                    bind_reader.assert_called_once()
                    assert not send.called and adaptive._swap[2] == (stale,)
                    continue
                if case == 'fit':
                    capture.return_value = (replace(stale, zoom=.25, zoom_drawn=True),)
                    adaptive._update(1.01, True)
                    assert not send.called and not bind_reader.called and not adaptive._intent
                    continue
                capture.return_value = (live,)
                adaptive._update(1.01, True)
                if case == 'fresh':
                    stage.assert_called_once()
                    assert stage.call_args.args[1] == (live,) and not bind_reader.called
                    continue
                send.assert_called_once()
                assert tile._detail.view.center == live.center
                box = json.loads(s.inbox.read_text())['plan']['box']
                assert abs(sum(box[::2])/2 - .615*768) < 1 and abs(sum(box[1::2])/2 - .385*512) < 1
    print('PASS warm 1:1 waits for the live center, fresh handoff, timeout, Fit and immediate cold decode')


def zoom_during_scan(folder):
    # The Reader was already rebound by automatic refinement. The serial
    # Film worker is busy and must finish even if a new zoom arrives.
    for case in ('zoom', 'finishing', 'writing', 'switch', 'recipe', 'revision', 'pressure', 'done', 'draft',
                 'input', 'previous', 'replaced', 'export', 'cancel', 'mask', 'stale'):
        with fixture(folder) as s:
            scan = film_preview._result_image(s.film)
            scan.is_dirty = False
            path = Path(scan.filepath)
            path.write_bytes(b'fit')
            scene = s.photo.scene
            key = film_preview._key(s.film)
            fit = replace(s.view, zoom=.25)
            bind(s)
            tile.clear()
            # bind() above exercised the normal 1:1 path. Remove its inbox
            # so any second request reaching that same worker is a failure.
            s.inbox.unlink(missing_ok=True)
            job = Mock(key=key, signature=('full', True), interactive=True, draft=False, cancelled=False,
                       retire_at=0., scan=None)
            job.process.poll.return_value = None
            job.done.is_file.return_value = False
            job.done.with_name.return_value.exists.return_value = case == 'writing'
            if case == 'finishing':
                job.scan = Mock()
                job.scan.window.return_value = (.15, 2.)
            worker = Mock()
            worker.poll.return_value = None
            with (patch.dict(film_preview._seen, {key: ('fit', True)}),
                  patch.object(focus_memory, 'available', return_value=3 << 30) as memory,
                  patch.object(jobs, 'export_running', return_value=False) as exporting,
                  patch.object(jobs, '_start') as start):
                if case == 'stale':
                    s.film[film_preview._stamp_key(s.film)] = 'unrelated:scan'
                tile.request(scene, [fit])
                start.assert_not_called()
                assert not tile.active() and not s.inbox.exists()
                if case == 'stale':
                    assert tile._at_fit is None and not tile.fit_ready(fit)
                    continue
                assert tile.fit_ready(fit) and not tile.fit_ready(s.view)
                with patch.object(preview_guard, 'detail_revision', preview_guard.detail_revision + 1):
                    assert not tile.fit_ready(fit)
                with patch.object(film_preview, '_job', job), patch.object(film_preview, '_mask_job', None):
                    tile.poll(scene, [fit])
                    tile.poll(scene, [s.view])
                    start.assert_not_called()
                    assert tile.next_poll(.2) < .05
                    if case == 'switch':
                        tile.clear()
                    elif case == 'recipe':
                        s.signature = 'new'
                    elif case == 'revision':
                        preview_guard.invalidate_focus()
                    elif case == 'pressure':
                        memory.return_value = 64 << 20
                    elif case == 'done':
                        job.done.is_file.return_value = True
                    elif case == 'draft':
                        job.draft = True
                    elif case == 'input':
                        replace_file(s.full)
                    elif case == 'previous':
                        replace_file(path)
                    elif case == 'replaced':
                        job.signature = ('new', True)
                    elif case == 'export':
                        exporting.return_value = True
                    elif case == 'mask':
                        film_preview._mask_job = Mock()
                    elif case == 'cancel':
                        job.cancelled = True
                    if case == 'zoom':
                        child = TemporaryDirectory(dir=folder)
                        start.return_value = worker, child
                    live = replace(s.view, center=(.65, .35))
                    with patch.object(tile.time, 'monotonic', return_value=tile.time.monotonic()+.15):
                        tile.poll(scene, [live])
                    assert not s.inbox.exists() and tile._at_fit is None
                    if case == 'zoom':
                        start.assert_called_once_with(dict(mode='film_session'))
                        assert tile._detail and tile._detail.pending.process is worker
                        assert tile._detail.view.center == live.center
                        assert (Path(child.name) / 'detail.json').is_file()
                        tile.poll(scene, [fit])
                        assert not tile.active()
                        worker.kill.assert_called_once()
                        worker.poll.return_value = -9
                        assert tile._reap() is None
                    else:
                        start.assert_not_called()
                    job.process.kill.assert_not_called()
    print('PASS zoom and pan during automatic refinement, no duplicate full scan, bounded worker and invalidation')


def superseded_tier():
    photo = Obj(uid='p', scene=Obj(session_uid=12), decode_key='fit')
    for tier in (1600, 0):
        work = Mock(intent=(12, 'p', 'fit', tier))
        with (patch.object(adaptive, '_worker', work), patch.object(adaptive, '_intent', None),
              patch.object(adaptive, 'bound_limit', return_value=1024),
              patch.object(jobs, '_wake_scheduler') as wake):
            adaptive.request_actual_pixels(photo)
            assert adaptive._intent == (12, 'p', 'fit', 0)
            assert work.cancel.call_count == int(bool(tier))
            wake.assert_called_once()
    print('PASS 1:1 supersedes an intermediate decode and preserves native work')


def header(s):
    # The Reader still has Fit dimensions. Keep Fit reachable from the
    # header while the requested 1:1 detail is displayed above that image.
    image = Obj(type='COMPOSITING', size=s.view.size, has_data=True)
    space = Obj(mode='VIEW', image=image, zoom_percentage=s.view.zoom * 100.)
    context = Obj(scene=s.photo.scene, space_data=space, workspace=None, area=Obj(spaces=Obj(active=space)))
    owner = Mock()
    with patch.object(catalog, 'library', return_value=Obj(active_index=0, photos=[s.photo])):
        adaptive._draw_header(owner, context)
    row = owner.layout.row.return_value
    assert row.enabled is True and row.operator.call_args.kwargs['text'] == 'Fit'
    assert row.label.called


def handoff(s):
    detail = start(s)
    header(s)
    assert tile.wait_for_paint(detail.started) and not tile.wait_for_paint(detail.started + 3)
    pending = detail.pending
    x, y, right, top = pending.box
    pixels = np.full((top-y, right-x, 4), .25, dtype=np.float32)
    np.save(pending.path, pixels)
    tile.poll(s.photo.scene, [s.view])
    assert detail.tiles == [pending] and not detail.pending
    np.testing.assert_array_equal(pending.pixels, pixels.ravel())
    # Keep a held pan alive past the preview deadline. A reset of the
    # zoom intent here would drop the tile on the next scheduler tick.
    intent = (s.photo.scene.session_uid, s.photo.uid, s.photo.decode_key, 0)
    with (patch.object(adaptive, '_intent', intent), patch.object(adaptive, '_modal', return_value=True),
          patch.object(adaptive, '_visible', return_value=s.photo),
          patch.object(preview_view, 'capture_views', return_value=[s.view])):
        for dt in (3., 4.):
            adaptive._update(detail.started + dt, True)
            assert adaptive._intent == intent and tile._detail is detail
    bind(s)
    assert tile._detail is detail and not s.inbox.exists() and not detail.invalidated()
    tile.poll(s.photo.scene, [s.view])
    assert tile.active() and detail.tiles[0] is pending
    preview_guard.invalidate_focus()
    tile.during_composite()
    assert not tile.active() and not pending.path.exists()
    print('PASS Fit header, exact pending pixels, deadline, held pan, one submission, handoff and grade change')


def replace_file(path):
    other = path.with_suffix('.new')
    other.write_bytes(path.read_bytes())
    other.replace(path)


def painted_handoff(s, case, job, warm, submit, bind_reader):
    """Complete one visible tile, then let the real Reader scheduler choose the bind order."""
    detail = start(s)
    token, first = detail.staged, detail.pending
    assert not tile.defer_painted(s.photo, (s.view,), s.requests)
    submit.assert_not_called()
    first.texture = object()
    detail.tiles.append(first)
    detail.pending = None
    detail.drawn = True
    detail.first_paint = detail.started + .1
    detail.slot.rmdir()  # The serial worker has closed its early pan slot.
    if case in ('stale_source', 'stale_full', 'invalidated'):
        if case == 'invalidated':
            preview_guard.invalidate_focus()
        else:
            replace_file(getattr(s, case.removeprefix('stale_')))
        assert not tile.defer_painted(s.photo, (s.view,), s.requests)
        submit.assert_not_called()
        bind_reader.assert_not_called()
        return None

    warm.return_value = case != 'cold'
    reader = Mock(bl_idname=adaptive.compositor.READER_TYPE, photo_uid=s.photo.uid)
    branch = [(None, reader, ()), (None, s.requests[1][0], ())]
    with (patch.object(adaptive.scene_pipeline, 'upstream', return_value=branch),
          patch.object(adaptive.compositor, 'uses_camera_adjustments', return_value=True),
          patch.object(adaptive.compositor, 'developer_source', return_value=s.photo),
          patch.object(adaptive, '_fresh', None), patch.object(adaptive, '_draw_wait', None),
          patch.object(film_preview, '_tick'), patch.object(jobs, 'redraw')):
        assert adaptive._refine(s.photo, 0, (s.view,), detail.started + 1.)
        if case == 'cold':
            warm.assert_called_once()
            submit.assert_not_called()
            bind_reader.assert_called_once()
            assert s.photo.decode_key == 'full' and not tile.staged()
            return None
        submit.assert_called_once()
        bind_reader.assert_not_called()
        assert film_preview._job is job and job.deferred.painted
        assert job.deferred.token is detail.prebind is token and not detail.staged
        assert detail.late_files == (tile._file_id(s.full), tile._file_id(Path(detail.inputs['previous'])))
        assert s.photo.decode_key == 'fit' and tile._detail is detail and detail.tiles[0] is first
        if case == 'cancel':
            tile.discard_deferred(job.deferred)
            film_preview._job = None
            assert not tile.active()
            # The consumed fresh decode must not restart speculative work.
            assert adaptive._refine(s.photo, 0, (s.view,), detail.started + 2.)
            submit.assert_called_once()
            bind_reader.assert_called_once()
            assert s.photo.decode_key == 'full'
            return None
    return detail


def completed_fit(s, case, detail, job, views, fit, bind_reader):
    """A completed result can reach the Film timer before the first Fit poll."""
    scene = s.photo.scene
    scene.animation_data = None
    active = {job.key: (scene, s.film, ())}
    pending = job.deferred
    job.done.write_text(json.dumps({'size': pending.size}), encoding='utf-8')
    views.return_value = (fit,)
    detail.started = 100.
    detail.demand = ((.6, .3), (48, 32))

    def finish(done, node):
        assert done is job and node is s.film
        scan = ID(size=pending.size, session_uid=5, filepath=str(s.full), library=None,
                  packed_file=None, is_dirty=False)
        scan[catalog._CACHE_KEY] = 'new-scan'
        film_preview._result_image.return_value = scan
        return scan

    with (patch.object(tile.time, 'monotonic', return_value=101.) as clock,
          patch.object(film_preview, '_session', Obj(last=100.)),
          patch.object(film_preview, '_verified_result') as proof,
          patch.object(film_preview, '_finish', side_effect=finish) as publish,
          patch.object(film_preview, '_remember')):
        assert not detail.fit_until
        assert film_preview._poll_job(job, active, clock()) is job
        assert detail.fit_until == 102.5 and detail.unconfirmed and not detail.demand
        clock.return_value = 102.25
        tile.poll(scene, views.return_value)
        assert film_preview._poll_job(job, active, clock()) is job
        assert detail.fit_until == 102.5 and not pending.invalidated()
        job.snapshot_dir.cleanup.assert_not_called()
        proof.assert_not_called()
        bind_reader.assert_not_called()
        if case in ('completed_return', 'completed_late'):
            views.return_value = (replace(s.view, center=(.65, .35)),)
            if case == 'completed_late':
                clock.return_value = detail.fit_until + .25
        elif case == 'completed_expire':
            clock.return_value = detail.fit_until
        elif case == 'completed_controls':
            tile._controls.return_value = ('changed',)
        elif case == 'completed_competing':
            film_preview._pending[('other',)] = clock()
        assert film_preview._poll_job(job, active, clock()) is None
        job.snapshot_dir.cleanup.assert_called_once()
        if case in ('completed_return', 'completed_late'):
            proof.assert_called_once_with(job)
            bind_reader.assert_called_once()
            publish.assert_called_once_with(job, s.film)
            job.scan.finished.assert_called_once()
            assert job.deferred is None and job.signature == ('full', True)
            assert adaptive._swap == (scene.session_uid, 'full', views.return_value)
            assert tile._detail is detail and detail.region_bound and not detail.unconfirmed
            # The first viewport tick after publication can arrive past the former deadline.
            clock.return_value = 103.
            tile.poll(scene, views.return_value)
            assert tile._detail is detail and not detail.fit_until and not detail.invalidated()
        else:
            bind_reader.assert_not_called()
            publish.assert_not_called()
            assert not tile.active() and s.photo.decode_key == 'fit' and not adaptive._swap


def publish_native(folder, *, painted=False, platform='darwin'):
    """A completed scan belongs to one selection, decode and set of Film inputs."""
    cases = ('return', 'source', 'full', 'exposure', 'recipe', 'during_bind', 'unchanged')
    if platform == 'win32':
        cases += ('cold_reader', 'shared_reader')
    if painted:
        cases += ('stale_source', 'stale_full', 'invalidated', 'cold', 'cancel', 'zoom_out', 'zoom_return', 'zoom_late', 'zoom_edit', 'zoom_expire')
        cases += ('completed_return', 'completed_late', 'completed_expire', 'completed_controls', 'completed_competing')
    for case in cases:
        with fixture(folder) as s:
            photo, scene = s.photo, s.photo.scene
            scene.compositor_effects = [object() for _ in range(6)]
            developer = Mock(bl_idname=adaptive.compositor.DEVELOPER_TYPE, auto_exposure='AS_SHOT',
                             photo_uid=photo.uid, error='')
            developer.get.return_value = None
            s.requests[1] = developer, s.requests[1][1]
            previous = film_preview._result_image(s.film)
            previous.is_dirty = False
            Path(previous.filepath).write_bytes(b'fit')
            native = ID(session_uid=2, size=(768, 512), filepath=str(s.full), library=None,
                        is_dirty=False, packed_file=None, has_data=True)
            fit = replace(s.view, zoom=.25)
            intent = (scene.session_uid, photo.uid, photo.decode_key, 0)
            key = film_preview._key(s.film)
            job = film_preview.PreviewJob(key, Mock(), None, Obj(name=folder, cleanup=Mock()),
                                          owner_scene=scene.session_uid, signature=('fit', True),
                                          interactive=True, scan=Mock())
            job.process.poll.return_value = None
            ui = Obj(context=Obj(window_manager=Obj(windows=[Obj(scene=scene)])),
                     app=Obj(background=case not in ('cold_reader', 'shared_reader')), path=adaptive.bpy.path)
            slots = (object(), object(), object()) if case == 'cold_reader' else ()
            native.has_data = not slots

            def request(photo, mode, recipe=None, *, preview_limit=None):
                return s.requests[int(recipe is not None)][1] if preview_limit == 0 else {'key': 'fit'}

            def launch(*args, deferred, **kwargs):
                job.deferred = deferred
                return job

            def apply(photo, req, *, developments):
                assert developments[developer] is native
                if slots:
                    header = (s.full.resolve(), tile._file_id(s.full), native.size)
                    assert req['_film_reader'] == load_reader.call_args.args[2]['_film_reader'] == header
                    transfer.assert_called_once_with(slots, native)
                else:
                    assert '_film_reader' not in req
                    transfer.assert_not_called()
                photo.image = native
                photo.decode_key = s.signature = req['key']
                scene.render.resolution_x, scene.render.resolution_y = native.size
                preview_guard.invalidate_focus()  # Expected when the Reader changes.
                if case == 'during_bind':
                    replace_file(s.source)

            os_info = Obj(platform=platform)
            transfer = Mock()
            with (patch.multiple(adaptive, bpy=ui, _intent=intent, _swap=None, _selection=1,
                                 sys=os_info, _reader_slots=Mock(return_value=slots), _bind_unloaded=transfer),
                  patch.multiple(tile, bpy=ui, sys=os_info),
                  patch.object(adaptive, '_visible', return_value=photo),
                  patch.object(adaptive, '_modal', return_value=False),
                  patch.object(preview_view, 'capture_views', return_value=(fit,)) as views,
                  patch.object(preview_guard, 'busy', return_value=False),
                  patch.object(jobs, 'export_running', return_value=False),
                  patch.object(jobs, 'preview_later') as requeue,
                  patch.object(native_effects, 'effect_node', return_value=developer),
                  patch.object(catalog, 'request', side_effect=request),
                  patch.object(catalog, 'load_developer_image', return_value=native) as load_reader,
                  patch.object(catalog, 'apply_image', side_effect=apply) as bind_reader,
                  patch.multiple(film_preview, sys=os_info, _seen={key: job.signature}, _job=None,
                                 _mask_job=None, _pending={}),
                  patch.object(film_preview, '_warm_fit', return_value=True) as warm,
                  patch.object(film_preview, '_start', side_effect=launch) as submit,
                  patch.object(film_preview, 'resolution_changed')):
                if painted:
                    views.return_value = (s.view,)
                    detail = painted_handoff(s, case, job, warm, submit, bind_reader)
                    if not detail:
                        continue
                    if case.startswith('completed_'):
                        completed_fit(s, case, detail, job, views, fit, bind_reader)
                        submit.assert_called_once()
                        continue
                else:
                    assert tile.stage(photo, (fit,), s.requests) and film_preview._job is job
                    warm.assert_called_once_with(scene, (fit,), native.size, painted=False,
                                                 deferred_jpeg=platform == 'win32')
                bind_reader.assert_not_called()
                if case == 'return':
                    adaptive.selecting(Obj(uid='other'))
                    adaptive.selecting(photo)  # Same scene, proxy and recipe, but another visit.
                elif case in ('source', 'full'):
                    replace_file(getattr(s, case))
                elif case == 'exposure':
                    s.exposure += 1.
                elif case == 'recipe':
                    film_node.recipe.return_value = {'grain': False, 'grain_model': 1}
                if case in ('zoom_out', 'zoom_return', 'zoom_late', 'zoom_edit', 'zoom_expire'):
                    views.return_value = (fit,)
                    detail.demand = ((.6, .3), (48, 32))
                    before_fit = tile.time.monotonic()
                    tile.poll(scene, views.return_value)
                    assert detail.fit_until >= before_fit + 4.
                    assert tile._detail is detail and detail.unconfirmed and not detail.demand
                    assert not job.deferred.invalidated() and not s.inbox.exists()
                    if case == 'zoom_edit':
                        replace_file(s.source)
                    if case == 'zoom_expire':
                        with patch.object(tile.time, 'monotonic', return_value=detail.fit_until):
                            tile.poll(scene, views.return_value)
                        assert not tile.active() and job.deferred.invalidated()
                    elif case != 'zoom_out':
                        # A delayed 1:1 event must reuse the original scan,
                        # while even a late exposure/source edit invalidates it.
                        resume = detail.fit_until + (2. if case in ('zoom_late', 'zoom_edit') else -.8)
                        with patch.object(tile.time, 'monotonic', return_value=resume):
                            tile.poll(scene, (s.view,))
                        if case == 'zoom_edit':
                            assert not tile.active() and job.deferred.invalidated()
                        else:
                            assert tile._detail is detail and not detail.unconfirmed
                            submit.assert_called_once()
                views.return_value = (fit,) if case == 'zoom_out' else (replace(s.view, center=(.65, .35)),)
                result = adaptive.publish_native(job, scene, s.film)
                if case in ('unchanged', 'zoom_return', 'zoom_late', 'cold_reader', 'shared_reader'):
                    bind_reader.assert_called_once()
                    assert result == ('full', True) and photo.image is native
                    assert adaptive._swap == (scene.session_uid, 'full', views.return_value)
                    if painted:
                        assert tile._detail is detail and not detail.prebind and not detail.invalidated()
                        assert detail.tiles[0].texture is not None and not s.inbox.exists()
                else:
                    assert result is None, case
                    if case == 'during_bind':
                        bind_reader.assert_called_once()
                        requeue.assert_called_once_with(photo, immediate=True)
                    else:
                        bind_reader.assert_not_called()
                        assert photo.decode_key == 'fit' and adaptive._swap is None
    if painted:
        print('PASS painted deferred zoom, rejection, Fit return, cancellation, fallback and texture transfer')
        print('PASS completed Film hold at Fit, fixed deadline, edited controls, competing work and 1:1 publication')
    else:
        print('PASS deferred native Fit, A-B-A, file replacement, exposure, Film recipe and live framing', platform)


def invalidation(folder):
    for change in ('source', 'full', 'signature', 'exposure', 'visibility', 'zoom'):
        with fixture(folder) as s:
            detail = start(s)
            if change in ('source', 'full'):
                replace_file(getattr(s, change))
            elif change == 'signature':
                s.signature = 'edited'
            elif change == 'exposure':
                s.exposure += 1
            elif change == 'visibility':
                s.view = replace(s.view, detail_visible=False)
            else:
                s.view = replace(s.view, zoom=.25)
            tile.poll(s.photo.scene, [s.view])
            assert not tile.active() and not detail.slot.exists(), change
    for change in ('source', 'full', 'exposure', 'recalled'):
        with fixture(folder) as s:
            old = start(s)
            if change in ('source', 'full'):
                replace_file(getattr(s, change))
            elif change == 'exposure':
                s.exposure += 1
            else:
                film_preview._recent_results[old.key, 'full'] = 'cached'
            bind(s)
            assert tile._detail is not old and not old.slot.exists(), change
            if change == 'recalled':
                assert not tile.active() and not s.inbox.exists()
    print('PASS replaced original and EXR, graph edit, Fit, changed exposure and cached full scan')


with TemporaryDirectory() as root:
    folder = Path(root)
    assert oiio.ImageBuf(np.zeros((512, 768, 3), np.float32)).write(str(folder / 'full.exr'), oiio.FLOAT)
    assert oiio.ImageBuf(np.zeros((512, 768, 3), np.uint8)).write(str(folder / 'source.jpg'))
    with fixture(folder) as state:
        admission(state)
        handoff(state)
    raw_handoff(folder)
    late_tile(folder)
    first_draw(folder)
    zoom_during_scan(folder)
    superseded_tier()
    display_modes()
    invalidation(folder)
    publish_native(folder)
    publish_native(folder, platform='win32')
    publish_native(folder, painted=True)
print('STAGED_DETAIL_PASS')
