# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender. A memory miss may prepare bytes, never a visible frame."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview as engine, catalog, edited_preview, film_preview as film, jobs,
    native_effects, preview_guard, viewer_resolution as resolution, viewport_tile,
)


class Item(Obj):
    def get(self, key, default=None):
        return getattr(self, key, default)


def check(directory):
    source = directory / 'original.jpg'
    source.write_bytes(b'initial source')
    image = Item(has_data=True, size=(1024, 683), photo_editor_preview_limit=1024,
                 photo_editor_source_edge=6048)
    scene = Item(session_uid=17, compositor_effects=list(range(6)), as_pointer=lambda: 11)
    photo = Item(image=image, scene=scene, uid='P', decode_key='small', status='Ready', packed=False)
    developer = Item(photo_uid='P', auto_exposure='AS_SHOT', error='')
    window = Item(scene=scene, workspace={'blender_raw_workspace': True}, modal_operators={})
    wm = Item(windows=[window], blender_raw_keep_focus=False)
    ui = Item(context=Item(window_manager=wm), app=Item(background=False))
    views = [Item(size=image.size, zoom=.64, detail_visible=True)]
    token = (11, 'P', 'look', 'small')
    canvas = resolution.IdleCanvas()
    memory = Mock(return_value=3 << 30)
    disk = Mock(return_value=Item(free=9 << 30))
    trim = Mock(return_value=0)
    process = Mock(returncode=0)
    process.poll.return_value = None
    launch = Mock(return_value=(process, Mock()))
    output = directory / 'large.exr'
    req = dict(mode='preview', key='large', source=str(source), output=str(output),
               settings=dict(camera_input='IMAGE', preview=False))

    def request(photo, mode, recipe=None, *, preview_limit=None):
        if preview_limit is None:
            return dict(key='small')
        return req if not recipe or not recipe.get('split') else dict(req, key='other')

    with ExitStack() as patches:
        def replace(module, **fields):
            patches.enter_context(patch.multiple(module, **fields))

        replace(engine, bpy=ui, sys=Item(platform='darwin'), _worker=None, _swap=None, _intent=None,
                _failure=None, _fresh=None, _unclaimed={}, _idle_canvas=canvas, _visible=lambda *, recover=False: photo)
        replace(engine.preview_view, capture_views=lambda _: views)
        replace(engine.focus_cache, follow=Mock())
        replace(resolution, bpy=ui, disk_usage=disk)
        replace(resolution.focus_memory, available=memory)
        replace(jobs, _start=launch, _active={}, _pending={}, _retiring=[],
                _export=None, redraw=Mock(), _wake_scheduler=Mock())
        replace(jobs.gallery_prefetch, running=lambda: False)
        replace(catalog, cache_dir=lambda: directory, source_file=lambda _: source,
                request=request, packed_decode=lambda *_: None, release_inactive_buffer=trim,
                apply_image=Mock(side_effect=AssertionError('premature promotion')))
        replace(film, _job=None, _mask_job=None, _pending={}, _dragging=set(), _result_image=lambda _: image,
                _exchange_budget=lambda: 0)
        replace(native_effects, effect_node=lambda _: developer)
        replace(viewport_tile, _stack=lambda _: (object(), image, 0., None), active=lambda: False, staged=lambda: False)
        replace(preview_guard, busy=lambda: False)
        replace(edited_preview, _settled=token, _signature=lambda _: token)

        def visit(now, *, can_start=True):
            engine._update(now, can_start)
            assert engine._intent is None
            catalog.apply_image.assert_not_called()

        # Only after genuine Fit dwell. A reclaimed buffer is not proof that
        # the operating system can already afford a whole compositor pass.
        trim.side_effect = [100 << 20, 0]
        visit(0.)
        visit(.45)
        trim.assert_not_called()
        visit(.51)
        assert trim.call_count == 1 and not launch.called
        visit(.6)
        assert trim.call_count == 1
        assert not resolution._enough_space(image.size, 6048)
        memory.return_value = 4 << 30
        assert canvas.choose(photo, views, 6048, None, .95, False, False) == (0, True)
        assert not canvas.space_blocked
        memory.return_value = 3 << 30
        trim.side_effect = None
        print('PASS bounded reclamation, normal idle threshold and independent recheck')

        for owner, key, value in (
                (engine.sys, 'platform', 'win32'), (wm, 'windows', [window, window]),
                (wm, 'blender_raw_keep_focus', True), (jobs, '_pending', {('P', 'preview'): 3.}),
                (jobs, '_export', object()), (jobs, '_active', {('P', 'preview'): object()}),
                (film, '_dragging', {1}), (film, '_pending', {1: 2}), (preview_guard, 'busy', lambda: True),
                (edited_preview, '_signature', lambda _: ()), (edited_preview, '_settled', None),
                (viewport_tile, 'active', lambda: True), (window, 'modal_operators', {'IMAGE_OT_view_pan': 1}),
                (jobs.gallery_prefetch, 'running', lambda: True), (resolution.focus_memory, 'available', lambda: 0),
                (resolution.focus_memory, 'available', lambda: 1400 << 20), (disk.return_value, 'free', 2 << 30)):
            canvas.reset()
            trim.reset_mock()
            with patch.object(owner, key, value):
                visit(1.)
                visit(2.)
                trim.assert_not_called()
                launch.assert_not_called()
        canvas.reset()
        visit(0.)
        visit(1., can_start=False)
        trim.assert_not_called()
        print('PASS pressure, disk, stale token, modal, busy, active jobs, export and Windows')

        for owner, key, value in (
                (photo, 'packed', True), (developer, 'auto_exposure', 'SMART'),
                (film, '_result_image', lambda _: None), (catalog, 'source_file', lambda _: source.with_suffix('.arw')),
                (catalog, 'packed_decode', lambda *_: image), (viewport_tile, '_stack', lambda _: None),
                (engine, '_unclaimed', {'skipped': 275 << 20}), (engine, '_failure', ('retry', 8.))):
            canvas.reset()
            visit(0.)
            with patch.object(owner, key, value):
                visit(1.)
                launch.assert_not_called()
        developer.split = True
        canvas.reset()
        visit(0.)
        visit(1.)
        launch.assert_not_called()
        developer.split = False
        print('PASS split calibration, RAW, packing, cooldown, unclaimed quota and unsupported stack')

        # Keep reporting reclaimable space without a real increase from
        # macOS. The fourth check must stop trimming and attempt only disk.
        canvas.reset()
        trim.reset_mock()
        trim.return_value = 100 << 20
        visit(0.)
        for index, now in enumerate((.51, .91, 1.31), 1):
            visit(now)
            visit(now + .25)
            assert trim.call_count == index and canvas.reclaims == index
            launch.assert_not_called()
        visit(1.71)
        assert trim.call_count == 3 and canvas.disk_attempted
        launch.assert_called_once()
        trim.return_value = 0

        # Switch away and immediately back while the disk worker still
        # owns a complete-looking file. Its late zero exit must not publish.
        work = engine._worker
        staged = Path(launch.call_args.args[0]['output'])
        staged.write_bytes(b'old')
        with patch.object(engine, '_selection', 5), patch.object(viewport_tile, 'clear'):
            engine.selecting(Item(uid='B', image=image))
            engine.selecting(photo)
            assert engine._selection == 7
        assert work.cancelled and engine._worker is work and not engine._fresh
        process.kill.assert_called_once()
        visit(1.75)
        launch.assert_called_once()
        process.poll.return_value = 0
        visit(1.8)
        assert not engine._worker and not engine._fresh and not engine._unclaimed
        assert not output.exists() and not staged.parent.exists()
        launch.assert_called_once()
        print('PASS three releases at most, A-B-A late exit discards private file and permits retry')

        for changed in (True, False):
            canvas.reset()
            launch.reset_mock()
            process.poll.return_value = None
            visit(0.)
            visit(1.)
            launch.assert_called_once()
            work = engine._worker
            params = launch.call_args.args[0]
            assert params['idle_original'] and 6048 * 4032 <= params['idle_jpeg_pixels'] <= 33_000_000
            assert params['settings'] == req['settings'] and 'idle_jpeg_pixels' not in req
            assert work.speculative and work.intent == (17, 'P', 'small', 0)
            stage = Path(params['output'])
            assert stage.parent.name.startswith('.refine-') and stage != output
            stage.write_bytes(b'complete')
            if changed:
                source.write_bytes(b'changed source during decoding')
            process.poll.return_value = 0
            visit(2.)
            visit(5.)
            assert engine._worker is None and not stage.parent.exists()
            launch.assert_called_once()
            if changed:
                assert not output.exists() and engine._fresh is None
        assert output.read_bytes() == b'complete' and engine._unclaimed == {output: 8}
        assert engine._fresh == (work.intent, output)
        engine.request_actual_pixels(photo)
        assert engine._fresh[0] == engine._intent and engine.wants_decode(photo.uid)
        print('PASS one background original, source replacement, no visible write and explicit zoom adoption')


with TemporaryDirectory() as tmp:
    check(Path(tmp).resolve())
