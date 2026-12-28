# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare installed lossless full-size develop and pan reads on local originals.

blender -b --offline-mode --python-exit-code 1 -P tests/raw_preview_io.py -- file.ARW file.dng
Only dimensions, extension and timings are logged. Allow space for two float EXRs.
"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import film_backend, raw_backend, worker


def readback(path):
    metadata = raw_backend.decode_metadata(path, include_source_edge=True)
    meters = tuple(raw_backend.metering._read_exr(path, film=film) for film in (False, True))
    digest = sha256()
    with closing(oiio.ImageInput.open(str(path))) as reader:
        spec = reader.spec()
        assert spec.format == oiio.FLOAT and spec.width >= 2048 and spec.height >= 1024
        for y in range(0, spec.height, 128):
            rows = reader.read_scanlines(0, 0, y, min(y+128, spec.height), 0, 0, spec.nchannels, oiio.FLOAT)
            assert np.isfinite(rows).all()
            digest.update(rows)
    return (spec.width, spec.height), metadata, meters, digest.digest()


def pan(path, size, hot):
    w, h = size
    cache = {}

    def read(x, **kwargs):
        plan = dict(size=size, padded=(x, h//2-480, x+960, h//2+480), **kwargs)
        start = perf_counter()
        with closing(oiio.ImageInput.open(str(path))) as reader:
            pixels = film_backend._read_window(reader, reader.spec(), plan)
        return pixels, perf_counter()-start

    first, first_s = read(w//4, _retain=cache if hot else None)
    assert sum(a.nbytes for a in cache.values()) <= film_backend._PAN_ROWS_LIMIT
    second, pan_s = read(w//2, _reuse=cache if hot else None)
    assert not cache
    return first_s, pan_s, (sha256(first).digest(), sha256(second).digest())


def compare(source, folder):
    settings = dict(camera_input='AUTO', look='NONE', white_balance='CAMERA')
    reference = None
    times = {'full': [], 'preview': []}
    for mode in ('full', 'preview', 'preview', 'full'):
        file = folder / f'{mode}.exr'
        start = perf_counter()
        worker.process_image(dict(mode=mode, settings=settings.copy(), source=str(source), output=str(file)))
        times[mode].append(perf_counter()-start)
        current = readback(file)
        if reference is None:
            reference = current
        assert current == reference
    print('RAW_IO', source.suffix.lower(), reference[0], 'develop_s',
          {key: round(median(v), 4) for key, v in times.items()}, flush=True)
    reference_pixels = None
    samples = {False: [], True: []}
    for hot in (False, True, True, False, True, False, False, True):
        first, second, pixels = pan(folder / 'preview.exr', reference[0], hot)
        if reference_pixels is None:
            reference_pixels = pixels
        assert pixels == reference_pixels
        samples[hot].append((first, second))
    for hot, values in samples.items():
        print('RAW_IO reuse', hot, 'first_ms,pan_ms', [round(1000*median(xs), 2) for xs in zip(*values)],
              flush=True)


paths = sys.argv[sys.argv.index('--')+1:]
assert paths
for path in paths:
    with TemporaryDirectory(prefix='raw-preview-') as directory:
        compare(Path(path).resolve(strict=True), Path(directory))
print('PASS identical full-size float pixels, calibration, WB, meters and pan reads')
