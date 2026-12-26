# SPDX-License-Identifier: GPL-3.0-or-later
"""Raster decoder regression tests, run in Blender or its standalone Python.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/raster_pixels.py
To exercise an installed extension omit --factory-startup and append -- --installed.
"""
from contextlib import nullcontext
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

import numpy as np
import OpenImageIO as oiio

if '--installed' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import input_icc, raster
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    import input_icc
    import raster


def write(path, pixels, *, orientation=1, straight=False, space='', tiled=False, profile=None):
    height, width, channels = pixels.shape
    dtype = {'uint8': oiio.UINT8, 'uint16': oiio.UINT16, 'float32': oiio.FLOAT}[str(pixels.dtype)]
    spec = oiio.ImageSpec(width, height, channels, dtype)
    if channels == 2:
        spec.alpha_channel = 1
        spec.channelnames = ('Y', 'A')
    if tiled:
        spec.tile_width = spec.tile_height = 16
        spec.tile_depth = 1
    if straight:
        spec.attribute('oiio:UnassociatedAlpha', 1)
    if space:
        spec.attribute('oiio:ColorSpace', space)
    if profile:
        spec.attribute('ICCProfile', oiio.TypeDesc(f'uint8[{len(profile)}]'), profile)
    spec.attribute('Orientation', orientation)
    if path.suffix.lower() in {'.tif', '.tiff'}:
        spec.attribute('compression', 'none')
    else:
        spec.attribute('CompressionQuality', 100)
    output = oiio.ImageOutput.create(str(path))
    assert output and output.open(str(path), spec), oiio.geterror()
    assert output.write_image(np.ascontiguousarray(pixels)), output.geterror()
    assert output.close(), output.geterror()
    return path


def profile_data(gray):
    """A tiny matrix/TRC display profile with a deliberately non-sRGB exponent."""
    def xyz(*values):
        return b'XYZ ' + bytes(4) + struct.pack('>iii', *(round(c * 65536) for c in values))

    header = bytearray(128)
    header[8] = 2
    header[12:24] = b'mntrGRAYXYZ ' if gray else b'mntrRGB XYZ '
    header[36:40] = b'acsp'
    white = xyz(.9642, 1, .8249)
    header[68:80] = white[8:]
    curve = b'curv' + bytes(4) + struct.pack('>IH', 1, 512)
    tags = {b'wtpt': white}
    if gray:
        tags[b'kTRC'] = curve
    else:
        tags.update({b'rTRC': curve, b'gTRC': curve, b'bTRC': curve,
                     b'rXYZ': xyz(.436075, .222505, .013932),
                     b'gXYZ': xyz(.385065, .716878, .097105),
                     b'bXYZ': xyz(.143080, .060617, .714173)})
    directory = bytearray(struct.pack('>I', len(tags)))
    payload = bytearray()
    for key, value in tags.items():
        directory += key + struct.pack('>II', 132 + 12 * len(tags) + len(payload), len(value))
        payload += value + bytes(-len(value) % 4)
    header[:4] = struct.pack('>I', 128 + len(directory) + len(payload))
    return bytes(header + directory + payload)


def _color_engine():
    if sys.platform.startswith('linux'):
        # The extension ships Little CMS for Windows and macOS only. Use the
        # host library with the same function signatures on Linux test runners.
        import ctypes as ct
        from ctypes.util import find_library
        from unittest.mock import patch
        lib = input_icc._configure_library(ct.CDLL(find_library('lcms2')))
        return patch.object(input_icc, '_library', return_value=lib)
    return nullcontext()


def check_profiles(folder):
    for gray in (False, True):
        rgb = np.tile(np.array([128] if gray else [128, 192, 64], np.uint8), (8, 16, 1))
        for ext in ('png', 'tiff'):
            path = write(folder / f'embedded.{ext}', rgb, profile=profile_data(gray))
            pixels, name = raster.read(path)
            assert 'ICC' in name
            expected = (rgb.astype(np.float32) / 255) ** 2
            np.testing.assert_allclose(pixels, np.broadcast_to(expected, pixels.shape), rtol=0, atol=.0006)


def check_preview_strips(folder):
    # Non-integer resize ratios and noise expose even one incorrect boundary
    # row. A >4MP JPEG also exercises the isolated worker's parallel ICC path.
    rng = np.random.default_rng(143)
    for path, shape, dtype, profile in (
            ('portrait.jpg', (2001, 2003, 3), np.uint8, profile_data(False)),
            ('precision.tif', (1001, 1201, 3), np.uint16, None),
            ('alpha.png', (1001, 1201, 4), np.uint8, None)):
        data = rng.integers(0, np.iinfo(dtype).max, shape, dtype=dtype)
        src = write(folder / path, data, orientation=6, straight=True, profile=profile)
        full, name = raster.read(src)
        deferred, preview_name = raster.read(src, for_resize=True)
        assert name == preview_name and deferred.shape == full.shape
        np.testing.assert_array_equal(deferred[::31, ::29], full[::31, ::29])
        np.testing.assert_array_equal(deferred[28:43, 600:618], full[28:43, 600:618])
        image = oiio.ImageBuf(full)
        if shape[-1] == 4:
            assert oiio.ImageBufAlgo.premult(image, image)
        roi = oiio.ROI(0, round(763 * shape[0] / shape[1]), 0, 763, 0, 1, 0, shape[-1])
        image = oiio.ImageBufAlgo.resize(image, filtername='triangle', roi=roi)
        if shape[-1] == 4:
            assert oiio.ImageBufAlgo.unpremult(image, image)
        np.testing.assert_array_equal(raster.resize(deferred, 763), image.get_pixels(oiio.FLOAT))
    tiny = write(folder / 'small.jpg', rng.integers(0, 256, (16, 20, 3), dtype=np.uint8))
    deferred, _ = raster.read(tiny, for_resize=True)
    np.testing.assert_array_equal(raster.resize(deferred, 1600), raster.read(tiny)[0])


def check_jpeg_palette(folder):
    # Repeat a noisy tile across many JPEG blocks. The low number of distinct
    # codes triggers the exact profile lookup, including after a 90° rotation.
    rng = np.random.default_rng(387)
    tile = rng.integers(0, 256, (32, 2561, 3), dtype=np.uint8)
    src = write(folder / 'repeats.jpg', np.tile(tile, (75, 1, 1)), orientation=6, profile=profile_data(False))
    reference, name = raster.read(src)
    encoded, label = raster.read(src, for_resize=True)
    assert name == label and 'ICC' in name and encoded.lookup is not None
    assert encoded.shape == reference.shape == (2561, 2400, 3)
    for y in range(0, len(reference), 128):
        np.testing.assert_array_equal(encoded[y:y+128, :, :3], reference[y:y+128])
    np.testing.assert_array_equal(encoded[::7, ::5], reference[::7, ::5])
    # A high-entropy source should skip the index and keep the direct transform.
    noise = rng.integers(0, 256, (2400, 2561, 3), dtype=np.uint8)
    assert raster._icc_palette(noise, None) is None


def check_image_formats(folder):
    pixels = np.full((23, 39, 3), 128, np.uint8)
    for ext in sorted(raster.EXTENSIONS):
        path = write(folder / ('照片' + ext.upper()), pixels)
        actual, name = raster.read(path)
        assert actual.shape == pixels.shape and actual.dtype == np.float32
        assert 'sRGB' in name
        tolerance = .01 if ext == '.webp' else 1e-6
        np.testing.assert_allclose(actual, .2158605001, atol=tolerance)
        np.testing.assert_allclose(raster.thumbnail(path), pixels, atol=2)
    assert not raster.is_raster('camera.DNG')

    gray = np.array([[10, 20, 30], [40, 50, 60]], dtype=np.uint8)
    for orientation, expected in enumerate((gray, gray[:, ::-1], np.rot90(gray, 2), gray[::-1],
            gray.T, np.rot90(gray, -1), np.rot90(gray.T, 2), np.rot90(gray)), start=1):
        path = write(folder / 'rotate.tif', gray[..., None], orientation=orientation)
        np.testing.assert_array_equal(raster.thumbnail(path), np.repeat(expected[..., None], 3, axis=2))
    jpeg = write(folder / 'upright.jpg', pixels, orientation=6)
    assert raster.read(jpeg)[0].shape == (39, 23, 3)

    wide = np.full((1311, 2101, 3), 128, np.uint8)
    path = write(folder / 'large.jpg', wide, orientation=8)
    assert raster.read(path, longest=1600, percent=50)[0].shape == (800, 499, 3)
    thumb = raster.thumbnail(path, limit=115)
    assert thumb.shape == (115, 72, 3) and thumb.dtype == np.uint8
    np.testing.assert_array_equal(thumb, 128)
    for damage in (b'bad file', path.read_bytes()[:1000]):
        path.write_bytes(damage)
        for deferred in (False, True):
            try:
                raster.read(path, for_resize=deferred)
                raise AssertionError('Accepted an incomplete photo')
            except ValueError:
                pass


def check_precision_and_alpha(folder):
    for ext in ('png', 'tiff'):
        gray = np.array([[[32767, 172], [32768, 65535]]], np.uint16)
        path = write(folder / f'gray.{ext}', gray, straight=True)
        actual, _ = raster.read(path)
        assert actual.shape == (1, 2, 4)
        np.testing.assert_allclose(actual[0, :, 0], ((gray[0, :, 0] / 65535 + .055) / 1.055)**2.4, atol=1e-7)
        np.testing.assert_allclose(actual[0, :, 3], gray[0, :, 1] / 65535, atol=1e-7)
        edge = np.array([[[255, 0, 0, 255], [0, 255, 0, 0]]], np.uint8)
        full, _ = raster.read(write(folder / f'edge.{ext}', edge, straight=True))
        proxy = raster.resize(full, 1)
        np.testing.assert_allclose(proxy[0, 0], [1, 0, 0, .5], atol=1e-6)
        np.testing.assert_array_equal(full, edge / 255)

    hdr = np.tile(np.array([1.75, -.2, .25, .5], np.float32), (23, 19, 1))
    associated = hdr.copy()
    associated[..., :3] *= associated[..., 3:]
    path = write(folder / 'hdr.tiff', associated, tiled=True)
    np.testing.assert_array_equal(raster.read(path)[0], hdr)
    codes = np.full((4, 8, 3), 12345, np.uint16)
    for space, exponent in (('linear', 1), ('Gamma2.2', 2.2)):
        path = write(folder / 'tagged.png', codes, space=space)
        np.testing.assert_allclose(raster.read(path)[0], (12345 / 65535)**exponent, atol=1e-6)


if __name__ == '__main__':
    with TemporaryDirectory() as root:
        check_image_formats(Path(root))
        check_precision_and_alpha(Path(root))
        with _color_engine():
            check_profiles(Path(root))
            check_preview_strips(Path(root))
            check_jpeg_palette(Path(root))
        print('PASS raster formats, EXIF, thumbnails, corruption, linear HDR, 16-bit gray, alpha, ICC and strip resizing')
