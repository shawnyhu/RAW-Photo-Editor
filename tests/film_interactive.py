# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed extension's disposable draft and persistent Lite worker.

Add -- --real-film to render using native Metal/Vulkan and compare to single frames.
"""
from contextlib import closing, nullcontext
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import (
    film_backend, film_node, film_preview as preview, spektrafilm_engine as engine)


def add_effect(scene, name, kind, has_input=True):
    tree = bpy.data.node_groups.new(name, 'CompositorNodeTree')
    if has_input:
        tree.interface.new_socket(name='Image', in_out='INPUT', socket_type='NodeSocketColor')
    tree.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    node = tree.nodes.new(kind)
    if has_input:
        tree.links.new(tree.nodes.new('NodeGroupInput').outputs[0], node.inputs['Image'])
    tree.links.new(node.outputs['Image'], tree.nodes.new('NodeGroupOutput').inputs[0])
    scene.compositor_effects.new(name).node_group = tree
    return node


def read(path):
    with closing(oiio.ImageInput.open(str(path))) as reader:
        return reader.read_image(format=oiio.FLOAT)


def draft_check(folder, source, scene, film):
    key = preview._key(film)
    with patch.object(engine, 'render_rgba', side_effect=lambda pixels, **kw: pixels):
        size = film_backend.process(source, folder/'result.exr', {}, draft=True)
    assert size == (800, 128)
    assert read(folder/'result.exr').shape == (102, 640, 4)
    previous = bpy.data.images.new('Settled', width=800, height=128, float_buffer=True)
    film_node.apply_result(film, previous)
    node_key = preview._stamp_key(film)
    film[node_key] = 'settled'
    job = preview.PreviewJob(key, None, None, SimpleNamespace(name=str(folder)))
    preview._show_draft(film, job, size)
    draft = preview._result_image(film)
    assert draft != previous and tuple(draft.size) == size
    assert 'photo_editor_decode_cache' not in draft and film[node_key] == 'settled'
    preview._restore_drafts()
    assert preview._result_image(film) == previous
    preview._show_draft(film, job, size)
    film.live_preview = False
    assert preview._result_image(film) == previous
    film.live_preview = True
    assert preview._input_key(scene, film)
    preview._stop()
    print('PASS 640px draft, original canvas, save and pause restore settled cache', flush=True)


def scheduler_check(scene, film, exposure):
    for width, height, seconds in [(1920, 1280, 300.), (6048, 4032, 1016.064), (9504, 6336, 1200.)]:
        canvas = SimpleNamespace(render=SimpleNamespace(resolution_x=width, resolution_y=height))
        assert preview._render_timeout(canvas, False) == seconds
        assert preview._render_timeout(canvas, True) == 300.
    key = preview._key(film)
    active = {key: (scene, film, ())}
    preview._seen[key] = preview._signature(film, scene)[0]
    # Developer EV and ordinary upstream compositor adjustments notify Film
    # through the input signature, with no call to Film's request callback.
    with (patch.object(preview, '_active_nodes', return_value=active),
          patch.object(preview, '_start', return_value=None) as start,
          patch.object(preview, 'time') as clock):
        clock.monotonic.return_value = 20.
        exposure.inputs['Exposure'].default_value = .1
        preview._tick()
        assert not start.called and key in preview._pending
        clock.monotonic.return_value = 20.12
        exposure.inputs['Exposure'].default_value = .2
        preview._tick()
        assert start.call_args.kwargs.get('draft') and key in preview._pending
        clock.monotonic.return_value = 20.5
        preview._tick()
        assert start.call_count == 2 and not start.call_args.kwargs and key not in preview._pending
    preview._stop()
    exposure.inputs['Exposure'].default_value = 0.
    print('PASS moving upstream exposure uses a draft and settles at full preview quality', flush=True)


def coalescing_check(folder, scene, film, exposure):
    """Finish a real graph signature with a controlled, asynchronous worker."""
    key = preview._key(film)
    active = {key: (scene, film, ())}
    mark = preview._stamp_key(film)
    for mode in ('duplicate', 'return', 'changed', 'token', 'error', 'invalid', 'cancel', 'draft'):
        preview._stop()
        exposure.inputs['Exposure'].default_value = 0.
        signature, missing = preview._signature(film, scene)
        assert not missing and signature[1]
        preview._seen[key] = signature
        process = Mock()
        process.poll.return_value = None
        job = preview.PreviewJob(key, process, None, SimpleNamespace(name=str(folder), cleanup=Mock()),
                                 signature, interactive=True, draft=mode == 'draft',
                                 input_token=preview._input_key(scene, film))
        job.done.unlink(missing_ok=True)
        session = SimpleNamespace(last=time.monotonic(), process=process, close=Mock(), heavy=False)
        with (patch.object(preview, '_active_nodes', return_value=active),
              patch.object(preview, '_session', session),
              patch.object(preview, '_start', return_value=None) as start,
              patch.object(preview, '_show_draft') as show,
              patch.object(preview, '_finish', return_value={'photo_editor_decode_cache': 'a'*64}) as finish):
            preview._job = job
            preview._pending[key] = time.monotonic() + 10
            if mode in ('return', 'changed'):
                exposure.inputs['Exposure'].default_value = .5
                preview._tick()
                assert preview._job is job and signature != preview._seen[key]
                if mode == 'return':
                    exposure.inputs['Exposure'].default_value = 0.
            if mode == 'token':
                job.input_token = 'another-input'
            if mode == 'invalid':
                finish.side_effect = ValueError('Failed file check')
            if mode == 'cancel':
                preview.discard_scan(film)
                assert job.cancelled
                process.poll.return_value = 1
            record = {'error': 'Interrupted'} if mode == 'error' else {'size': [800, 128]}
            job.done.write_text(json.dumps(record), encoding='utf-8')
            preview._tick()
            assert preview._job is None
            if mode in ('duplicate', 'return'):
                assert finish.call_count == 1 and not start.called
                assert key not in preview._pending and key not in preview._dragging and key not in preview._quick
                assert film[mark] == signature[0] + ':' + 'a'*64
                del film[mark]
            else:
                assert finish.call_count == int(mode == 'invalid')
                assert key in preview._pending or start.called
                assert show.call_count == int(mode == 'draft')
    preview._stop()
    print('PASS coalesced same scan, A-B-A, stale input, retry, cancellation and draft guards', flush=True)


def warm_check(folder, scene, film):
    """A setup hint can bridge a switch. No stale frame or endless restart."""
    from bl_ext.user_default.raw_photo_editor import focus_memory, viewport_tile

    key = preview._key(film)
    active = {key: (scene, film, ())}
    signature, missing = preview._signature(film, scene)
    assert not missing and signature[1]
    window = SimpleNamespace(scene=scene, workspace={'blender_raw_workspace': True})
    foreground = SimpleNamespace(app=SimpleNamespace(background=False, is_job_running=lambda job: False),
                                 context=SimpleNamespace(window_manager=SimpleNamespace(windows=[window])))
    process = Mock()
    process.poll.return_value = None
    scratch = SimpleNamespace(name=str(folder), cleanup=Mock())
    with (patch.object(preview, '_session', None),
          patch.object(preview.jobs, 'export_running', return_value=False) as exporting,
          patch.object(preview.jobs, '_start', return_value=(process, scratch)) as launch,
          patch.object(preview.preview_guard, 'busy', return_value=False),
          patch.object(focus_memory, 'available', return_value=128 << 20) as memory):
        with patch.object(preview, 'bpy', foreground):
            preview._prewarm(scene)
            assert not launch.called
            memory.return_value = 8 << 30
            exporting.return_value = True
            preview._prewarm(scene)
            assert not launch.called
            exporting.return_value = False
            preview._prewarm(scene)
            preview._prewarm(scene)
            assert launch.call_count == 1 and (folder / 'prepare-detail').is_file()
            assert not (folder / 'next.json').exists()
        session = preview._session
        start = session.last
        assert not preview._release_idle({}, start + 1)
        assert preview._release_idle({}, start + 4)
        assert not preview._release_idle(active, start + 30)
        assert preview._release_idle(active, start + 46)
        session.heavy = True
        assert preview._release_idle(active, start + 26)
        assert preview._release_idle({}, start + 1)
        session.heavy = False
        memory.return_value = 128 << 20
        assert preview._release_idle(active, start + 1)
        with patch.object(viewport_tile, 'awaiting_first', return_value=True):
            assert not preview._release_idle(active, start + 1)
        memory.return_value = 8 << 30
        exporting.return_value = True
        assert preview._release_idle(active, start + 1)
        exporting.return_value = False

        def scan():
            return preview.PreviewJob(key, process, scratch, TemporaryDirectory(), signature, interactive=True)

        # Completion raced a change of photo. Never show that result or
        # blindly kill the idle renderer that delivered it.
        stale = scan()
        stale.done.write_text('{}', encoding='utf-8')
        with patch.object(preview, '_finish', side_effect=AssertionError('Published stale frame')):
            preview._poll_job(stale, {}, start + 1)
        assert not stale.done.exists() and not process.kill.called
        assert preview.warm_session() is session and launch.call_count == 1

        process.poll.return_value = 1
        session.rendered = True
        preview._seen[key] = signature
        assert not preview._poll_job(scan(), active, start + 2)
        assert preview._pending.pop(key) == start + 2
        assert preview._release_idle(active, start + 2)
        with patch.object(preview.jobs, '_worker_error', return_value='crashed'):
            session.rendered = False  # Cold attempts do not auto-retry.
            preview._poll_job(scan(), active, start + 3)
            assert key not in preview._pending and film.status == 'crashed'
            session.rendered = True
            memory.return_value = 128 << 20
            preview._poll_job(scan(), active, start + 4)
            assert key not in preview._pending
    preview._stop()
    print('PASS single warm-up, idle limits, memory, completed switch and bounded crash recovery', flush=True)


def direct_check(folder, scene, film):
    """Recover from startup failures once without losing the snapshot path."""
    key = preview._key(film)
    signature = preview._signature(film, scene)[0]
    active = {key: (scene, film, ())}
    scratch = SimpleNamespace(name=str(folder), cleanup=Mock())
    process = Mock()
    process.poll.return_value = None
    with (patch.object(preview, '_session', None),
          patch.object(preview, '_direct_failed', False),
          patch.object(preview, '_pending', {}),
          patch.object(preview, '_seen', {key: signature}),
          patch.object(preview, '_session_headroom', return_value=True),
          patch.object(preview.jobs, 'export_running', return_value=False),
          patch.object(preview.jobs, 'release_worker') as release,
          patch.object(preview.jobs, '_start', return_value=(process, scratch)) as launch):
        standalone = preview.warm_session(direct=True)
        launch.assert_called_once_with(dict(mode='film_session', direct_only=True), blender=False)
        assert preview.warm_session() is standalone and preview.warm_session(direct=True) is standalone
        full = preview.warm_session(direct=False)
        release.assert_called_once()
        assert not full.direct_only and launch.call_count == 2
        assert preview.warm_session(direct=True) is full
        preview._session = None
        launch.side_effect = [OSError('no interpreter'), (process, scratch)]
        assert not preview.warm_session(direct=True).direct_only
        assert preview._direct_failed
        launch.assert_called_with(dict(mode='film_session'), blender=True)

        launch.side_effect = None
        preview._session = None
        preview._direct_failed = False
        standalone = preview.warm_session(direct=True)
        now = standalone.last + 1.
        process.poll.return_value = 1
        def failed(**kwargs):
            return preview.PreviewJob(key, process, scratch, TemporaryDirectory(), signature,
                                      interactive=True, **kwargs)

        preview._poll_job(failed(cancelled=True), active, now)
        assert not preview._pending and not preview._direct_failed
        preview._poll_job(failed(), active, now)
        assert preview._direct_failed and preview._pending.pop(key) == now
        assert not preview.warm_session(direct=True).direct_only
        launch.assert_called_with(dict(mode='film_session'), blender=True)
        with patch.object(preview.jobs, '_worker_error', return_value='bad startup'):
            preview._poll_job(failed(), active, now)
            assert not preview._pending and film.status == 'bad startup'
    print('PASS direct Film startup, one Blender fallback, cancellation and snapshot transition')


def worker_check(folder, source, scene, film, exposure):
    key = preview._key(film)
    active = {key: (scene, film, ())}

    def scan(*, direct=None, draft=False, fail=False, duplicate=False):
        preview._pending.clear()
        signature, missing = preview._signature(film, scene)
        assert signature[1] and not missing
        preview._seen[key] = signature
        if draft:
            preview._pending[key] = time.monotonic() + .35
        job = preview._interactive(key, scene, film, TemporaryDirectory(), direct,
                                   preview._input_key(scene, film), draft)
        try:
            if duplicate:
                preview._pending[key] = time.monotonic() + .35
            start = time.monotonic()
            while not job.done.is_file():
                assert time.monotonic() - start < 180 and job.process.poll() is None, (
                    Path(job.worker_dir.name)/'worker.log').read_text(errors='replace')[-1600:]
                time.sleep(.03)
            info = json.loads(job.done.read_text())
            print('LIVE', 'draft' if draft else 'settled', info, round(time.monotonic()-start, 4), flush=True)
            if fail:
                assert 'error' in info
                with np.testing.assert_raises(RuntimeError):
                    preview._complete(job, active)
            else:
                preview._complete(job, active)
                if duplicate:
                    assert key not in preview._pending
                assert preview._result_image(film)
            return info
        finally:
            job.cleanup()

    def compare(path, ev=None):
        reference = folder / 'reference.exr'
        recipe = {**film_node.recipe(film), 'frame': scene.frame_current + scene.frame_subframe}
        film_backend.process(path, reference, recipe, raw_exposure=ev)
        actual = read(preview._result_image(film).filepath)
        expected = read(reference)
        assert np.isfinite(actual).all() and np.ptp(actual[..., :3]) > .01
        delta = np.max(np.abs(actual - expected))
        assert delta < 1e-5, delta
        print('LIVE_DIFF', film.film, float(delta), flush=True)

    # The worker can take a device hint before any recipe or pixels exist.
    # The first real scan must still count as the only renderer creation.
    session = preview.warm_session(direct=True)
    assert session.direct_only
    hint = session.folder / 'prepare-detail'
    hint.touch()
    deadline = time.monotonic() + 90.
    while hint.exists():
        assert time.monotonic() < deadline and session.process.poll() is None
        time.sleep(.02)
    assert not (session.folder / 'next.json').exists() and not (session.folder / 'input.exr').exists()
    film_node.apply_stock_defaults(film, 'kodak_portra_400')
    with patch.object(preview, '_snapshot', side_effect=AssertionError('Captured direct input')):
        assert scan(direct=(source, .25))['created'] == 1
        assert scan(direct=(source, .25))['reused'] == 1
        compare(source, .25)
    assert preview._session is session and session.rendered
    # An edited input requires a real Blender process for its first capture.
    assert scan(duplicate=True)['created'] == 1
    assert preview._session is not session and session.process.poll() is not None
    session = preview._session
    assert not session.direct_only and session.rendered
    captured = session.folder / 'input.exr'
    compare(captured)
    with patch.object(preview, '_snapshot', side_effect=AssertionError('Re-captured unchanged input')):
        film_node.apply_stock_defaults(film, 'kodak_portra_800')
        assert scan(draft=True)['reused'] == 1
        assert scan(draft=True)['reused'] == 2
        assert scan()['reused'] == 3
        compare(captured)
    before = read(captured)
    exposure.inputs['Exposure'].default_value = 1.
    assert scan()['reused'] == 4
    np.testing.assert_allclose(read(captured)[..., :3], before[..., :3] * 2, atol=1e-5)
    compare(captured)
    film_node.apply_stock_defaults(film, 'ilford_hp5_plus')
    assert scan(direct=(source, 1.))['reused'] == 5
    compare(source, 1.)
    small = folder / 'small.exr'
    with closing(oiio.ImageOutput.create(str(small))) as out:
        assert out.open(str(small), oiio.ImageSpec(128, 96, 4, oiio.FLOAT))
        assert out.write_image(read(source)[:96, :128].copy())
    assert scan(direct=(small, .125))['reused'] == 6
    compare(small, .125)
    assert preview._session is session
    scan(direct=(folder / 'missing.exr', 0.), fail=True)
    assert scan(direct=(source, .25))['created'] == 2
    compare(source, .25)
    assert preview._session is session
    preview._stop()
    assert session.process.poll() is not None and not session.folder.exists()
    print('PASS native preview pipeline reuse, draft, new size, recipe, EV and error recovery', flush=True)


def run(folder, real):
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 800, 128
    scene.render.resolution_percentage = 100
    source = folder / 'source.exr'
    pixels = np.full((128, 800, 4), (.12, .25, .4, 1.), dtype=np.float32)
    pixels[..., 0] = np.linspace(.01, .9, 800)
    with closing(oiio.ImageOutput.create(str(source))) as out:
        spec = oiio.ImageSpec(800, 128, 4, oiio.FLOAT)
        spec.attribute('oiio:ColorSpace', 'Linear Rec.709')
        assert out.open(str(source), spec) and out.write_image(pixels)
    image = bpy.data.images.load(str(source))
    image.colorspace_settings.name = 'Linear Rec.709'
    add_effect(scene, 'Source', 'CompositorNodeImage', False).image = image
    exposure = add_effect(scene, 'Exposure', 'CompositorNodeExposure')
    film = add_effect(scene, 'Film', film_node.FILM_TYPE)
    film.live_preview = True
    draft_check(folder, source, scene, film)
    scheduler_check(scene, film, exposure)
    coalescing_check(folder, scene, film, exposure)
    warm_check(folder, scene, film)
    direct_check(folder, scene, film)
    if real:
        worker_check(folder, source, scene, film, exposure)


real = '--real-film' in sys.argv
try:
    with (TemporaryDirectory() as tmp, nullcontext() if real else
          patch.multiple(engine, backend_error=lambda: '', default_film=lambda: 'kodak_portra_400',
                         validate_parameter=lambda *args: None)):
        run(Path(tmp), real)
finally:
    preview._stop()
