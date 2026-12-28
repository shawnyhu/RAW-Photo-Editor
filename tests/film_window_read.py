# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare lossless scanline reads independently of Film and Blender drawing.

blender -b --offline-mode --python-exit-code 1 -P tests/film_window_read.py
Append -- file.jpg file.arw ... to use local photographs of at least 2048x1536.
Append -- --paired 24 [file.jpg ...] to alternate the previous unaligned
128-row policy and the installed implementation within one process.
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


def reference_read(reader, spec, plan, count):
    """Use fixed 128-row batches for beta.17, or align to ZIP chunks."""
    x, bottom, right, top = plan['padded']
    dest = np.empty((top-bottom, right-x, spec.nchannels), np.float32)
    first = spec.y + spec.height - top
    y = 0
    while y < len(dest):
        if count == 'beta.17':
            stop = min(y + 128, len(dest))
        else:
            stop = min(y + count - ((first + y - spec.y) % 16), len(dest))
        data = reader.read_scanlines(0, 0, first+y, first+stop, spec.z, 0, spec.nchannels, oiio.FLOAT)
        if data is None:
            raise OSError(reader.geterror())
        dest[y:stop] = data[:, x:right]
        del data
        y = stop
    return dest


def measure(path, pairs):
    with closing(oiio.ImageInput.open(str(path))) as reader:
        spec = reader.spec()
        width, height = spec.width, spec.height
        assert width >= 2048 and height >= 1536
        assert spec.get_string_attribute('compression').startswith('zip')
        print('WINDOW_READ size', width, height, spec.nchannels, 'bytes', path.stat().st_size, flush=True)
    groups = {n: [] for n in (('beta.17', 0) if pairs else (0, 64, 128, 256, 512))}
    order = list(groups)
    # The default rotates through all methods twice. In paired mode use
    # AB, BA, BA, AB on alternating sides without clearing the OS cache.
    for i in range(pairs or 2*len(groups)):
        x = int(width * (.16 if i % 2 else .48))
        first = int(height * .21)
        y = first + i % (height - 1175 - first + 1)
        plan = {'size': (width, height), 'padded': (x, y, x+1024, y+1175)}
        reference = None
        reverse = (i // 2) % 2 if pairs else i >= len(groups)
        for n in (order[::-1] if reverse else order):
            start = perf_counter()
            with closing(oiio.ImageInput.open(str(path))) as reader:
                spec = reader.spec()
                if n:
                    current = reference_read(reader, spec, plan, n)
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
    pairs = 0
    if args[:1] == ['--paired']:
        pairs = int(args[1])
        assert pairs > 0 and pairs % 4 == 0, 'Use a positive multiple of four pairs'
        args = args[2:]
    if args:
        for source in args:
            raw_backend.decode(Path(source), exr, dict(camera_input='AUTO', fast_zip=True))
            measure(exr, pairs)
    else:
        for w, h in ((3600, 2400), (7008, 1800)):
            synthetic(exr, w, h)
            measure(exr, pairs)
print('PASS installed and', 'beta.17' if pairs else 'aligned', 'scanline reads, all float32 bits match', flush=True)
