# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender with native Film. A cached call must be interchangeable with a fresh one."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, film_backend, film_node, film_preview, film_reuse, film_session, spektrafilm_engine as engine,
)


def write(path, pixels):
    h, w, channels = pixels.shape
    with closing(oiio.ImageOutput.create(str(path))) as out:
        assert out.open(str(path), oiio.ImageSpec(w, h, channels, oiio.FLOAT))
        assert out.write_image(pixels)


def check(folder):
    source, scan = folder / 'input.exr', folder / 'scan.exr'
    rgb = np.random.default_rng(427).uniform(-.02, 1.3, size=(131, 193, 3)).astype('f')
    # Verify both native one-shot APIs with nontrivial float data. A provider
    # failure, even after initialization, must give the same cache key.
    digest = sha256(rgb).hexdigest()
    if sys.platform in {'win32', 'darwin'}:
        native = film_reuse._system_sha256()
        assert native(rgb.ctypes.data, rgb.nbytes).hex() == digest
    for fallback in (None, lambda data, size: None):
        with patch.object(film_reuse, '_pixel_provider', return_value=fallback):
            assert film_reuse._pixel_digest(rgb) == digest
    assert film_reuse._pixel_digest(rgb) == digest
    # One buffer at the same size as the Viewer test, outside the render timing.
    frame = np.full((2400, 3600, 4), .42, dtype='f')
    started = monotonic()
    expected = sha256(frame).hexdigest()
    reference_s = monotonic() - started
    stats = {}
    assert film_reuse._pixel_digest(frame, stats) == expected
    print('PERF_DIGEST', frame.nbytes, sha256.__module__, reference_s, stats)
    del frame
    write(source, rgb)
    tree = bpy.data.node_groups.new('Verified Film', 'CompositorNodeTree')
    node = tree.nodes.new(film_node.FILM_TYPE)
    film_node.apply_stock_defaults(node, 'fujifilm_eterna_250')
    node.grain = True
    recipe = dict(film_node.recipe(node), frame=3.)
    receipt = dict(uid='test')
    with engine.preview_session():
        film_backend.process(source, scan, recipe, raw_exposure=0., interactive=True, receipt=receipt)
        assert receipt
        digest = sha256(scan.read_bytes()).hexdigest()
        dest = scan.rename(folder / (digest + '.exr'))
        film_reuse.remember(receipt, dest)
        draft = {}
        film_backend.process(source, scan, recipe, raw_exposure=0., interactive=True, draft=True, receipt=draft)
        assert not draft
        rgba = np.ones((*rgb.shape[:2], 4), dtype='f')
        rgba[..., :3] = rgb
        rgba[1, 1, 3] = .5
        write(source, rgba)
        film_backend.process(source, scan, recipe, raw_exposure=0., interactive=True, receipt=draft)
        assert not draft
    rgba[..., 3] = 1.
    write(source, rgb)
    with engine.export_session() as batch:
        reference = film_backend._render_pixels(source, recipe, raw_exposure=0.)[0]
        batch.scans = film_reuse.offers()['test']
        with patch.object(engine, 'render_rgba', side_effect=AssertionError('Repeated native call')):
            actual = film_backend._render_pixels(source, recipe, raw_exposure=0., reuse=True)[0]
        assert batch.scan_hits == 1 and actual.tobytes() == reference.tobytes()
        with patch.object(engine, 'render_rgba', wraps=engine.render_rgba) as render:
            film_backend._render_pixels(source, recipe, raw_exposure=.25, reuse=True)
            assert render.call_count == 1
        assert batch.scan_hits == 1

    def hit(pixels=rgba, **params):
        return film_reuse.read(batch.scans, pixels, dict(recipe, **params), engine) is not None

    assert hit() and not hit(frame=4.) and not hit(grain=False)
    assert not hit(_portrait=True) and not hit(halation=not recipe['halation'])
    changed = rgba.copy()
    changed[41, 7, 1] = np.nextafter(changed[41, 7, 1], np.float32(0))
    assert not hit(changed) and not hit(rgba[:-1])
    with patch.object(engine, 'backend_info', return_value=engine.BackendInfo(vulkan_device='other')):
        assert not hit()
    # Match the altered stat deliberately, proving the file digest is also checked.
    with dest.open('ab') as stream:
        stream.write(b'!')
    assert not hit()
    film_reuse.remember(receipt, dest)
    batch.scans = film_reuse.offers()['test']
    assert not hit()
    dest.unlink()
    assert not hit()
    for i in range(film_reuse._LIMIT + 3):
        film_reuse.remember(dict(uid='test', signature=f'{i:064x}', pixels=receipt['pixels']), scan)
    assert len(film_reuse.offers()['test']) == film_reuse._LIMIT
    film_preview._before_history_change()
    assert not film_reuse.offers()
    print('PASS Film float parity, changed pixel, recipe, frame, EV, alpha, draft, device, corruption and history')


assert bpy.app.background
with TemporaryDirectory() as folder, patch.object(catalog, 'cache_dir', return_value=Path(folder)):
    check(Path(folder))
