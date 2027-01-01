# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise full Reader EXR transport in an installed Blender extension."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview as preview, catalog, film_backend, film_preview as film, jobs,
    raw_backend as raw, reader_exchange as exchange, worker,
)


W, H = 2048, 1024


def check_pixels(path, codec):
    with closing(oiio.ImageInput.open(str(path))) as reader:
        spec = reader.spec()
        assert spec.get_string_attribute('compression').partition(':')[0] == codec
        assert spec.nchannels == 3 and spec.format == oiio.FLOAT
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = 'Linear Rec.709'
        assert image.is_float and tuple(image.size) == (W, H)
        data = np.empty(W*H*4, dtype=np.float32)
        image.pixels.foreach_get(data)
        assert np.isfinite(data).all() and np.ptp(data[::4]) > .1
        pixels = sha256(data).digest()
        image.buffers_free()
        image.pixels.foreach_get(data)
        assert sha256(data).digest() == pixels
        return (pixels, raw.decode_metadata(path, include_source_edge=True),
                raw.metering._read_exr(path), raw.metering._read_exr(path, film=True))
    finally:
        bpy.data.images.remove(image)


def check_idle_jpeg(req, expected):
    output = Path(req['output'])
    idle = dict(req, idle_original=True, idle_jpeg_pixels=W*H)
    settings = req['settings']

    def reject(request):
        try:
            worker.process_image(request)
        except ValueError as error:
            assert 'idle jpeg' in str(error).lower(), error
        else:
            raise AssertionError('Unexpected success for an invalid idle JPEG request')
        assert not output.exists()

    with patch.object(worker, 'sys', SimpleNamespace(platform='win32')):
        reject(idle)
    with patch.object(worker, 'sys', SimpleNamespace(platform='darwin')):
        # Existing full reads have no hint. A valid disk read gets identical
        # pixels and metering, including when no plain EXR allowance remains.
        worker.process_image(idle)
        assert check_pixels(output, 'zip') == expected
        output.unlink()
        assert 'idle_jpeg_pixels' not in req and 'idle_jpeg_pixels' not in settings
        with patch.object(oiio, 'ImageInput') as decoder:
            for bad in (True, 0, -1, 33_000_001, None, '100', 5.0):
                reject(dict(idle, idle_jpeg_pixels=bad))
            for change in (dict(mode='full'), dict(mode='thumb'), dict(idle_original=False),
                           dict(source='changed.png'), dict(source='changed.arw')):
                reject(dict(idle, **change))
            for change in (dict(camera_input='AUTO'), dict(preview=True), dict(preview_limit=1600),
                           dict(preview_percent=50), dict(prefetch=True), dict(temporary_output=True)):
                reject(dict(idle, settings=dict(settings, **change)))
            reject(dict(req, settings=dict(settings, idle_jpeg_pixels=W*H)))
            decoder.open.assert_not_called()
            for fmt, w, n, dtype in (('jpeg', W+1, 3, oiio.UINT8), ('png', W, 3, oiio.UINT8),
                                     ('jpeg', W, 1, oiio.UINT8), ('jpeg', W, 3, oiio.UINT16)):
                source = decoder.open.return_value = Mock()
                source.format_name.return_value = fmt
                source.spec.return_value = oiio.ImageSpec(w, H, n, dtype)
                reject(idle)
                source.read_image.assert_not_called()
                source.read_scanlines.assert_not_called()
                source.close.assert_called_once()
    print('PASS idle JPEG limits before pixel reads, unchanged full-resolution floats and metadata')


def check(folder):
    source = folder / 'input.JPG'
    output = folder / 'reader.exr'
    settings = dict(camera_input='IMAGE', white_balance='CAMERA', look='NONE', preview=False)
    req = dict(mode='preview', settings=settings, source=str(source), output=str(output), key='abc')
    budget = exchange._LIMIT
    platform = SimpleNamespace(platform='darwin')
    library = SimpleNamespace(pack_cache_images=False)
    with (patch.object(exchange, 'sys', platform),
          patch.object(film_backend, 'disk_usage', return_value=SimpleNamespace(free=8 << 30)) as disk,
          patch.object(catalog, 'library', return_value=library),
          patch.object(film, '_exchange_bytes', 0), patch.object(preview, '_worker', None),
          patch.object(preview, '_fresh', None)):
        assert exchange.offer(req) == budget
        assert exchange.offer(dict(req, settings=dict(settings, camera_input='AUTO'), source='camera.arw')) == budget
        assert not exchange.offer(dict(req, mode='full'))
        assert not exchange.offer(dict(req, source='test.png'))
        for option in ('preview', 'preview_limit', 'preview_percent', 'temporary_output', 'prefetch'):
            assert not exchange.offer(dict(req, settings=dict(settings, **{option: True})))
        platform.platform = 'win32'
        assert exchange.offer(req) == budget
        assert exchange.offer(dict(req, settings=dict(settings, camera_input='AUTO'))) == budget
        platform.platform = 'linux'
        assert not exchange.offer(req)
        platform.platform = 'darwin'
        library.pack_cache_images = True
        assert not exchange.offer(req)
        library.pack_cache_images = False
        film._exchange_bytes = film._EXCHANGE_LIMIT - 3*budget + 1
        assert not exchange.offer(req)
        film._exchange_bytes = 0
        assert not exchange.use_plain(output, W, H, budget)
        staging = folder / '.refine-camera'
        staging.mkdir()
        camera = staging / 'camera.exr'
        assert not exchange.use_plain(camera, W, H, budget=1)
        assert not exchange.use_plain(camera, 320, 240, budget)
        assert not exchange.use_plain(camera, 8000, 6000, budget)
        disk.return_value.free = 4 << 20
        assert not exchange.use_plain(camera, W, H, budget)
        disk.return_value.free = 8 << 30
        rgb = np.random.default_rng(14).integers(0, 65536, size=(H, W, 3), dtype=np.uint16)
        params = dict(matrix=np.array([[1.5, -.3, -.2], [-.15, 1.4, -.25], [.1, -.4, 1.3]]),
                      divisor=65535., input_name='test camera', wb=(5350., 3.), fast_zip=True)
        raw._write_image(output, rgb, **params)
        expected = check_pixels(output, 'zip')
        raw._write_image(camera, rgb, **params, reader_budget=budget)
        assert check_pixels(camera, 'none') == expected
        output.unlink()
        with closing(oiio.ImageOutput.create(str(source))) as writer:
            assert writer.open(str(source), oiio.ImageSpec(W, H, 3, oiio.UINT8))
            assert writer.write_image((rgb >> 8).astype(np.uint8))
        worker.process_image(req)
        expected = check_pixels(output, 'zip')
        output.unlink()
        check_idle_jpeg(req, expected)

        def launch(request):
            assert request['reader_budget'] == budget
            worker.process_image(request)
            return Mock(returncode=0, poll=Mock(return_value=0)), Mock()

        with patch.object(jobs, '_start', side_effect=launch):
            for cancel in (True, False):
                preview._worker = work = preview._start_decode('test', req, 0.)
                stage = Path(work.staging.name)
                assert film._exchange_budget() == film._EXCHANGE_LIMIT - budget
                if cancel:
                    work.cancel()
                assert preview._poll(1.) and not stage.exists() and preview._worker is None
                if cancel:
                    assert not output.exists() and film._exchange_bytes == 0
                else:
                    assert film._exchange_bytes == output.stat().st_size < budget
                    assert check_pixels(output, 'none') == expected
                assert 'reader_budget' not in req and 'reader_budget' not in settings


assert bpy.app.background
with TemporaryDirectory() as tmp:
    check(Path(tmp))
print('PASS Reader transport, Blender RGBA, reload, metadata, reservation and cancellation')
