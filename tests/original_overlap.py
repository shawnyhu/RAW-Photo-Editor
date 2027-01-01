# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed extension's optional native Reader during a proxy Film pass.

Run Blender in background with --python-exit-code 1 -P tests/original_overlap.py.
Simulate the window and subprocess, but use the real scheduler, decode keys,
private staging, file stamps and publication checks.
"""

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview as preview, catalog, film_preview as film, jobs, native_effects,
    preview_guard, smart_preview, viewer_resolution as resolution, viewport_tile as tile,
)


class Item(Obj):
    def get(self, key, default=None):
        return getattr(self, key, default)


def check(folder):
    source = folder / 'test.dng'
    source.write_bytes(b'original')
    scene = Item(session_uid=71, compositor_effects=list(range(6)), blenderraw_photo_id='A',
                 render=Obj(resolution_x=1024, resolution_y=683), frame_current=1, frame_subframe=0.)
    image = Item(size=(1024, 683), has_data=True, packed_file=None,
                 photo_editor_preview_limit=1024, photo_editor_source_edge=3600)
    photo = Item(uid='A', status='Ready', image=image, scene=scene, filepath=str(source),
                 reader_camera_input='AUTO', packed=False, process_version=1)
    other = Item(uid='B', image=object())
    developer = Item(photo_uid='A', auto_exposure='AS_SHOT', white_balance='CAMERA', camera_input='AUTO',
                     look='NONE', profile_mode='NONE', node_tree=Obj(nodes={}), error='', recipe_dirty=False)
    window = Obj(scene=scene, workspace={'blender_raw_workspace': True}, modal_operators={})
    wm = Obj(windows=[window], blender_raw_keep_focus=False)
    # The initial Viewer is still fitting and Blender is compositing the proxy.
    app = Obj(background=False, is_job_running=lambda name: name == 'COMPOSITE')
    ui = Obj(app=app, context=Obj(window_manager=wm))
    library = Obj(active_index=0, photos=[photo, other], pack_cache_images=False)
    node = object()
    job = film.PreviewJob((1, 2), Mock(), Mock(), Obj(name=str(folder)), interactive=True)
    process = Mock(returncode=0)
    process.poll.return_value = None
    start = Mock(return_value=(process, Mock()))
    wake = Mock()
    memory, disk = Mock(return_value=8 << 30), Mock(return_value=Obj(free=8 << 30))
    canvas = resolution.IdleCanvas()

    with ExitStack() as patches:
        def replace(owner, **changes):
            patches.enter_context(patch.multiple(owner, **changes))

        replace(catalog, bpy=Obj(app=app, path=catalog.bpy.path), source_file=lambda _: source,
                cache_dir=lambda: folder, library=lambda _: library, lookup_photo=lambda *_: photo,
                apply_image=Mock(side_effect=AssertionError('a speculative read must not bind')))
        replace(preview, bpy=ui, _worker=None, _intent=None, _fresh=None, _swap=None, _failure=None,
                _selection=7, _idle_canvas=canvas)
        replace(preview, _unclaimed={})
        replace(preview_guard, bpy=ui, detail_revision=10, focus_revision=11)
        replace(preview.preview_view, capture_views=Mock(side_effect=AssertionError('premature Viewer read')))
        replace(preview.edited_preview, fitting=lambda _: True)
        replace(preview.focus_cache, clear_pinned=Mock())
        replace(resolution.focus_memory, available=memory)
        replace(resolution, disk_usage=disk)
        replace(native_effects, effect_node=lambda card: developer if card == 1 else None)
        replace(tile, _stack=lambda _: (node, image, 0., None), staged=lambda: False,
                active=lambda: False, clear=Mock())
        replace(film, bpy=ui, _job=job, _mask_job=None, _dragging=set(), _result_image=lambda _: None)
        replace(jobs, bpy=ui, _start=start, _wake_scheduler=wake, _export=None, _active={}, _pending={},
                _thumbnails={}, _retiring=[], _idle=False, redraw=Mock(), _poll_export=Mock())
        replace(jobs.gallery_prefetch, running=Mock(return_value=False), tick=Mock())
        replace(smart_preview, tick=Mock(return_value=False))

        def offer():
            assert job.original_hint is None
            preview.offer_original(job, scene, node, photo)
            return job.original_hint

        photo.decode_key = catalog.request(photo, 'preview')['key']
        req = catalog.request(photo, 'preview', preview_limit=0)
        destination = Path(req['output'])
        intent = (scene.session_uid, photo.uid, photo.decode_key, 0)
        for owner, attr, value in (
                (image, 'photo_editor_preview_limit', 0), (image, 'photo_editor_source_edge', 6000),
                (image, 'photo_editor_source_edge', 1600), (photo, 'packed', True),
                (photo, 'decode_key', 'stale'), (photo, 'status', 'Loading'),
                (scene, 'compositor_effects', [1]), (tile, '_stack', lambda _: None),
                (tile, '_stack', lambda _: (node, object())), (film, '_result_image', lambda _: image),
                (developer, 'recipe_dirty', True), (developer, 'auto_exposure', 'SMART'),
                (developer, 'white_balance', 'CUSTOM'), (developer, 'photo_uid', 'B'),
                (canvas, 'released', 'A'), (preview, '_swap', (1,)), (preview, '_worker', object()),
                (preview, '_intent', intent), (catalog, 'packed_decode', lambda *_: image)):
            with patch.object(owner, attr, value):
                assert not offer(), attr
        wake.assert_not_called()
        hint = offer()
        assert hint.intent == intent and hint.request == req
        wake.assert_called_once()
        job.original_hint = None
        print('PASS eligible direct proxy, size bounds, calibration, pressure release and cache keys')

        def reject(owner, attr, value):
            hint = offer()
            with patch.object(owner, attr, value):
                preview._read_original(job, hint.expires - .1)
            assert job.original_hint is None and preview._worker is None, attr
            start.assert_not_called()

        for case in (
                (preview_guard, 'detail_revision', 12), (preview_guard, 'focus_revision', 12),
                (preview, '_intent', intent), (preview, '_swap', (1,)), (job, 'switch_requested', True),
                (job, 'cancelled', True), (job, 'waiting_mask', (1,)), (film, '_mask_job', object()),
                (film, '_dragging', {1}), (tile, 'active', lambda: True), (tile, 'staged', lambda: True),
                (jobs, '_export', object()), (jobs, '_pending', {('A', 'developer'): 0}),
                (app, 'is_job_running', lambda _: True), (window, 'modal_operators', {'IMAGE_OT_view_pan': 1}),
                (wm, 'windows', [window, window]), (wm, 'blender_raw_keep_focus', True),
                (window, 'workspace', {}), (library, 'active_index', 1), (photo, 'decode_key', 'changed'),
                (canvas, 'released', 'A'), (resolution.focus_memory, 'available', lambda: 0),
                (resolution, 'disk_usage', lambda _: Obj(free=1))):
            reject(*case)
        hint = offer()
        preview._read_original(job, hint.expires + .01)
        for event in (preview.reset, lambda: (preview.selecting(other), preview.selecting(photo))):
            hint = offer()
            event()
            preview._read_original(job, hint.expires - .1)
        for path in (destination, job.done):
            hint = offer()
            path.touch()
            preview._read_original(job, hint.expires - .1)
            path.unlink()
        hint = offer()
        source.write_bytes(b'changed before launch')
        preview._read_original(job, hint.expires - .1)
        start.assert_not_called()
        assert preview._worker is None and preview._failure is None
        print('PASS edits, undo, A-B-A, modal, stale source, export, pressure and competing work')

        photo.decode_key = catalog.request(photo, 'preview')['key']
        hint = offer()
        destination = Path(hint.request['output'])
        jobs._active[('X', 'preview')] = process, None, {'mode': 'preview'}
        jobs.gallery_prefetch.running.return_value = True
        jobs.tick()
        jobs.gallery_prefetch.running.return_value = False
        smart_preview.tick.return_value = True
        jobs.tick()
        smart_preview.tick.return_value = False
        start.assert_not_called()
        assert job.original_hint is hint
        jobs.tick()
        jobs._active.clear()
        jobs.tick()
        start.assert_called_once()
        work = preview._worker
        request = start.call_args.args[0]
        assert job.original_hint is None and work.intent == hint.intent
        assert request['settings'] == hint.request['settings'] and request['idle_original']
        assert request['key'] == hint.request['key'] and 'idle_original' not in hint.request
        assert preview._intent is preview._fresh is canvas.prepared is canvas.prepared_view is None
        staging = Path(request['output'])
        assert staging == Path(work.staging.name) / 'preview.exr' and staging != destination
        staging.write_bytes(b'finished')
        process.poll.return_value = 0
        jobs.tick()
        assert not staging.parent.exists() and destination.read_bytes() == b'finished'
        assert preview._fresh == (hint.intent, destination) and preview._intent is None
        assert preview._worker is None and not offer()
        start.assert_called_once()
        print('PASS scheduler slots, single launch during composite, disk-only publication and fresh intent')

        assert preview._unclaimed == {destination: len(b'finished')}
        reader = Mock(bl_idname=preview.compositor.READER_TYPE, photo_uid='A')
        with patch.object(preview.scene_pipeline, 'upstream', return_value=[(None, reader, None)]):
            assert preview._refine(photo, 0, (), preview.time.monotonic(), prepare_only=True)
        assert not preview._unclaimed
        destination.unlink()
        for unused in ({'previous': 400 << 20}, dict.fromkeys(range(8), 1)):
            with patch.object(preview, '_unclaimed', unused):
                assert not offer()
        assert offer()
        jobs.tick()
        assert not preview._worker  # The mock decoder exited without a staged file.
        assert not preview._unclaimed
        assert offer()
        process.poll.return_value = None
        jobs.tick()
        staging = Path(preview._worker.staging.name)
        (staging / 'preview.exr').write_bytes(b'oversized')
        process.poll.return_value = 0
        with patch.object(preview, '_UNCLAIMED_LIMIT', 4):
            jobs.tick()
        assert not staging.exists() and not destination.exists() and not preview._unclaimed
        print('PASS both cache formats share a bounded unused read allowance')
        preview._fresh = None
        for action in ('export', 'switch', 'undo', 'replaced'):
            process.reset_mock()
            process.poll.return_value = None
            assert offer()
            jobs.tick()
            work = preview._worker
            (Path(work.staging.name) / 'preview.exr').write_bytes(b'partial')
            if action == 'export':
                with patch.object(jobs, '_export', object()):
                    jobs.tick()
            elif action == 'switch':
                preview.selecting(other)
                preview.selecting(photo)
            elif action == 'undo':
                preview.reset()
            else:
                source.write_bytes(b'replaced during decode')
            if action != 'replaced':
                process.kill.assert_called_once()
                assert work.cancelled and preview._worker is work
            process.poll.return_value = 0
            jobs.tick()
            assert not destination.exists() and not Path(work.staging.name).exists()
            assert preview._fresh is preview._worker is preview._failure is None, action
        print('PASS export, A-B-A, undo and replacement while decoding never publish stale data')

        # An explicit zoom can adopt a background request while the subprocess
        # is still running. Only a failed foreground retry needs a cooldown.
        process.poll.return_value = None
        photo.decode_key = catalog.request(photo, 'preview')['key']
        req = catalog.request(photo, 'preview', preview_limit=0)
        destination = Path(req['output'])
        intent = (scene.session_uid, photo.uid, photo.decode_key, 0)
        assert offer()
        jobs.tick()
        work = preview._worker
        assert work and work.intent == intent
        preview.request_actual_pixels(photo)
        assert preview.wants_decode(photo.uid)
        process.poll.return_value = process.returncode = 1
        with patch.object(jobs, '_worker_error', return_value='forced read failure'):
            preview.tick(True)
            assert preview._worker is None and not Path(work.staging.name).exists()
            assert not destination.exists() and preview._fresh is None
            assert preview.wants_decode(photo.uid), preview._failure
            assert preview._failure is None
            start.reset_mock()
            with (patch.object(preview_guard, 'busy', return_value=False),
                  patch.object(preview, '_visible', return_value=photo),
                  patch.object(preview.preview_view, 'capture_views', return_value=[Obj(zoom=3.52)]),
                  patch.object(preview.scene_pipeline, 'upstream', return_value=[(None, reader, None)]),
                  patch.object(tile, 'prepare')):
                preview.tick(True)
                start.assert_called_once()
                assert not preview._worker.speculative and preview._worker.intent == intent
                assert not start.call_args.args[0].get('idle_original')
                preview.tick(True)
                assert preview._worker is None and preview._failure[0] == intent
                preview.tick(True)
                start.assert_called_once()
            assert not preview.wants_decode(photo.uid)
        print('PASS explicit 1:1 gets a normal retry after optional read failure')


with TemporaryDirectory() as tmp:
    check(Path(tmp).resolve())
