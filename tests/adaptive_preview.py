# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender 5.3 -b --offline-mode --python-exit-code 1 -P tests/adaptive_preview.py -- --installed"""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

if '--installed' in sys.argv:
    from bl_ext.user_default import raw_photo_editor as addon
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import blender_raw as addon
    addon.register()

engine = addon.adaptive_preview
catalog, compositor, jobs = addon.catalog, addon.compositor, addon.jobs
film = addon.film_preview
from importlib import import_module
worker = import_module('.worker', addon.__name__)


def policy():
    software = compositor._software_renderer
    assert software('D3D12 (Microsoft Basic Render Driver)') and software('Microsoft Basic Render Driver')
    assert software('llvmpipe (LLVM 21.1.8)') and software('SwiftShader') and software('softpipe')
    assert not any(software(device) for device in (
        'D3D12 (AMD Radeon Graphics)', 'D3D12 (Intel(R) UHD Graphics)', 'NVIDIA RTX', 'Apple M3', ''))
    # Auto-selected CPU should be restored on a hardware display, but a
    # user-selected CPU must stay that way. Do not alter the export policy.
    scene = bpy.context.scene
    original = scene.render.compositor_device
    try:
        assert not compositor._software_display()  # background process
        scene.render.compositor_device = 'GPU'
        with patch.object(compositor, '_software_display', return_value=True):
            compositor._fit_compositor_device(scene)
            assert scene.render.compositor_device == 'CPU' and scene.get(compositor._AUTO_CPU_TAG)
        compositor._fit_compositor_device(scene)
        assert scene.render.compositor_device == 'GPU' and not scene.get(compositor._AUTO_CPU_TAG)
        scene.render.compositor_device = 'CPU'
        with patch.object(compositor, '_software_display', return_value=True):
            compositor._fit_compositor_device(scene)
        compositor._fit_compositor_device(scene)
        assert scene.render.compositor_device == 'CPU' and not scene.get(compositor._AUTO_CPU_TAG)
    finally:
        scene.render.compositor_device = original
    print('PASS software D3D12 adapter, hardware and user compositor selection')
    choose = engine.target_limit
    assert choose(1024, 7008, .8) is None
    assert choose(1024, 7008, 1.1) == 1600
    assert choose(1600, 7008, .97) == 2560
    assert choose(2560, 7008, .97 * 1600 / 2560) is None
    assert choose(2560, 7008, .45) == 1600
    assert choose(3840, 7008, 1.8) == 0
    assert choose(7008, 7008, 2.) is None
    assert choose(7008, 7008, .2) == 1600
    assert choose(700, 700, 1.5) is None
    # A long zoom sequence must settle after each swap, even at tier boundaries.
    for edge in (731, 1024, 1599, 1600, 3600, 7008, 9664):
        for current in (*engine._EDGES, edge):
            if current > edge:
                continue
            for demand in range(80, 14000, 43):
                target = choose(current, edge, demand / current)
                if target is not None:
                    resized = target or edge
                    assert resized <= edge and resized != current
                    assert choose(resized, edge, demand / resized) is None, (edge, demand, current, target)
    print('PASS adaptive thresholds, hysteresis and source cap')


def scheduling():
    engine.reset()
    scene = SimpleNamespace(session_uid=12)
    photo = SimpleNamespace(uid='a', scene=scene, decode_key='original', image=SimpleNamespace(size=(1600, 1000)))
    views = [SimpleNamespace(zoom=1.17)]
    with (patch.object(engine, '_visible', return_value=photo),
          patch.object(engine, '_modal', return_value=False) as modal,
          patch.object(engine.preview_view, 'capture_views', return_value=views),
          patch.object(engine, 'source_edge', return_value=6000),
          patch.object(engine, 'bound_limit', return_value=1600),
          patch.object(engine, '_refine') as refine,
          patch.object(engine.preview_guard, 'busy', return_value=False) as busy):
        engine._update(0., True)
        views[0].zoom = 2.
        engine._update(.12, True)
        engine._update(.22, True)
        engine._update(.42, False)
        busy.return_value = True
        engine._update(.5, True)
        busy.return_value = False
        modal.return_value = True
        engine._update(.6, True)
        modal.return_value = False
        engine._update(.7, True)
        photo.uid = 'b'
        engine._update(.97, True)
        refine.assert_not_called()
        engine._update(1.14, True)
        refine.assert_called_once_with(photo, 3840, views, 1.14)
        refine.reset_mock()
        views[0].zoom = .38
        engine._update(2., True)
        engine._update(3.72, True)
        refine.assert_not_called()
        engine._update(3.85, True)
        refine.assert_called_once_with(photo, 1024, views, 3.85)
    engine.reset()
    print('PASS coalescing, active photo priority, busy and modal deferral, delayed downshift')


def decodes(directory):
    path = directory / 'sample.jpg'
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), oiio.ImageSpec(420, 280, 3, oiio.UINT8))
        assert writer.write_image(np.full((280, 420, 3), (220, 190, 61), dtype=np.uint8))
    photo, _ = catalog.add_photo(bpy.context, path)
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    node = addon.native_effects.effect_node(scene.compositor_effects[1])
    node.white_balance = 'CUSTOM'
    node.temperature = 7400
    # A disabled card with an offline look must not gate the visible stack.
    disabled = addon.native_effects.create_effect(scene, compositor.DEVELOPER_TYPE, photo=photo)
    disabled.enable_for_preview = False
    unused = addon.native_effects.effect_node(disabled)
    unused.image_look = 'LUT'
    unused.lut_path = str(directory / 'missing.cube')
    full = catalog.request(photo, 'full')
    assert catalog.request(photo, 'preview', preview_limit=0)['key'] == full['key']
    for limit in (192, 288, 0):
        requests = [catalog.request(photo, 'preview', n, preview_limit=limit) for n in (None, node)]
        assert requests[0]['key'] != requests[1]['key']
        assert (requests[0]['key'] == full['key']) == (limit == 0)
        worker.process_image(requests[0])
        # A missing variant must leave the Reader and its previous WB untouched.
        previous = photo.decode_key
        with patch.object(jobs, '_start', side_effect=OSError('no decoder')):
            try:
                engine._refine(photo, limit, (), 0.)
            except OSError:
                pass
            else:
                raise AssertionError('Missing variant was accepted')
        assert photo.decode_key == previous
        worker.process_image(requests[1])
        with patch.object(jobs, '_start', side_effect=AssertionError('redundant decode')):
            engine._refine(photo, limit, (), 1.)
        group = node.node_tree.nodes
        assert group['As Shot RAW'].image == photo.image
        assert photo.decode_key == requests[0]['key']
        assert group['Developed RAW'].image['photo_editor_decode_cache'] == requests[1]['key']
        assert max(group['Developed RAW'].image.size) == max(photo.image.size) == (limit or 420)
        # Blender resolves a previously bound EXR under /private/var on
        # macOS and may expand an 8.3 path on Windows. Verify file identity
        # separately while checking every decoder setting and the exact key.
        current = catalog.request(photo, 'full')
        assert Path(current['output']).resolve() == Path(full['output']).resolve()
        assert dict(current, output=full['output']) == full, (current, full)
    with patch.object(engine.scene_pipeline, 'upstream', return_value=()), patch.object(jobs, '_start') as start:
        assert engine._refine(photo, 192, (), 0.) is False
        start.assert_not_called()
    assert photo.decode_key == full['key']
    engine.reset()
    print('PASS hidden offline LUT and held upstream branch')
    print('PASS Reader and custom WB staged together, full export request invariant')


def dng_cache(directory):
    import gzip
    path = directory / 'chart.DNG'
    path.write_bytes(gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes()))
    photo, _ = catalog.add_photo(bpy.context, path)
    with patch.object(catalog, 'reader_camera_input', return_value='AUTO'):
        full = catalog.request(photo, 'full')
        detail = catalog.request(photo, 'preview', preview_limit=0)
        fit = catalog.request(photo, 'preview', preview_limit=1024)
    # Reconstruct the pre-fix cache identity independently. Never promote
    # an old proxy carrying twice the native edge into this Reader.
    stamp = catalog.file_stamp(Path(full['source'])) + ':wb-metadata-1:highlight-blend-1:camera-input-1'
    old = catalog._request_key(photo.process_version, 'preview', stamp, fit['settings'])
    assert fit['key'] != old
    assert detail['key'] == full['key'] == catalog._request_key(
        photo.process_version, 'full', stamp, full['settings'])
    print('PASS stale DNG proxy invalidated with original shared full key')


def recall(directory):
    key = (50, 20)
    digest = 'a' * 64
    image = {'photo_editor_decode_cache': digest}
    node = SimpleNamespace(bl_idname='Film')
    path = directory / (digest + '.exr')
    path.write_bytes(b'frame')
    with (patch.object(film, '_bind_result', return_value=image) as bind,
          patch.object(film, '_stamp_key', return_value='stamp')):
        film._remember(key, 'inputs', image)
        assert not film._recall(node, key, ('inputs', False))
        assert not film._recall(node, key, ('edit', True))
        assert not film._recall(node, (77, 21), ('inputs', True))
        bind.assert_not_called()
        assert film._recall({}, key, ('inputs', True))
        bind.assert_called_once()
        path.write_bytes(b'externally replaced')
        assert not film._recall(node, key, ('inputs', True))
        bind.assert_called_once()
    print('PASS film cache hit and rejection of edited, untracked, unrelated and replaced inputs')


policy()
scheduling()
with TemporaryDirectory() as temp, patch.object(catalog, 'cache_dir', return_value=Path(temp)):
    decodes(Path(temp))
    dng_cache(Path(temp))
    recall(Path(temp))
