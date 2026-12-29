# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with the worker's Python or blender -b --offline-mode --python-exit-code 1 -P tests/cull_decode.py -- --installed."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import rawpy


if '--installed' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import jobs, raw_backend
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    import raw_backend


def check_embedded(jpeg, bitmap):
    # A rotated RAW may contain unrotated or already rotated JPEG/bitmap data.
    with patch.object(rawpy, 'RawPy') as camera:
        reader = camera.return_value.__enter__.return_value
        reader.sizes = SimpleNamespace(width=2400, height=1200, flip=6)
        for fmt, data in ((rawpy.ThumbFormat.JPEG, jpeg.read_bytes()),
                          (rawpy.ThumbFormat.BITMAP, bitmap),
                          (rawpy.ThumbFormat.BITMAP, np.rot90(bitmap, -1))):
            reader.extract_thumb.return_value = SimpleNamespace(format=fmt, data=data)
            pixels = raw_backend.cull_preview('preview.nef')
            assert pixels.shape == (1600, 800, 3) and pixels.dtype == np.uint8
            assert pixels[10, 10, 0] > 220 and pixels[-10, -10, 2] > 220

        reader.extract_thumb.return_value = None
        try:
            raw_backend.cull_preview('preview.nef')
        except ValueError as exc:
            assert 'No embedded' in str(exc)
        else:
            raise AssertionError('Missing camera preview must be reported')
        reader.unpack.assert_not_called()
        reader.postprocess.assert_not_called()


def check_batch(folder, request, original):
    assert not (folder / 'error.txt').exists() and not list(folder.glob('*.part'))
    assert sorted(p.name for p in folder.glob('*.npy')) == ['0.npy', '3.npy']
    assert sorted(p.name for p in folder.glob('*.failed')) == ['1.failed', '2.failed']
    assert 'No embedded' in (folder / '2.failed').read_text(encoding='utf-8')
    for index in (0, 3):
        pixels = np.load(folder / f'{index}.npy', allow_pickle=False)
        assert pixels.dtype == np.uint8 and pixels.flags.c_contiguous
        expected = raw_backend.raster.thumbnail(request['items'][index]['source'], 1600)
        np.testing.assert_array_equal(pixels, expected)
        if index == 0:
            assert pixels.shape == (1600, 800, 3)
        else:
            np.testing.assert_array_equal(pixels, original)


def run(root):
    raster_tests = runpy.run_path(str(Path(__file__).with_name('raster_pixels.py')))
    write = raster_tests['write']
    write_dng = runpy.run_path(str(Path(__file__).with_name('dng_chart.py')))['write']
    colors = np.zeros((832, 1664, 3), np.uint8)
    colors[:, :832, 0] = 255
    colors[:, 832:, 2] = 255
    jpeg = write(root / 'test.jpg', colors)
    check_embedded(jpeg, colors)
    # The JPEG may carry its own profile and rotation. Rotate exactly once.
    with raster_tests['_color_engine']():
        for orientation in (1, 6):
            tagged = write(root / f'icc{orientation}.jpg', np.full((60, 120, 3), (150, 80, 100), np.uint8),
                           profile=raster_tests['profile_data'](False), orientation=orientation)
            frame = raw_backend._jpeg_thumbnail(tagged.read_bytes(), 1600, 6, False, color_manage=True)
            expected = raw_backend.raster.thumbnail(tagged, 1600)
            np.testing.assert_array_equal(frame, expected if orientation == 6 else np.rot90(expected, -1))
    rotated = write(root / '竖幅 01.tiff', colors, orientation=6)
    corrupt = root / 'broken.jpg'
    corrupt.write_bytes(b'bad jpeg')
    dng = root / 'no-preview.dng'
    write_dng(dng, colors[:256, :512])
    small = colors[::8, ::8].copy()
    png = write(root / 'small.png', small)
    items = [dict(source=str(p), key='../not-an-output') for p in (rotated, corrupt, dng, png)]
    request = dict(mode='cull_previews', items=items)
    if '--installed' in sys.argv:
        process, scratch = jobs._start(request)
        try:
            assert process.wait(timeout=90) == 0, jobs._worker_error(scratch)
            check_batch(Path(scratch.name), request, small)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            scratch.cleanup()
    else:
        scratch = root / 'output'
        scratch.mkdir()
        req = scratch / 'request.json'
        req.write_text(json.dumps(dict(request, error_path=str(scratch / 'error.txt'))), encoding='utf-8')
        worker = Path(raw_backend.__file__).with_name('worker.py')
        subprocess.run([sys.executable, '-B', str(worker), str(req)], check=True, timeout=90)
        check_batch(scratch, request, small)
    print('PASS Quick Cull camera and raster orientation, sizing, isolated errors and no sensor development')


with TemporaryDirectory(prefix='cull-check-') as root:
    run(Path(root))
