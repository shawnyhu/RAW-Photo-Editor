# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the real asynchronous portrait workers and mask cache in Blender 5.3.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/retouch_preview.py
Installed copy: omit --factory-startup and append -- --installed.
"""
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import runpy
import time

import bpy
import numpy as np
import OpenImageIO as oiio

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='photo_helpers')
catalog, compositor, native_effects = (helpers[key] for key in ('catalog', 'compositor', 'native_effects'))
preview = import_module(native_effects.__package__ + '.film_preview')
retouch = import_module(native_effects.__package__ + '.retouch_node')
masks = import_module(native_effects.__package__ + '.retouch_mask')


def status(node, phase, text=''):
    def state():
        return preview._pending.copy(), preview._seen.copy(), preview._job, node.status

    before = state()
    actual = compositor._preview_status(node)
    assert state() == before, 'Reading preview status changed the scheduler'
    assert actual and actual[0] == phase and text in actual[1], (phase, text, actual)


def settle(node, *, cached=False):
    deadline = time.monotonic() + 90
    preview._tick()
    if not cached:
        assert node.node_tree.nodes[retouch.CACHE_NODE].image is None
        status(node, 'QUEUED')
    processing = False
    while time.monotonic() < deadline:
        if preview._job and not processing:
            status(node, 'PROCESSING')
            processing = True
        if not preview._pending and not preview._job:
            assert node.status == 'Ready', node.status
            assert processing == (not cached)
            image = node.node_tree.nodes[retouch.CACHE_NODE].image
            assert image and image.colorspace_settings.name == 'Non-Color'
            return image
        time.sleep(.05)
        preview._tick()
    raise TimeoutError(node.status)


def run(folder, starts):
    fixture = Path(__file__).with_name('fixtures') / 'astronaut.png'
    rgb = oiio.ImageBuf(str(fixture)).get_pixels(oiio.FLOAT)
    rgba = np.ones((*rgb.shape[:2], 4), np.float32)
    rgba[..., :3] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    bpy.context.scene.blender_raw.owner = True
    photo, scene = helpers['make_photo'](folder, 'portrait', rgba)
    bpy.context.window.scene = scene
    photo.image['photo_editor_decode_cache'] = Path(photo.filepath).stem
    developer = native_effects.effect_node(scene.compositor_effects['Raw Developer'])
    compositor.apply_developer_image(developer, photo, photo.image)

    # A native adjustment requires a Blender snapshot of the actual graph.
    exposure = native_effects.create_effect(scene, 'CompositorNodeExposure')
    node = native_effects.effect_node(native_effects.create_effect(scene, retouch.TYPE))
    cache = node.node_tree.nodes[retouch.CACHE_NODE]
    portrait = settle(node)
    status(node, 'READY', '1 face')
    assert starts.call_count == 1 and starts.call_args.kwargs['blender']
    assert portrait['retouch_faces'] == 1 and portrait['retouch_skin'] == 1
    assert .15 < portrait['retouch_scale'] < .27
    assert tuple(portrait.size) == (512, 512)

    # Both automatic areas come from one inference, independent of strength
    # and user mask. Forget timer state to also exercise the saved cache stamp.
    node.selection = 'FACE'
    node.smoothing, node.whitening = 32., 25.
    node.inputs['Mask'].default_value = .4
    assert settle(node, cached=True) == portrait and starts.call_count == 1
    # A downstream consumer sees a different mask, but the detector retains its raw cache.
    levels = helpers['levels_node']
    consumer = native_effects.effect_node(native_effects.create_effect(scene, levels.TYPE))
    before = preview._signature(consumer, scene, inputs_only=True)
    edits = masks.new(retouch.people(portrait))
    assert len(edits['weights']) == 1
    edits['weights'][0] = .35
    retouch.set_edits(node, masks.encode(edits))
    assert preview._signature(consumer, scene, inputs_only=True) != before
    assert retouch.edited_image(node) and retouch.edited_image(node) != portrait
    preview._stop()
    assert settle(node, cached=True) == portrait and starts.call_count == 1
    status(node, 'READY', '1 face')
    print('PASS snapshot portrait, face metadata, control changes and cache reuse', flush=True)

    # Changing the input must immediately unbind the old map. An almost black
    # exposure makes a stale map or a worker reading the original easy to spot.
    native_effects.effect_node(exposure).inputs['Exposure'].default_value = -12
    dark = settle(node)
    status(node, 'READY', 'No skin')
    assert starts.call_count == 2 and starts.call_args.kwargs['blender']
    assert dark['retouch_faces'] == 0 and dark['retouch_skin'] == 0

    # Muting cancels the queued replacement. Disconnecting also keeps it idle.
    exposure.enable_for_preview = False
    preview._tick()
    assert cache.image is None
    status(node, 'QUEUED')
    node.mute = True
    preview._tick()
    status(node, 'IDLE')
    assert not preview._pending and not preview._job
    node.mute = False
    inlet = node.inputs['Image']
    source = inlet.links[0].from_socket
    node.id_data.links.remove(inlet.links[0])
    preview._tick()
    status(node, 'IDLE')
    assert not preview._pending and not preview._job
    node.id_data.links.new(source, inlet)

    # Exercise the failed-worker completion path, then recover with a real job.
    preview._tick()
    status(node, 'QUEUED')
    preview._pending[preview._key(node)] = 0.  # Skip the debounce for this fake.
    failed = Mock(returncode=1)
    failed.poll.return_value = 1
    with patch.object(preview.jobs, '_start', return_value=(failed, Mock())), patch.object(
            preview.jobs, '_worker_error', return_value='Portrait model unavailable'):
        preview._tick()
        preview._tick()
    status(node, 'ERROR', 'Portrait model unavailable')
    assert cache.image is None and not preview._pending and not preview._job

    # Bypassing the native adjustment restores the direct developed-EXR path.
    developer.exposure = .5
    restored = settle(node)
    status(node, 'READY', '1 face')
    assert starts.call_count == 3 and not starts.call_args.kwargs['blender']
    request = starts.call_args.args[0]
    assert request['mode'] == 'retouch_raw_preview' and request['exposure'] == .5
    assert restored['retouch_faces'] == 1 and restored['retouch_skin'] == 1
    edited = retouch.edited_image(node)
    assert edited and edited != restored
    mask = oiio.ImageBuf(edited.filepath).get_pixels(oiio.FLOAT)
    np.testing.assert_allclose(mask[120, 249, 0], .35, atol=.005)
    retouch.set_edits(node, '')
    assert settle(node, cached=True) == restored and starts.call_count == 3
    assert not retouch.edited_image(node)
    print('PASS manual edits invalidate consumers, survive redetection and reuse the detector', flush=True)
    node.selection = 'COLOR'
    developer.exposure = 1.
    preview._tick()
    status(node, 'IDLE')
    assert not preview._pending and not preview._job and starts.call_count == 3
    print('PASS stale mask removal, idle states, worker error, direct RAW recovery and Color Range', flush=True)

    # Stop a real Blender snapshot worker, as on opening a different file.
    # The process must exit before its open log and intermediate images can be
    # deleted on Windows. The test does not depend on the worker's render speed.
    exposure.enable_for_preview = True
    node.selection = 'FACE'
    preview._tick()
    status(node, 'QUEUED')
    preview._pending[preview._key(node)] = 0.
    preview._tick()
    job = preview._job
    assert job and starts.call_args.kwargs['blender']
    preview._stop()
    assert job.cancelled and job.process.poll() is not None
    assert not Path(job.worker_dir.name).exists() and not Path(job.snapshot_dir.name).exists()
    print('PASS cancelled Blender preview releases both worker and snapshot directories', flush=True)


with TemporaryDirectory(prefix='photo-retouch-preview-') as temporary:
    directory = Path(temporary)
    with patch.object(catalog, 'cache_dir', return_value=directory), patch.object(
            preview.jobs, '_start', wraps=preview.jobs._start) as starts:
        try:
            run(directory, starts)
        finally:
            preview._stop()
print('RETOUCH_PREVIEW_PASS', flush=True)
