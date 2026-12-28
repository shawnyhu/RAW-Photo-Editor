# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise display-sized development through the actual decode worker.

Use Blender's Python with the extension wheels, or Blender -b -P this script
with -- --installed for the installed package.
"""
from contextlib import closing, nullcontext
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import OpenImageIO as oiio

if '--installed' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import raw_backend as raw, worker
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    import raw_backend as raw
    import worker


def develop(source, output, size, edge, limit=None, *, native_preview=False, **settings):
    if limit is not None:
        # Absolute display dimensions must win over both old scale hints.
        settings.update(preview=True, preview_percent=50, preview_limit=limit)
    mode = 'preview' if native_preview or limit is not None else 'full'
    original_settings = settings.copy()
    worker.process_image(dict(source=str(source), output=str(output), settings=settings, mode=mode))
    assert settings == original_settings
    profile, wb, original = raw.decode_metadata(output, include_source_edge=True)
    assert (profile, wb) == raw.decode_metadata(output)
    assert original == (edge if limit is not None else 0), (source, original, edge)
    with closing(oiio.ImageInput.open(str(output))) as reader:
        spec = reader.spec()
        assert (spec.width, spec.height) == size, (source, spec.width, spec.height, size)
        assert spec.format == oiio.FLOAT
        rgb = reader.read_image()
        assert np.isfinite(rgb).all()
    meters = raw.metering._read_exr(output) | raw.metering._read_exr(output, film=True)
    return rgb, (profile, wb, meters)


def check_rasters(folder, rng):
    for ext, channels in (('jpg', 3), ('tif', 3), ('png', 4)):
        source = folder / f'photo.{ext}'
        orient = 6 if ext == 'tif' else 1
        spec = oiio.ImageSpec(517, 301, channels, oiio.UINT8)
        spec.attribute('Orientation', orient)
        spec.attribute('oiio:UnassociatedAlpha', 1)
        with closing(oiio.ImageOutput.create(str(source))) as writer:
            assert writer.open(str(source), spec)
            assert writer.write_image(rng.integers(0, 256, (301, 517, channels), dtype=np.uint8))
        output = folder / 'preview.exr'
        size = (301, 517) if orient == 6 else (517, 301)
        settings = dict(camera_input='IMAGE', white_balance='AUTO')
        # A 1:1 request carries the same settings and no edge limit as export.
        # Of the raster inputs only JPEG uses faster full-size ZIP compression.
        with patch.object(raw, '_write_image', wraps=raw._write_image) as write:
            full, reference = develop(source, output, size, 517, **settings)
            assert not write.call_args.kwargs.get('fast_zip')
            native, measurements = develop(source, output, size, 517, native_preview=True, **settings)
            assert write.call_args.kwargs.get('fast_zip', False) == (ext == 'jpg')
            assert not write.call_args.kwargs.get('fast_preview')
        assert measurements == reference
        np.testing.assert_array_equal(native.view(np.uint32), full.view(np.uint32))
        for limit in (193, 367, 517, 1000):
            target = tuple(round(dim * min(1, limit / 517)) for dim in size)
            preview, measurements = develop(source, output, target, 517, limit, **settings)
            assert measurements == reference, (ext, measurements, reference)
            if limit >= 517:
                np.testing.assert_array_equal(preview, full)
    print('PASS JPEG, oriented TIFF and transparent PNG, full-size parity and stable WB and metering')


def check_raw(folder):
    # A pre-demosaiced DNG can return the native size for half_size=True.
    # Keep normal Bayer, odd dimensions and unknown-geometry fallbacks.
    for width, returned, expected in ((3840, 3840, 3840), (3840, 1920, 3840),
                                     (3839, 1920, 3839), (4000, 1920, 3840)):
        sensor = raw._SensorSizes(width, 2160, 0, 0, 0, 0, 0, 0, 0)
        assert raw._source_edge(np.empty((1, returned, 3)), 'sample.dng', sensor, True) == expected
    print('PASS linear DNG, half-size Bayer and odd native sensor dimensions')
    source = folder / 'highlight-chart.dng'
    source.write_bytes(gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes()))
    output = folder / 'chart.exr'
    with patch.object(raw, '_write_image', wraps=raw._write_image) as write:
        full, reference = develop(source, output, (3456, 96), 3456, camera_input='AUTO')
        assert not write.call_args.kwargs.get('fast_zip')
        native, metadata = develop(source, output, (3456, 96), 3456, camera_input='AUTO', native_preview=True)
        assert write.call_args.kwargs['fast_zip'] and metadata == reference
        np.testing.assert_array_equal(native.view('u4'), full.view('u4'))
    for limit in (731, 1697, 1728, 1729, 2831, 3456, 4096):
        w = min(limit, 3456)
        preview, measurements = develop(source, output, (w, round(96 * w / 3456)), 3456, limit, camera_input='AUTO')
        if limit > 1728:
            assert measurements == reference
        if limit >= 3456:
            np.testing.assert_array_equal(preview, full)
    assert raw._preview_size({'preview': True}) == (1600, 100)
    for invalid in (True, 0, -1, 1.5, '100'):
        try:
            raw._preview_size({'preview_limit': invalid})
        except ValueError:
            continue
        raise AssertionError(invalid)
    print('PASS DNG below, at and above half-size, full-size parity and legacy preview compatibility')


def check_apple(folder, rng):
    # Core Image itself is covered by apple_raw.py on macOS. Here the simulated
    # bridge returns a portrait sensor frame including values above scene white.
    frame = rng.random((465, 233, 4), dtype=np.float32) * 2
    output = folder / 'apple.exr'
    with patch.object(raw, '_apple_frame', return_value=nullcontext((frame, (5300, 7)))):
        full, reference = develop('apple.nef', output, (233, 465), 465, camera_input='APPLE')
        for limit in (111, 700):
            preview, measurements = develop('apple.nef', output, (56, 111) if limit < 465 else (233, 465),
                                            465, limit, camera_input='APPLE')
            assert measurements == reference
            if limit >= 465:
                np.testing.assert_array_equal(preview, full)
    print('PASS Apple RAW sizing and metering with a simulated Core Image frame')


with TemporaryDirectory() as temp:
    folder = Path(temp)
    rng = np.random.default_rng(33)
    check_rasters(folder, rng)
    check_raw(folder)
    check_apple(folder, rng)
