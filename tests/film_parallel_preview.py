# SPDX-License-Identifier: GPL-3.0-or-later
"""Test the interactive scheduler with two real processes and a portrait.

blender -b --offline-mode --python-exit-code 1 -P tests/film_parallel_preview.py -- --installed --real-film
"""
from importlib import import_module
from pathlib import Path
import runpy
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
    finally:
        preview._stop()
