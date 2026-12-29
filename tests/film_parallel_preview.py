# SPDX-License-Identifier: GPL-3.0-or-later
"""Test the interactive scheduler with two real processes and a portrait.

blender -b --offline-mode --python-exit-code 1 -P tests/film_parallel_preview.py -- --installed --real-film
"""
from importlib import import_module
import json
from pathlib import Path
import runpy
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='photo_helpers')
native = helpers['native_effects']
preview = import_module(native.__package__ + '.film_preview')
tiles = import_module(native.__package__ + '.viewport_tile')


def stack(folder):
    fixture = Path(__file__).with_name('fixtures') / 'astronaut.png'
    rgb = oiio.ImageBuf(str(fixture)).get_pixels(oiio.FLOAT)
    pixels = np.ones((*rgb.shape[:2], 4), np.float32)
    pixels[..., :3] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    bpy.context.scene.blender_raw.owner = True
    photo, scene = helpers['make_photo'](folder, 'portrait', pixels)
    bpy.context.window.scene = scene
    photo.image['photo_editor_decode_cache'] = Path(photo.filepath).stem
    developer = native.effect_node(scene.compositor_effects[1])
    helpers['compositor'].apply_developer_image(developer, photo, photo.image)
    assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
    mask, _, film, _ = [native.effect_node(e) for e in scene.compositor_effects[2:]]
    film.live_preview = True
    assert tiles.direct_input(scene, film) and preview.film_bake.direct_raw_image(scene, mask)
    return scene, film, mask


def schedule(scene, film, mask):
    preview._stop()
    preview.resolution_changed(scene)
    preview._tick()
    assert preview._job.key == preview._key(film)
    assert preview._mask_job.key == preview._key(mask)
    assert preview.busy() and not preview._pending
    assert all(preview.preview_status(n)[0] == 'PROCESSING' for n in (mask, film))
    return preview._job, preview._mask_job


def guards(scene, film, mask):
    # Adding the workflow keeps Developer active. An unopened, bypassed
    # Retouch card must not delay the first frame or a later zoom.
    with patch.object(preview, '_start', side_effect=AssertionError('Unexpected worker')):
        film.live_preview = False
        for _ in range(2):
            preview.resolution_changed(scene)
            preview._tick()
            assert not preview.busy() and preview.preview_status(mask) == ('IDLE', preview._DEFERRED)
        key = preview._key(mask)
        signature, _ = preview._signature(mask, scene)
        preview._pending[key] = 0.
        preview._seen[key] = signature
        preview._tick()
        assert not preview.busy() and key not in preview._seen
        with patch.object(preview, '_signature', return_value=(signature, True)):
            preview._tick()
            assert not preview.busy() and mask.status == preview._WAITING_RAW
        preview._tick()
        assert not preview.busy() and mask.status == preview._DEFERRED
        mask.selection = 'FACE'
        assert not preview._defer_mask(scene, mask, ())
        mask.selection = 'AUTO'
        mask.smoothing = 3.
        assert not preview._defer_mask(scene, mask, ())
        mask.smoothing = 0.
        mask.mask_edits = '[{}]'
        assert not preview._defer_mask(scene, mask, ())
        mask.mask_edits = ''
        assert preview._defer_mask(scene, mask, ())
        output = mask.id_data.nodes['Effect Output'].inputs['Image']
        mask.id_data.links.new(mask.outputs['Skin Mask'], output)
        assert not preview._defer_mask(scene, mask, ())
        mask.id_data.links.new(mask.outputs['Image'], output)
        scene.compositor_effects.active = scene.compositor_effects[2]
        assert not preview._defer_mask(scene, mask, ())
        film.live_preview = True
    print('PASS inactive zero-strength Retouch stays idle until selected, adjusted or edited', flush=True)
    active = preview._active_nodes()
    for key, (owner, node, parents) in active.items():
        preview._seen[key] = preview._signature(node, owner, parents)[0]
        preview._pending[key] = 0.
    assert preview._parallel_pair(active, 1.) == (preview._key(film), preview._key(mask))
    with patch.object(preview.jobs, 'export_running', return_value=True):
        assert not preview._parallel_pair(active, 1.)
    with patch.object(preview, '_PARALLEL_PIXELS', 512 * 512 - 1):
        assert not preview._parallel_pair(active, 1.)
    mask.smoothing = 10.
    assert not preview._parallel_pair(active, 1.)
    mask.smoothing = 0.
    preview._pending[preview._key(film)] = 2.
    assert not preview._parallel_pair(active, 1.)
    preview._pending[preview._key(film)] = 0.
    out = mask.id_data.nodes['Effect Output'].inputs['Image']
    mask.id_data.links.new(mask.outputs['Skin Mask'], out)
    assert not preview._parallel_pair(active, 1.)
    mask.id_data.links.new(mask.outputs['Image'], out)
    print('PASS parallel preview excludes large inputs, busy edits, export and mask consumers', flush=True)


def single_edit_policy():
    focus_memory = import_module(native.__package__ + ".focus_memory")
    preview_view = import_module(native.__package__ + ".preview_view")
    render = SimpleNamespace(resolution_x=2304, resolution_y=1536)
    scene = SimpleNamespace(render=render)
    fit = SimpleNamespace(detail_visible=True, zoom=.3)
    info = SimpleNamespace(vulkan_device='')
    with (patch.object(preview.spektrafilm_engine, 'backend_info', return_value=info),
          patch.object(preview_view, 'capture_views', return_value=[fit]),
          patch.object(focus_memory, 'available', return_value=6 << 30) as ram,
          patch.object(tiles, 'direct_input', return_value=True)):
        for device in ('', 'GeForce RTX'):
            info.vulkan_device = device
            render.resolution_x = 2304
            assert not preview._large_look(scene, None)
            render.resolution_x = 8192
            assert preview._large_look(scene, None)
            with patch.object(preview, '_job', object()):
                assert not preview._large_look(scene, None)
        info.vulkan_device = 'llvmpipe (LLVM 21.1.8, 256 bits)'
        ram.return_value = 512 << 20
        assert not preview._large_look(scene, None)
        render.resolution_x = 2304
        with patch.object(preview, '_job', object()):
            assert preview._large_look(scene, None)
            fit.zoom = 1.
            assert not preview._large_look(scene, None)
    print('PASS single-edit drafts respect renderer, memory, zoom and in-flight hardware work', flush=True)


def lifecycle(scene, film, mask):
    def fake(key, owner, node):
        process = Mock()
        process.poll.return_value = None
        process.kill.side_effect = lambda: setattr(process.poll, 'return_value', -1)
        job = preview.PreviewJob(key, process, Mock(), TemporaryDirectory(), preview._seen[key],
                                 interactive=node == film)
        if job.interactive:
            preview._session = Mock(last=monotonic(), process=process)
        return job

    with patch.object(preview, '_start', side_effect=fake) as start:
        scan, detection = schedule(scene, film, mask)
        preview._tick()
        assert start.call_count == 2
        with patch.object(preview, '_active_nodes', return_value={}):
            preview._tick()
        assert not preview.busy() and scan.cancelled and detection.cancelled
        assert all(not Path(j.snapshot_dir.name).exists() for j in (scan, detection))
        scan, detection = schedule(scene, film, mask)
        # The old process might publish its last result as kill is sent.
        # Never give its worker slot to a newer recipe before it exits.
        scan.process.kill.side_effect = lambda: scan.done.write_text('{}', encoding='utf-8')
        preview._seen[scan.key] = ('superseded', True)
        preview._quick.add(scan.key)
        active = {scan.key: (scene, film, ())}
        assert preview._poll_job(scan, active, monotonic()) is scan
        assert scan.cancelled and scan.done.is_file()
        scan.process.kill.assert_called_once()
        scan.process.poll.return_value = -1
        assert preview._poll_job(scan, active, monotonic()) is None
        assert not scan.done.exists()
        preview._job = None
        preview._stop()
        assert detection.cancelled
        scan, detection = schedule(scene, film, mask)
        with patch.object(preview.jobs, 'export_running', return_value=True):
            preview._tick()
            assert detection.cancelled and not scan.cancelled
            preview._tick()
            assert preview._key(mask) in preview._pending
        scan, detection = schedule(scene, film, mask)
        film.live_preview = False
        preview._tick()
        assert scan.cancelled and preview._job is detection and not preview._mask_job
        preview._stop()
        assert detection.cancelled and not preview.busy()
        film.live_preview = True
        scan, detection = schedule(scene, film, mask)
        preview._before_history_change()
        assert scan.cancelled and detection.cancelled and not preview.busy()
        scan, detection = schedule(scene, film, mask)
        detection.process.poll.return_value = detection.process.returncode = 1
        with patch.object(preview.jobs, '_worker_error', return_value='test failure'):
            preview._tick()
        assert preview.preview_status(mask) == ('ERROR', 'Error · test failure')
        assert preview._job is scan and not preview._mask_job
        preview._stop()
        with (patch.object(tiles, 'awaiting_first', return_value=True) as waiting,
              patch.object(tiles, 'active', return_value=True) as active):
            preview.resolution_changed(scene)
            preview._tick()
            scan = preview._job
            assert scan.key == preview._key(film) and not preview._mask_job
            assert preview.preview_status(mask)[0] == 'QUEUED'
            waiting.return_value = False
            preview._tick()
            assert preview._job is scan and preview._mask_job.key == preview._key(mask)
            preview._stop()
            # A lost tile leaves the mask eligible for the ordinary queue.
            waiting.return_value = True
            preview.resolution_changed(scene)
            preview._tick()
            waiting.return_value = active.return_value = False
            preview._tick()
            assert not preview._job.waiting_mask and not preview._mask_job
            preview._job.done.write_text('{"error":"test failure"}', encoding='utf-8')
            preview._tick()
            assert preview._job.key == preview._key(mask) and not preview._mask_job
            preview._stop()
            # A new recipe must not inherit the permission to overlap.
            waiting.return_value = active.return_value = True
            preview.resolution_changed(scene)
            preview._tick()
            mask.smoothing = 7.
            waiting.return_value = False
            preview._tick()
            assert not preview._job.waiting_mask and not preview._mask_job
            preview._stop()
            mask.smoothing = 0.
        print('PASS detail before detection, lost tile and invalidated pair', flush=True)
    print('PASS single launch, independent failure, switch, pause, undo, export and shutdown', flush=True)


def mask_reuse(scene, film, mask):
    """Use a verified detector result for Film's capture and rerun on any mismatch."""
    bake = preview.film_bake
    detector = import_module(native.__package__ + '.portrait_mask')
    preview._stop()
    key = preview._key(mask)
    preview._seen[key] = preview._signature(mask, scene)[0]
    preview._seen[preview._key(film)] = preview._signature(film, scene)[0]
    detection = preview._start(key, scene, mask)
    try:
        detection.process.wait(timeout=90)
        preview._complete(detection, {key: (scene, mask, ())})
    finally:
        detection.cleanup()
    mask.smoothing = 15.
    assert preview._mask_hints, (detection.mask_source, preview._seen[key], mask.status)
    assert bake._native_stack(scene)
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        key = preview._key(film)
        with (patch.object(preview, '_session', Mock(captured=None, last=monotonic(), folder=folder)) as worker,
              patch.object(preview.film_session, 'publish') as publish):
            worker.process.poll.return_value = None
            preview._interactive(key, scene, film, SimpleNamespace(name=tmp), None, 'new-input', False)
        req = json.loads(json.dumps(publish.call_args.args[1]))
        hints = req['mask_hints']
        image = preview._result_image(mask)
        digest = image['photo_editor_decode_cache']
        source, filename = hints[digest]
        assert image['retouch_faces'] == 1
        assert source == bake.mask_source(scene, mask)
        assert Path(filename).is_file()

        def capture(name):
            path = folder / (name + '.exr')
            start = monotonic()
            preview.film_session._capture(req, path, lambda _: import_module(native.__package__))
            print(f'Film input {name}: {monotonic() - start:.3f}s', flush=True)
            return oiio.ImageBuf(str(path)).get_pixels(oiio.FLOAT)

        with patch.object(detector, 'process', side_effect=AssertionError('Duplicate detection')):
            actual = capture('cached')
        source[1] += 1.
        # Compare both full compositor paths with identical detector bytes.
        # Independent model runs can vary slightly in floating point.
        def same_mask(source, output, **options):
            copyfile(filename, output)

        with patch.object(detector, 'process', side_effect=same_mask) as process:
            baseline = capture('same-mask')
            process.assert_called_once()
        np.testing.assert_array_equal(actual.view(np.uint32), baseline.view(np.uint32))
        with patch.object(detector, 'process', wraps=detector.process) as process:
            reference = capture('fallback')
            process.assert_called_once()
        print('Independent detector max abs:', np.abs(reference - actual).max(), flush=True)
        np.testing.assert_allclose(actual, reference, atol=1e-6, rtol=0)
        source[1] -= 1.
        path = folder / 'reuse.exr'
        assert bake._reuse_mask(scene, mask, hints, path)
        assert path.read_bytes() == Path(filename).read_bytes()
        mask.mask_edits = '{"faces":[],"weights":[],"rest":0.65,"strokes":[]}'
        assert not bake._reuse_mask(scene, mask, hints, path)
        mask.mask_edits = ''
        developer = native.effect_node(scene.compositor_effects[1])
        exposure = developer.exposure
        developer.exposure += .5
        assert not bake._reuse_mask(scene, mask, hints, path)
        developer.exposure = exposure
        source[2][-1] += 1
        assert not bake._reuse_mask(scene, mask, hints, path)
        source[2][-1] -= 1
        scene.compositor_effects[2].enable_for_render = False
        assert not bake._reuse_mask(scene, mask, hints, path)
        scene.compositor_effects[2].enable_for_render = True
        probe = folder / (digest + '.exr')
        # Give the test a private file so a bad hash never damages a real digest cache.
        original = image.filepath
        try:
            image.filepath = hints[digest][1] = str(probe)
            assert not bake._reuse_mask(scene, mask, hints, path)
            probe.write_bytes(b'broken mask')
            assert not bake._reuse_mask(scene, mask, hints, path) and not path.exists()
        finally:
            image.filepath = original
            hints[digest][1] = filename
        assert bake._reuse_mask(scene, mask, hints, path)
        image.pack()
        assert not bake._reuse_mask(scene, mask, hints, path)
        bake.direct_raw_image(scene, mask)[0].pack()
        assert not bake.mask_source(scene, mask)
        preview._before_history_change()
        assert not preview._mask_hints
        # Reload the exact request through the same snapshot entry point as a child.
        request = json.loads(json.dumps(publish.call_args.args[1]))
        loader = import_module(native.__package__ + '.worker')._load_snapshot
        with patch.object(detector, 'process', side_effect=AssertionError('Snapshot repeated detection')):
            preview.film_session._capture(request, path, loader)
        snapshot = oiio.ImageBuf(str(path)).get_pixels(oiio.FLOAT)
        np.testing.assert_array_equal(snapshot.view(np.uint32), actual.view(np.uint32))
    print('PASS verified portrait reuse, bit-exact Film input, EV, file, graph, corruption and undo guards', flush=True)


def render(scene, film, mask):
    with (patch.object(preview, '_start', wraps=preview._start) as start,
          patch.object(preview, '_snapshot', side_effect=AssertionError('Unexpected snapshot'))):
        scan, detection = schedule(scene, film, mask)
        assert scan.interactive and not detection.interactive and scan.process.pid != detection.process.pid
        deadline = monotonic() + 180
        while preview.busy():
            assert monotonic() < deadline
            sleep(.04)
            preview._tick()
        for node in (mask, film):
            assert preview.preview_status(node)[0] == 'READY', node.status
            assert tuple(preview._result_image(node).size) == (512, 512)
        assert preview._result_image(mask)['retouch_faces'] == 1
        preview._tick()
        assert start.call_count == 2 and not preview.busy()
        session = preview._session
        preview._before_history_change()
        assert session is preview._session and preview._recent_results
        assert all(not Path(j.snapshot_dir.name).exists() for j in (scan, detection))
        film.live_preview = False
        scene.compositor_effects.active = scene.compositor_effects[1]
        developer = native.effect_node(scene.compositor_effects.active)
        original = developer.exposure
        developer.exposure = original + .5
        preview._tick()
        assert mask.status == preview._DEFERRED and not preview._result_image(mask)
        assert not preview.busy()
        developer.exposure = original
        scene.compositor_effects.active = scene.compositor_effects[2]
        preview._tick()
        assert preview._result_image(mask)['retouch_faces'] == 1 and start.call_count == 2
    print('PASS real Film and skin detection, two isolated workers, two cached results', flush=True)


# Exercise the same foreground code with timer callbacks driven by this
# script. Blender's background flag normally disables the interactive worker.
context = SimpleNamespace(app=SimpleNamespace(background=False, version=bpy.app.version, timers=bpy.app.timers,
                                             is_job_running=bpy.app.is_job_running),
                          data=bpy.data, path=bpy.path, context=bpy.context, types=bpy.types)
with TemporaryDirectory() as folder, patch.object(preview, 'bpy', context):
    try:
        single_edit_policy()
        nodes = stack(Path(folder))
        guards(*nodes)
        lifecycle(*nodes)
        if '--real-film' in sys.argv:
            render(*nodes)
        if '--real-film' in sys.argv or '--mask-reuse' in sys.argv:
            mask_reuse(*nodes)
    finally:
        preview._stop()
