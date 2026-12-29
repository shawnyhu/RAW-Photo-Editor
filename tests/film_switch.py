# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --offline-mode --python-exit-code 1 -P tests/film_switch.py -- --real-film"""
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
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / 'chart.exr'
    pixels = np.random.default_rng(7).random((128, 192, 3), dtype=np.float32)
    assert oiio.ImageBuf(pixels).write(str(source), oiio.FLOAT)
    during_input(root, source)
    if '--real-film' in sys.argv:
        real_worker(root, source)
