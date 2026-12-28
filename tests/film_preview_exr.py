# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolate lossless interactive EXR encoding in installed Blender.

Pass -- path/to/film.exr to measure a real local RGBA scan. The default
uses synthetic values outside display range and fractional alpha. Render
and UI times are intentionally excluded from this file I/O comparison.
"""
from contextlib import closing
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import film_backend


def read(path):
    with closing(oiio.ImageInput.open(str(path))) as reader:
        assert tuple(reader.spec().channelnames) == ('R', 'G', 'B', 'A')
        return reader.read_image(format=oiio.FLOAT)


def run(pixels, path):
    assert pixels.dtype == np.float32 and np.isfinite(pixels).all()
    domain = pixels.shape[1], pixels.shape[0]
    print('EXR size', domain)
    samples = {False: [], True: []}
    with patch.object(film_backend, '_render_pixels', return_value=(pixels, domain, False)):
        for i in range(12):
            for interactive in ((True, False) if i % 2 else (False, True)):
                start = perf_counter()
                size = film_backend.process(None, path, {}, interactive=interactive)
                encoded = perf_counter() - start
                output = read(path)
                total = perf_counter() - start
                assert size == domain
                np.testing.assert_array_equal(pixels.view(np.uint32), output.view(np.uint32))
                samples[interactive].append((encoded, total, path.stat().st_size))
                del output
    for flag, values in samples.items():
        encoded, total, size = map(median, zip(*values))
        print('EXR interactive', flag, 'write_s', round(encoded, 5),
              'roundtrip_s', round(total, 5), 'bytes', int(size))
    print('PASS 12 paired lossless Film EXR round trips')


with TemporaryDirectory() as folder:
    args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    if args:
        data = read(Path(args[0]))
    else:
        data = np.random.default_rng(13).random((411, 647, 4), dtype=np.float32)
        data[..., :3] = data[..., :3] * 4 - 1
        data[0, 0, :] = (-0., 0., 25., 1.)
    run(data, Path(folder) / 'preview.exr')
