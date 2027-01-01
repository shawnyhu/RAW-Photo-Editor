# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the main-thread region handoff with a real, private job directory."""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import numpy as np

from bl_ext.user_default.raw_photo_editor import (
    film_preview, film_timing, focus_memory, jobs, preview_guard, viewport_tile as q,
)


size = (3600, 2400)
box = (100, 200, 500, 450)
scene = Obj(session_uid=7)
signature = ('scan', True)
key = ('film', 78)
view = Obj(size=(1024, 683), key=(7,), detail_visible=True, zoom_drawn=True,
           zoom=3600/1024, width=480, height=360, center=(.5, .5))


def fit_region(detail, job, changed):
    """A busy compositor can schedule the visible box but cannot certify it."""
    demand = view.center, (view.width, view.height)
    job.early_fit = True
    job.scan.window = Mock(return_value=(.5, 2.))
    hint = job.done.with_name('region.json')
    for obj, field, value in (
            (detail, 'due', 12.1), (detail, 'revision', -1), (detail, 'demand', ()),
            (job, 'early_fit', False), (job, 'interactive', False), (job, 'owner_scene', 8),
            (job, 'switch_requested', True), (job, 'retire_at', 12.2),
            (job, 'signature', ('new', True)), (job, 'key', ('other', 78)),
            (job.scan, 'window', Mock(return_value=(3., 2.)))):
        detail.demand, detail.due = demand, 11.9
        with patch.object(q, '_at_fit', detail), patch.object(obj, field, value):
            q._offer_fit_region(12.)
            assert not q.active() and not hint.exists(), field

    detail.demand, detail.due = demand, 11.9
    q.during_composite()
    q._stack.assert_not_called()
    assert q._at_fit is None and q._detail is detail and detail.unconfirmed
    assert not detail.worker and detail.pending.process is job.process
    x, y, r, t = q.film_tile.visible_box(size, *demand)
    assert json.loads(hint.read_bytes())['box'] == [x, y, r, t]
    np.save(detail.pending.path, np.ones((t-y, r-x, 4), dtype='f'))
    q.load()
    assert detail.tiles and detail.unconfirmed
    # Unverified pixels must not reach Blender's draw context or the GPU.
    with patch.object(q, 'bpy', Obj(app=Obj(is_job_running=lambda _: False))):
        q._draw()
    if changed:
        film_preview._signature.return_value = (('edited', True), False)
    q.poll(scene, [view])
    q._stack.assert_called_with(scene)
    if changed:
        assert not q.active()
    else:
        assert q._detail is detail and not detail.unconfirmed and detail.tiles
        q.clear()
    jobs._start.assert_not_called()
    job.process.kill.assert_not_called()


def run(folder, mode):
    for name in ('input', 'fit', 'native'):
        (folder / name).touch()
    inputs = dict(previous=str(folder / 'fit'), source=str(folder / 'input'), exposure=0.,
                  levels=(0., .25, .5, .75, 1.))  # Provisional Fit points are not the original auto mode.
    recipe = dict(halation=mode == 'spatial')
    detail = q._Detail(key, view, (signature, 'auto', 51), size, recipe, inputs, 0., preview_guard.detail_revision,
                       late_files=tuple(q._file_id(folder / name) for name in ('input', 'fit')))
    process = Mock()
    process.poll.return_value = None
    job = film_preview.PreviewJob(key, process, None, Obj(name=str(folder), cleanup=Mock()), signature,
                                 interactive=True, owner_scene=7,
                                 scan=film_timing.Scan.begin('metal', recipe, size, 10.))
    fitted = Obj(session_uid=51, is_dirty=False, packed_file=False)
    native = Obj(session_uid=52, is_dirty=False, packed_file=False, size=size,
                 filepath=str(folder / 'native'), library=None)
    with ExitStack() as stack:
        def replace(obj, attr, value):
            return stack.enter_context(patch.object(obj, attr, value))
        replace(q, '_at_fit', detail)
        replace(q, '_detail', None)
        replace(q, '_redraw', Mock())
        replace(q, "time", Obj(monotonic=lambda: 12.))
        replace(q, '_stack', Mock(return_value=(None, Obj(size=size), 0., 'auto')))
        replace(film_preview, '_signature', Mock(return_value=(signature, False)))
        replace(film_preview, '_key', Mock(return_value=key))
        image = replace(film_preview, '_result_image', Mock(return_value=fitted))
        replace(film_preview, '_job', job)
        replace(film_preview, '_pending', {})
        replace(film_preview, '_mask_job', None)
        replace(jobs, '_start', Mock(side_effect=AssertionError('Unexpected renderer')))
        export = replace(jobs, 'export_running', Mock(return_value=False))
        free = replace(focus_memory, 'available', Mock(return_value=2 << 30))
        if mode.startswith('follow'):
            replace(q, '_detail', detail)
            replace(q, '_at_fit', None)
            detail.first_paint = 11.
            detail.geometry = (view.center, (view.width, view.height))
            detail.tiles.append(q._Tile(box, folder / 'pilot.npy'))
            job.scan.window = Mock(return_value=(10., 2.))
            q._follow_scan(detail, 12.)
            assert not detail.pending
            job.scan.window.return_value = (.1, 2.)
            cold = Mock()
            cold.poll.return_value = None
            scratch = Mock(name='detail')
            for name, value in (('staged', (1,)), ('worker', (cold, scratch)), ('demand', detail.geometry),
                                ('revision', -1), ('uploading', True), ('cold_due', 15.)):
                with patch.object(detail, name, value):
                    q._follow_scan(detail, 12.)
                    assert not detail.pending, name
            if mode.startswith('follow-cold'):
                replace(q, '_retire', Mock())
                detail.worker = cold, scratch
                detail.prebind = (7, folder / 'input', *detail.late_files)
                job.deferred = Obj(token=detail.prebind, size=size, painted=False)
                for now in (12.01, 12.06, 12.18):
                    q._follow_scan(detail, now)
                cold.poll.assert_called_once()  # No new per-frame process checks.
                job.scan.window.return_value = (.9, 2.)
                q._follow_scan(detail, 12.3)
                assert not detail.pending
                if mode == 'follow-cold-exited':
                    cold.poll.return_value = 0
                else:
                    job.scan.window.return_value = (.1, 2.)
            q._follow_scan(detail, 12.7)
            hint = json.loads((folder / 'region.json').read_bytes())
            assert hint['levels'] == 'auto' and not hint['painted_large']
            if mode == 'follow-cold-exited':
                assert not detail.worker
                scratch.cleanup.assert_called_once()
            if mode in ('follow-cold-pan', 'follow-cold-arrived'):
                stale = detail.pending.path
                demand = ((.87, .38), (480, 360))
                q._move(detail, demand, 12.8)
                if mode == 'follow-cold-arrived':
                    np.save(stale, np.zeros((2, 2, 4), dtype='f'))
                    with patch.object(np, 'load', side_effect=AssertionError("stale crop")):
                        q.load()
                else:
                    q._update_region(detail, 12.9)
                assert not detail.pending and not detail.region_folder and detail.demand == demand
                assert not (folder / 'region.json').exists()
                with patch.object(q, '_send') as send:
                    scratch.name = str(folder)
                    q._pan(detail, 13.)
                    send.assert_called_once()
                    assert send.call_args.args[-1] is cold
                np.save(stale, np.zeros((2, 2, 4), dtype='f'))
                q.load()
                assert not detail.replacement and detail.tiles[0].path.name == 'pilot.npy'
                q.clear()
                return
            if mode in ('follow-lost', 'follow-failed'):
                # Existing pilot, but no matching final region.
                if mode == 'follow-failed':
                    detail.pending.path.with_suffix('.failed').touch()
                    q.load()
                    assert detail.tiles and not detail.pending
                image.return_value = native
                q.finish_region(job, scene, native)
                assert not q.active() and not detail.region_bound
                return
            x, y, r, t = detail.pending.box
            data = np.arange((t-y)*(r-x)*4, dtype='f').reshape(t-y, r-x, 4)
            np.save(detail.pending.path, data)
            q.load()
            assert len(detail.tiles) == 1 and not detail.pending
            assert detail.tiles[0].path.name == 'pilot.npy'
            np.testing.assert_array_equal(detail.replacement.pixels, data.ravel())
            if mode.startswith('follow-cold'):
                if mode == 'follow-cold-edit':
                    preview_guard.invalidate_detail()
                with patch.object(q, '_controls', return_value=('full',)):
                    q.commit_deferred(job, scene, signature)
                image.return_value = native
                q.finish_region(job, scene, native)
                if mode == 'follow-cold-edit':
                    assert not q.active()
                    return
                assert q.active() and detail.region_bound and not detail.prebind
                assert detail.tiles[0].path.name == 'pilot.npy'
            detail.replacement.parts = (box, box)
            texture = Mock(complete=False)
            with patch.object(q.viewport_texture, 'Mosaic', return_value=texture):
                q._advance_replacement(detail, (0, 0))
                assert detail.tiles[0].path.name == 'pilot.npy' and detail.uploading
                texture.complete = True
                q._advance_replacement(detail, (0, 0))
                assert not detail.replacement and len(detail.tiles) == 1
                assert detail.tiles[0].path == detail.region_request
            assert not detail.pilot
            q.clear()
            return
        if mode in ('early-fit', 'early-edit'):
            return fit_region(detail, job, mode == 'early-edit')
        assert not q._offer_region(detail, job, (0, 0, 2000, 1501))
        free.return_value = 512 << 20
        assert not q._offer_region(detail, job, box)
        free.return_value = 2 << 30
        for field, value in (('cancelled', True), ('retire_at', 1.), ('draft', True), ('scan', None),
                             ('signature', ('other', True)), ('key', ('other', 0))):
            with patch.object(job, field, value):
                assert not q._offer_region(detail, job, box)
        assert not (folder / 'region.json').exists()
        q._zoom_during_scan(scene, [view], 10.1)
        q._zoom_during_scan(scene, [view], 10.4)
        assert q._detail is detail and detail.region_folder == folder and not detail.worker
        msg = folder / 'region.json'
        data = json.loads(msg.read_bytes())
        assert data['levels'] == 'auto' and data['box'] == list(detail.pending.box)
        first = detail.pending
        q._move(detail, ((.81, .4), (480, 360)), 10.41)
        q._update_region(detail, 10.45)
        assert detail.pending.path != first.path
        assert detail.pending.path.stem == json.loads(msg.read_bytes())['name']
        x, y, r, t = detail.pending.box
        assert x < .81*size[0] < r and y < .4*size[1] < t
        data = np.ones((t-y, r-x, 4), dtype='f')
        np.save(first.path, data)
        q.load()
        assert not detail.tiles and detail.pending
        if mode in ('fit', 'pending-export', 'pending-edit', 'pending-focus', 'unreadable'):
            detail.check_at = 13.
            if mode == 'fit':
                with patch.object(view, 'zoom', .5):
                    q.poll(scene, [view])
            elif mode == 'pending-export':
                export.return_value = True
                with patch.object(q, '_matches_controls', return_value=True):
                    q.poll(scene, [view])
            elif mode == 'unreadable':
                # A sharing violation must not hold the Viewer or kill Film.
                with patch.object(Path, 'unlink', side_effect=PermissionError):
                    q.clear()
                assert msg.exists()
            else:
                if mode == 'pending-edit':
                    preview_guard.invalidate_detail()
                else:
                    preview_guard.invalidate_focus()
                q.during_composite()
            assert not q.active(), mode
            if mode != 'unreadable':
                assert not msg.exists(), mode
            process.kill.assert_not_called()
            return
        if mode != 'lost':
            np.save(detail.pending.path, data)
        if mode == 'cancel':
            job.cancelled = True
            job.cleanup()
        elif mode == 'export':
            export.return_value = True
            q.during_composite()
        elif mode in ('focus', 'edit'):
            if mode == 'focus':
                preview_guard.invalidate_focus()
            else:
                preview_guard.invalidate_detail()
            q.during_composite()
        else:
            if mode == 'early':
                q.load()
                assert len(detail.tiles) == 1 and detail.tiles[0].pixels.size == data.size
            if mode == 'source':
                (folder / 'input').write_bytes(b'changed')
            if mode == 'data':
                detail.pending.path.write_bytes(b'corrupt')
            if mode == 'levels':
                q._stack.return_value = (None, Obj(size=size), 0., None)
            if mode == 'scene':
                job.owner_scene += 1
            image.return_value = native
            q.finish_region(job, scene, native)
            job.cleanup()
        if mode in ('early', 'late', 'spatial'):
            assert q.active() and detail.region_bound and len(detail.tiles) == 1
            assert detail.signature == (signature, 'auto', 52) and q._current(scene)
            q._move(detail, ((.11, .4), (480, 360)), 11.)
            q.poll(scene, [view])
            assert not detail.pending and q.active()
            q.clear()
        assert not q.active(), mode
        process.kill.assert_not_called()


for test in ('follow', 'follow-lost', 'follow-failed', 'follow-cold', 'follow-cold-exited', 'follow-cold-pan',
             'follow-cold-arrived', 'follow-cold-edit', 'early-fit', 'early-edit', 'early', 'late', 'spatial', 'lost', 'data', 'levels', 'scene', 'source',
             'focus', 'edit', 'export', 'cancel', 'fit', 'pending-export', 'pending-edit',
             'pending-focus', 'unreadable'):
    with TemporaryDirectory() as tmp:
        run(Path(tmp), test)
print('PASS visible scan region, latest pan, scope, publication races, handoff and invalidation')


cards = [Obj(node_group=Obj(session_uid=i), enable_for_preview=True,
             node=Obj(mute=False, as_pointer=lambda i=i: i + 50)) for i in range(6)]
live = Obj(compositor_effects=cards, frame_current_final=1.,
           render=Obj(resolution_x=3600, resolution_y=2400, resolution_percentage=100,
                      pixel_aspect_x=1., pixel_aspect_y=1., compositor_device='GPU',
                      compositor_precision='FULL'))
ev = Obj(value=0.)
with patch.object(q.native_effects, 'effect_node', lambda effect: effect.node), \
        patch.object(q.native_effects, 'get_input_value', lambda effect, name: ev.value):
    shown = Obj(controls=q._controls(live))
    for obj, name, value in [(cards[-1], 'enable_for_preview', False),
                             (cards[1].node, 'mute', True), (cards[1], 'node', None),
                             (live, 'compositor_effects', cards[::-1]),
                             (live, 'frame_current_final', 2.), (ev, 'value', .3333),
                             (live.render, 'resolution_percentage', 50)]:
        with patch.object(obj, name, value):
            assert not q._matches_controls(live, shown), name
        assert q._matches_controls(live, shown), name
    assert not q._matches_controls(Obj(), shown)
print('PASS native edits, card ordering, missing nodes, exposure and render dimensions')
