# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare lossless scanline reads independently of Film and Blender drawing.

blender -b --offline-mode --python-exit-code 1 -P tests/film_window_read.py
Append -- file.jpg file.arw ... to use local photographs of at least 2048x1536.
No filename or pixel value is logged. The alternatives are test-only.
"""
from contextlib import closing
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import film_backend, raw_backend


def aligned(reader, spec, plan, count):
    """Finish each intermediate read at a 16-scanline ZIP chunk boundary."""
    x, bottom, right, top = plan['padded']
    dest = np.empty((top-bottom, right-x, spec.nchannels), np.float32)
    first = spec.y + spec.height - top
    y = 0
    while y < len(dest):
        stop = min(y + count - ((first + y - spec.y) % 16), len(dest))
        data = reader.read_scanlines(0, 0, first+y, first+stop, spec.z, 0, spec.nchannels, oiio.FLOAT)
        if data is None:
            raise OSError(reader.geterror())
        dest[y:stop] = data[:, x:right]
        del data
        y = stop
    return dest


def measure(path):
    with closing(oiio.ImageInput.open(str(path))) as reader:
        spec = reader.spec()
        width, height = spec.width, spec.height
        assert width >= 2048 and height >= 1536
        assert spec.get_string_attribute('compression').startswith('zip')
        print('WINDOW_READ size', width, height, spec.nchannels, 'bytes', path.stat().st_size, flush=True)
    groups = {n: [] for n in (0, 64, 128, 256, 512)}
    order = list(groups)
    # Every method takes each position in the sequence twice. Test alternate
    # sides of the image and non-aligned rows, without clearing the OS cache.
    for i in range(2*len(groups)):
        x = int(width * (.16 if i % 2 else .48))
        y = int(height * .21) + i
        plan = {'size': (width, height), 'padded': (x, y, x+1024, y+1175)}
        reference = None
        for n in (order if i < len(groups) else order[::-1]):
            start = perf_counter()
            with closing(oiio.ImageInput.open(str(path))) as reader:
                spec = reader.spec()
                if n:
                    current = aligned(reader, spec, plan, n)
                else:
                    current = film_backend._read_window(reader, spec, plan)
            groups[n].append(round((perf_counter() - start) * 1000, 3))
            if reference is None:
                reference = current
            else:
                assert np.array_equal(current.view('u4'), reference.view('u4'))
            del current
        order = order[1:] + order[:1]
    for count, times in groups.items():
        print('WINDOW_READ rows', count or 'installed', 'median_ms', round(median(times), 3),
              'worst_ms', max(times), 'all_ms', times, flush=True)


def synthetic(path, width, height):
    rng = np.random.default_rng(17)
    spec = oiio.ImageSpec(width, height, 3, oiio.FLOAT)
    spec.attribute('compression', 'zip:1')
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), spec)
        for y in range(0, height, 128):
            rows = min(height-y, 128)
            if width == 3600:
                # Smooth gradients with long flat runs.
                pixels = np.empty((rows, width, 3), np.float32)
                pixels[..., 0] = np.arange(width) // 8 / width
                pixels[..., 1] = np.arange(y, y+rows)[:, None] / height
                pixels[..., 2] = .4
            else:
                pixels = rng.random((rows, width, 3), dtype=np.float32)
            assert writer.write_scanlines(y, y+rows, 0, pixels)


with TemporaryDirectory(prefix='window-read-') as folder:
    exr = Path(folder) / 'input.exr'
    args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    if args:
        for source in args:
            raw_backend.decode(Path(source), exr, dict(camera_input='AUTO', fast_zip=True))
            measure(exr)
    else:
        for w, h in ((3600, 2400), (7008, 1800)):
            synthetic(exr, w, h)
            measure(exr)
print('PASS installed and aligned scanline reads, all float32 bits match', flush=True)
