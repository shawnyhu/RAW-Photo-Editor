# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --offline-mode --python-exit-code 1 -P tests/film_switch.py -- --real-film"""
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    film_backend, film_preview as preview, film_reuse, film_session as session, spektrafilm_engine as engine,
)


def scheduler():
    scene = Obj(session_uid=2)
    windows = [Obj(scene=Obj(session_uid=1))]
    api = Obj(app=Obj(background=False), context=Obj(window_manager=Obj(windows=windows)))
    key = (3, 'film')
    for mode in ('before', 'submitted', 'timeout', 'return', 'changed', 'completed'):
        process = Mock()
        process.poll.return_value = None
        worker = Obj(process=process, captured='old', last=0.)
        with (TemporaryDirectory() as folder, patch.object(preview, 'bpy', api),
              patch.object(preview, '_session', worker), patch.object(preview, '_job', None),
              patch.object(preview, '_pending', {}), patch.object(preview, '_seen', {}),
              patch.object(preview.jobs, 'export_running', return_value=False) as exporting,
              patch.object(preview, '_complete', wraps=preview._complete) as complete):
            scratch = Obj(name=folder, cleanup=Mock())
            job = preview.PreviewJob(key, process, None, scratch, ('old', True), interactive=True, owner_scene=1)
            preview._job = job
            work = Path(folder)
            for field, value in (('owner_scene', 0), ('owner_scene', 2), ('draft', True), ('interactive', False)):
                with patch.object(job, field, value):
                    preview.switching_to(scene)
            windows.append(Obj(scene=scene))
            preview.switching_to(scene)
            windows.pop()
            exporting.return_value = True
            preview.switching_to(scene)
            exporting.return_value = False
            assert not job.retire_at and not list(work.iterdir())
            if mode == 'submitted':
                session._submit(work)
            if mode == 'completed':
                job.done.touch()
            preview.switching_to(scene)
            preview.switching_to(scene)
            if mode in {'submitted', 'timeout'}:
                assert bool(job.retire_at) == (mode == 'timeout')
                assert preview._poll_job(job, {}, job.retire_at + 1) is job
                process.kill.assert_called_once()
                process.poll.return_value = 1
                assert preview._poll_job(job, {}, job.retire_at + 2) is None
            else:
                if mode != 'completed':
                    assert preview._poll_job(job, {}, job.retire_at - .1) is job
                    assert not job.cancelled and not scratch.cleanup.called
                    session.publish(job.done, dict(superseded=True))
                active = {}
                if mode in {'return', 'changed'}:
                    active[key] = object()
                    preview._seen[key] = job.signature if mode == 'return' else ('fresh', True)
                assert preview._poll_job(job, active, 42.) is None
                assert (key in preview._pending) == (mode == 'return')
                assert worker.captured is None and worker.last == 42.
                process.kill.assert_not_called()
            if mode != 'submitted':
                complete.assert_not_called()
            scratch.cleanup.assert_called_once()
    print('PASS direct scan cancellation, submitted fallback, timeout, published result and A-B-A')


def deferred_scheduler():
    """Only a valid result for the current selection may replace the fitted frame."""
    from bl_ext.user_default.raw_photo_editor import adaptive_preview as adaptive
    key, fit = (3, 'film'), ('fit', True)
    for mode in ('gesture', 'export', 'roundtrip', 'edit', 'bad_size', 'invalid_file', 'crash'):
        process = Mock()
        process.poll.return_value = None
        process.returncode = None
        pending = Obj(size=(3600, 2400), deselected=lambda: mode == 'roundtrip',
                      invalidated=lambda: mode in ('roundtrip', 'edit'))
        worker = Obj(process=process, last=1., rendered=True)
        scene, node = Obj(session_uid=1), Obj(status='Ready')
        active = {key: (scene, node, ())}
        with (TemporaryDirectory() as folder,
              patch.multiple(preview, _session=worker, _seen={key: fit}, _pending={}),
              patch.object(preview.jobs, 'export_running', return_value=mode == 'export'),
              patch.object(adaptive, '_modal', return_value=mode == 'gesture') as gesture,
              patch.object(adaptive, 'publish_native', return_value=None) as publish,
              patch.object(preview, '_verified_result') as verify,
              patch.object(preview, '_finish') as finish):
            scratch = Obj(name=folder, cleanup=Mock())
            job = preview.PreviewJob(key, process, None, scratch, fit, interactive=True,
                                     owner_scene=1, deferred=pending)
            if mode == 'edit':
                preview._seen[key] = ('new', True)
                preview._pending[key] = 4.
                assert preview._poll_job(job, active, 2.) is job
                assert not session.claim_native(Path(folder))
            if mode == 'export':
                assert preview._poll_job(job, active, 2.) is job
                process.kill.assert_called_once()
                process.poll.return_value = 1
            elif mode == 'crash':
                process.poll.return_value = 1
                with patch.object(preview.jobs, '_worker_error', return_value='failed'):
                    assert preview._poll_job(job, active, 3.) is None
                assert not preview._pending and node.status == 'Ready'
                scratch.cleanup.assert_called_once()
                continue
            else:
                session.publish(job.done, dict(size=(1, 1) if mode == 'bad_size' else pending.size))
            if mode == 'gesture':
                assert preview._poll_job(job, active, 2.) is job
                scratch.cleanup.assert_not_called()
                publish.assert_not_called()
                gesture.return_value = False
            if mode == 'invalid_file':
                verify.side_effect = ValueError('result replaced')
            assert preview._poll_job(job, active, 3.) is None
            scratch.cleanup.assert_called_once()
            if mode != 'export':
                process.kill.assert_not_called()
            if mode == 'gesture':
                publish.assert_called_once_with(job, scene, node)
            else:
                publish.assert_not_called()
            if mode == 'invalid_file':
                verify.assert_called_once_with(job)
            finish.assert_not_called()
            assert node.status == 'Ready'
            assert preview._pending == ({key: 4.} if mode == 'edit' else {})
    print('PASS deferred Fit gesture, export, roundtrip, edit, size, file and worker failure')


def software_deferred_edit():
    """Never let an obsolete software scan block the next adjustment."""
    for state in ('queued', 'running', 'writing'):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            key = (3, 'film')
            process = Mock()
            process.poll.return_value = None
            if state != 'queued':
                assert session.claim_native(path)
            if state == 'writing':
                (path / 'native-finished').touch()
            pending = Obj(deselected=lambda: False, invalidated=lambda: True)
            job = preview.PreviewJob(key, process, None, Obj(name=folder, cleanup=Mock()),
                                     ('fit', True), interactive=True, owner_scene=1,
                                     deferred=pending, scan=Obj(key=('software', True, 0)))
            with (patch.multiple(preview, _session=Obj(process=process, last=1.),
                                 _seen={key: ('edit', True)}, _pending={key: 4.}),
                  patch.object(preview.jobs, 'export_running', return_value=False)):
                assert preview._poll_job(job, {}, 2.) is job
                assert preview._pending[key] == 4.
                if state == 'running':
                    assert job.cancelled and not job.retire_at
                    process.kill.assert_called_once()
                else:
                    assert job.retire_at and not job.cancelled
                    process.kill.assert_not_called()
                    assert (path / 'discard-output').exists() == (state == 'writing')
    print('PASS obsolete software scan yields to new edits before, during and after the device call')


def output_scheduler():
    """The device can return just before the key event or just before the kill."""
    old, new = Obj(session_uid=1), Obj(session_uid=2)
    key = (3, 'film')
    for phase in ('at-key', 'at-poll'):
        for mode in ('switch', 'return', 'changed', 'published', 'timeout', 'export'):
            window = Obj(scene=old)
            api = Obj(app=Obj(background=False), context=Obj(window_manager=Obj(windows=[window])))
            process = Mock()
            process.poll.return_value = None
            worker = Obj(process=process, captured='old', last=0.)
            with (TemporaryDirectory() as tmp, patch.object(preview, 'bpy', api),
                  patch.object(preview, '_session', worker), patch.object(preview, '_job', None),
                  patch.object(preview, '_pending', {}), patch.object(preview, '_seen', {}),
                  patch.object(preview.jobs, 'export_running', return_value=False) as exporting,
                  patch.object(preview, '_finish') as finish):
                work = Path(tmp)
                scratch = Obj(name=tmp, cleanup=Mock())
                job = preview.PreviewJob(key, process, None, scratch, ('old', True), interactive=True, owner_scene=1)
                preview._job = job
                session._submit(work)
                assert not session.discard_output(work) and not (work / 'discard-output').exists()
                if phase == 'at-key':
                    session._output_check(work, ready=True)
                preview.switching_to(new)
                window.scene = new
                if phase == 'at-poll':
                    assert job.switch_requested and not job.retire_at
                    session._output_check(work, ready=True)
                    assert preview._poll_job(job, {}, 40.) is job
                    assert not job.switch_requested
                assert job.retire_at and not job.cancelled
                assert (work / 'native-finished').is_file() and (work / 'discard-output').is_file()
                try:
                    session._output_check(work)
                except session._Superseded:
                    pass
                else:
                    raise AssertionError('The worker missed a discarded output')
                assert preview._poll_job(job, {}, job.retire_at - .1) is job
                process.kill.assert_not_called()
                scratch.cleanup.assert_not_called()
                active = {}
                if mode in {'timeout', 'export'}:
                    exporting.return_value = mode == 'export'
                    now = job.retire_at - .05 if exporting.return_value else job.retire_at + .01
                    assert preview._poll_job(job, {}, now) is job
                    process.kill.assert_called_once()
                    job.done.touch()  # Publication must not allow immediate reuse of a dying child.
                    assert preview._poll_job(job, {}, now) is job
                    scratch.cleanup.assert_not_called()
                    process.poll.return_value = 1
                else:
                    if mode in {'return', 'changed', 'published'}:
                        window.scene = old
                        active[key] = object()
                        preview._seen[key] = ('fresh', True) if mode == 'changed' else job.signature
                    # A normal publication may win the race after the last output check.
                    reply = dict(size=[192, 128], captured='old') if mode == 'published' else dict(superseded=True)
                    session.publish(job.done, reply)
                assert preview._poll_job(job, active, 42.) is None
                assert (key in preview._pending) == (mode in {'return', 'published'})
                finish.assert_not_called()
                scratch.cleanup.assert_called_once()
                if mode not in {'timeout', 'export'}:
                    assert worker.captured is None and worker.last == 42.
                    process.kill.assert_not_called()
    print('PASS post-render cancellation at key/poll, timeout, export, late success and A-B-A')


def during_input(folder, image):
    clock = Mock(now=0.)
    clock.monotonic.side_effect = lambda: clock.now
    clock.sleep.side_effect = lambda _: setattr(clock, 'now', 61.)
    request = dict(folder=str(folder), source=str(image), recipe={}, draft=False, native_scan='old')
    session.publish(folder / 'next.json', request)
    with (patch.dict(sys.modules, film_backend=film_backend, spektrafilm_engine=engine),
          patch.object(engine, 'preview_session') as context, patch.object(session, 'time', clock),
          patch.object(film_reuse, 'identify', side_effect=lambda *_: session.claim_native(folder)) as claim,
          patch.object(engine, 'render_rgba') as render):
        session.serve(folder, None)
        claim.assert_called_once()
        render.assert_not_called()
        context.return_value.__enter__.return_value.reset.assert_not_called()
    assert json.loads((folder / 'done.json').read_text()) == {'superseded': True}
    assert not (folder / 'result.exr').exists()
    print('PASS cancellation during identification skips render, output and device reset')


def during_output(folder, image, *, real):
    """Run three requests serially and switch as the second native call returns."""
    folder.mkdir()
    clock = Mock(now=0.)
    clock.monotonic.side_effect = lambda: clock.now
    clock.sleep.side_effect = lambda _: setattr(clock, 'now', 61.)
    publish, check = session.publish, session._output_check
    works = [folder / str(i) for i in range(3)]
    recipe = dict(film='kodak_portra_400', grain=False, halation=False, frame=1.)
    replies = []

    def send(work):
        work.mkdir()
        publish(folder / 'next.json', dict(folder=str(work), source=str(image), recipe=recipe,
                                           native_scan=work.name, draft=False, exposure=0., verify_cache=str(folder)))

    def next_request(path, data):
        publish(path, data)
        if path.name == 'done.json':
            replies.append(data)
            if len(replies) < len(works):
                send(works[len(replies)])

    def switch(work, *, ready=False):
        check(work, ready=ready)
        if ready and work == works[1]:
            assert (work / 'native-claim').is_file() and session.discard_output(work)

    send(works[0])
    with (patch.dict(sys.modules, film_backend=film_backend, spektrafilm_engine=engine),
          patch.object(session, 'time', clock), patch.object(session, 'publish', side_effect=next_request),
          patch.object(session, '_output_check', side_effect=switch),
          patch.object(session, 'verify_result', wraps=session.verify_result) as verify,
          engine.preview_session() as batch,
          patch.object(engine, 'preview_session', return_value=nullcontext(batch)),
          patch.object(batch, 'reset', wraps=batch.reset) as reset,
          patch.object(batch, 'prepare', wraps=batch.prepare if real else None),
          patch.object(engine, 'render_rgba', wraps=engine.render_rgba if real else lambda pixels, **kw: pixels) as render):
        session.serve(folder, None)
        assert render.call_count == 3 and len(replies) == 3, replies
        assert replies[1] == {'superseded': True}, replies
        assert [call.args[0].parent for call in verify.call_args_list] == [works[0], works[2]]
        assert not (works[1] / 'result.verified').exists()
        reset.assert_not_called()
    assert all(replies[i].get('size') == (192, 128) for i in (0, 2)), replies
    if real:
        assert replies[2]['created'] == 1 and replies[2]['reused'] == 2, replies
    frames = [oiio.ImageBuf(str(works[i] / 'result.exr')).get_pixels(oiio.FLOAT) for i in (0, 2)]
    assert frames[0].shape == (128, 192, 4) and frames[0].tobytes() == frames[1].tobytes()
    print('PASS discarded native result skipped verification and preserved device and next frame', real)


def real_worker(folder, image):
    worker = preview.warm_session()
    recipe = dict(film='kodak_portra_400', grain=False, halation=False, frame=1.)
    frames = []
    try:
        for i in range(3):
            work = folder / str(i)
            work.mkdir()
            if i == 1:
                assert session.claim_native(work)
            session.publish(worker.folder / 'next.json', dict(folder=str(work), source=str(image),
                            recipe=recipe, draft=False, native_scan=str(i), exposure=0.))
            deadline = time.monotonic() + 120
            done = work / 'done.json'
            while not done.is_file():
                assert worker.process.poll() is None and time.monotonic() < deadline
                time.sleep(.02)
            result = json.loads(done.read_text())
            if i == 1:
                assert result == {'superseded': True} and not (work / 'result.exr').exists()
                continue
            assert result.get('created') == 1 and result['reused'] == i // 2, result
            frames.append(oiio.ImageBuf(str(work / 'result.exr')).get_pixels(oiio.FLOAT))
        assert frames[0].shape == (128, 192, 4) and np.isfinite(frames[0]).all()
        assert frames[0].tobytes() == frames[1].tobytes()
        print('PASS device reused after cancellation, decoded float32 RGBA identical')
    finally:
        preview._stop()


scheduler()
deferred_scheduler()
software_deferred_edit()
output_scheduler()
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / 'chart.exr'
    pixels = np.random.default_rng(7).random((128, 192, 3), dtype=np.float32)
    assert oiio.ImageBuf(pixels).write(str(source), oiio.FLOAT)
    during_input(root, source)
    during_output(root / 'output', source, real='--real-film' in sys.argv)
    if '--real-film' in sys.argv:
        real_worker(root, source)
