# SPDX-License-Identifier: GPL-3.0-or-later
"""Cancellation is non-blocking and a stale worker result is never presented."""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bl_ext.user_default.raw_photo_editor import film_preview, film_session, jobs


def delayed_process():
    process = Mock(returncode=None)
    process.poll.side_effect = lambda: process.returncode
    process.wait.side_effect = AssertionError('UI blocked on a worker')
    return process


def cancellation(folder):
    with (patch.object(jobs, 'bpy', SimpleNamespace(app=SimpleNamespace(background=False))),
          patch.object(jobs, 'redraw'), patch.object(jobs, '_retiring', []),
          patch.object(jobs, '_export', None), patch.object(jobs, '_shutting_down', False)):
        process = delayed_process()
        session, request = Mock(), Mock()
        jobs.release_worker(process, request)
        jobs.release_worker(process, session)
        jobs._reap_workers()
        process.kill.assert_called_once()
        request.assert_not_called()
        session.assert_not_called()
        process.returncode = -9
        jobs._reap_workers()
        request.assert_called_once()
        session.assert_called_once()
        assert not jobs._retiring

        process = delayed_process()
        cleanup = Mock()
        stack = ExitStack()
        stack.callback(cleanup)
        report = folder / 'report'
        jobs._export = jobs._ExportJob(process, Mock(), stack, report, 2)
        jobs.cancel_export()
        jobs.cancel_export()
        process.terminate.assert_called_once()
        assert jobs.export_running() and 'Cancelling' in jobs.export_status()
        with patch.object(jobs.time, 'monotonic', return_value=jobs._export.stopping+1):
            jobs._poll_export()
            jobs._poll_export()
        process.kill.assert_called_once()
        cleanup.assert_not_called()
        report.write_text('{"name":"A","uid":"a","ok":true}\n')
        process.returncode = -9
        jobs._poll_export()
        assert not jobs.export_running() and '1 / 2 saved' in jobs.export_status()
        cleanup.assert_called_once()


def verification(folder):
    job = SimpleNamespace(process=SimpleNamespace(returncode=0), snapshot_dir=SimpleNamespace(name=folder))
    result = folder / 'result.exr'
    payload = b'render'
    key = sha256(payload).hexdigest()
    dest = folder / (key + '.exr')
    with (patch.object(film_preview.catalog, 'cache_dir', return_value=folder),
          patch.object(film_preview, '_bind_result', side_effect=lambda node, k, d: (k, d)) as bind):
        for previous in (b'broken', payload, payload):
            result.write_bytes(payload)
            dest.write_bytes(previous)
            film_session.verify_result(result, folder)
            if bind.call_count == 2:
                dest.write_bytes(b'changed after verification')
            with patch.object(film_session, 'file_digest', side_effect=AssertionError('UI digest')):
                assert film_preview._finish(job, None) == (key, dest)
            assert dest.read_bytes() == payload
        result.write_bytes(payload)
        film_session.verify_result(result, folder)
        result.write_bytes(b'bad')
        try:
            film_preview._finish(job, None)
        except ValueError:
            pass
        else:
            raise AssertionError('Changed result accepted')
        assert bind.call_count == 3


with TemporaryDirectory() as path:
    cancellation(Path(path))
    verification(Path(path))
print('PASS asynchronous cleanup, export cancellation and deferred verification')
