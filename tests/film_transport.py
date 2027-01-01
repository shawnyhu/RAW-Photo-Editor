# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the preview transport at the Film boundary without GPU timing noise."""
from contextlib import closing
import ctypes as ct
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import (
    catalog, film_backend as backend, film_preview as preview, film_reuse as reuse, film_session as session,
    spektrafilm_engine as engine,
)


def write(path, rgb):
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), oiio.ImageSpec(rgb.shape[1], rgb.shape[0], 3, oiio.FLOAT))
        assert writer.write_image(rgb)


def cancel_strip(folder):
    # A partially written private EXR may itself fail to close. Never let
    # that obscure the cancellation and cause a reset of the GPU context.
    w, h = 8, 512
    pixels = np.ones((h, w, 4), dtype='f')
    for close_error in (None, OSError('incomplete file')):
        writer = Mock()
        writer.close.return_value = False
        writer.close.side_effect = close_error

        def check_output(*, ready=False):
            if writer.write_scanlines.called:
                raise session._Superseded

        with (patch.object(backend, '_render_pixels', return_value=(pixels, (w, h), True)),
              patch.object(backend, '_quick_exchange', return_value=True),
              patch.object(backend.oiio, 'ImageOutput') as factory):
            factory.create.return_value = writer
            try:
                backend.process(None, folder / 'unused.exr', {}, interactive=True,
                                receipt={}, output_check=check_output)
            except session._Superseded:
                pass
            else:
                raise AssertionError('Cancellation was lost')
            writer.write_scanlines.assert_called_once()
            writer.close.assert_called_once()
    print('PASS cancelled between RGB strips, close failure preserved cancellation')


def check(folder):
    source, scan = folder / 'in.exr', folder / 'result.exr'
    w, h = 2031, 1003  # odd row count and partial strip
    rgb = np.random.default_rng(34).uniform(-.2, 2.1, (h, w, 3)).astype('f')
    rgb[0, 0] = (-0., 0., 27.)
    write(source, rgb)
    result = np.ones((h, w, 4), dtype='f')
    result[..., :3] = rgb
    result[..., :3] *= np.float32(2. ** (-1. / 3.))
    receipt = dict(uid='transport')
    stats = {}
    with (patch.object(backend, 'disk_usage', return_value=SimpleNamespace(free=8 << 30)),
          patch.object(engine, 'render_rgba', side_effect=lambda pixels, **kw: pixels)):
        backend.process(source, scan, {}, raw_exposure=-1./3., interactive=True,
                        receipt=receipt, timings=stats, exchange_budget=preview._EXCHANGE_LIMIT)
    assert receipt['uncompressed_rgb']
    assert stats['stored_channels'] == 3 and stats['rgb_strip_bytes'] <= 16 << 20
    assert receipt['pixels'] == sha256(result).hexdigest()
    with closing(oiio.ImageInput.open(str(scan))) as reader:
        spec = reader.spec()
        assert spec.format == oiio.FLOAT and tuple(spec.channelnames) == ('R', 'G', 'B')
        assert spec.get_int_attribute(backend._OPAQUE_SCAN, 0) == 1
        actual = backend._read_rgb(reader, spec)
        assert np.array_equal(actual.view('u4'), result.view('u4'))
        del actual
    # Check actual Blender decoding, including implicit 1, row order and HDR.
    image = bpy.data.images.load(str(scan), check_existing=False)
    try:
        pixels = np.empty_like(result)
        image.pixels.foreach_get(pixels.ravel())
        assert np.array_equal(pixels[::-1].view('u4'), result.view('u4'))
        del pixels
    finally:
        bpy.data.images.remove(image)
    key, stamp = session._checked_digest(scan)
    def check_mapping(address, size):
        assert size == stamp[2]
        return sha256((ct.c_ubyte * size).from_address(address)).digest()
    with patch.object(reuse, '_pixel_provider', return_value=check_mapping):
        assert session._checked_digest(scan, private=True) == (key, stamp)
        with patch('mmap.mmap', side_effect=OSError('unavailable')):
            assert session._checked_digest(scan, private=True) == (key, stamp)
    dest = scan.rename(folder / (key + '.exr'))
    reuse.remember(receipt, dest)
    with patch.object(catalog, 'cache_dir', return_value=folder):
        actual = reuse.read(reuse.offers()['transport'], result, {}, engine)
        assert np.array_equal(actual.view('u4'), result.view('u4'))
        # A plain RGB EXR is not a verified opaque Film transport.
        raw_key = session._checked_digest(source)[0]
        reuse.remember(receipt, source.rename(folder / (raw_key + '.exr')))
        assert reuse.read(reuse.offers()['transport'], result, {}, engine) is None
    reuse.clear()
    with patch.object(backend, 'disk_usage', return_value=SimpleNamespace(free=10 << 20)):
        assert not backend._quick_exchange(scan, w, h, preview._EXCHANGE_LIMIT)
    with (patch.object(backend, 'disk_usage', return_value=SimpleNamespace(free=8 << 30)),
          patch.object(catalog, 'library', return_value=SimpleNamespace(pack_cache_images=True)) as lib,
          patch.object(preview, '_exchange_bytes', 0)):
        assert preview._exchange_budget() == 0
        lib.return_value.pack_cache_images = False
        assert backend._quick_exchange(scan, w, h, preview._exchange_budget())
        preview._exchange_bytes = preview._EXCHANGE_LIMIT - w*h*12
        assert not backend._quick_exchange(scan, w, h, preview._exchange_budget())
        with patch.object(backend, '_render_pixels', return_value=(result, (w, h), True)):
            backend.process(None, scan, {}, interactive=True, receipt={}, exchange_budget=0)
        with closing(oiio.ImageInput.open(str(scan))) as reader:
            assert reader.spec().nchannels == 4
            assert reader.spec().get_string_attribute('compression') == 'zip'
            assert np.array_equal(reader.read_image(format=oiio.FLOAT).view('u4'), result.view('u4'))
    # Even under the fast transport policy, fractional coverage stays RGBA.
    result[10, 25, 3] = .5
    with (patch.object(backend, '_render_pixels', return_value=(result, (w, h), False)),
          patch.object(backend, '_quick_exchange', return_value=True)):
        backend.process(None, scan, {}, interactive=True, receipt={})
    with closing(oiio.ImageInput.open(str(scan))) as reader:
        assert reader.spec().nchannels == 4
        assert np.array_equal(reader.read_image(format=oiio.FLOAT).view('u4'), result.view('u4'))
    print('PASS checked RGB strips, full Blender RGBA, mapped and fallback digests, marked files and alpha')


with TemporaryDirectory() as root:
    check(Path(root))
    cancel_strip(Path(root))
