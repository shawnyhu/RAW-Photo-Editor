# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare opaque Film validation and histogram delivery in isolation.

Run python tests/film_scope_benchmark.py with NumPy and OpenImageIO installed.
One float32 frame at a time (up to 500 MiB) and two temporary 4 MB scopes.
Times start after native rendering. Ready means exact Auto bounds available
to publish a region. Total includes the scope hash and buffered file write.
Neither includes EXR transport, region copying, display or fixture checks.
"""
from pathlib import Path
import platform
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
import film_backend
import film_scope


def beta23(pixels, path):
    bounds = []
    start = perf_counter()
    # The opaque RGBA branch of beta.23 restored and checked 64 rows at a time.
    for y in range(0, len(pixels), 64):
        strip = pixels[y:y + 64]
        strip[..., 3] = 1
        if not np.isfinite(strip).all():
            raise RuntimeError('Spektrafilm returned invalid pixels')
    digest = film_scope.write(path, pixels, bounds=bounds)
    total = (perf_counter() - start) * 1000
    return total, total, bounds, digest


def beta24(pixels, path):
    bounds = []
    start = perf_counter()
    film_backend._validate_output(pixels, None, bounds=bounds)
    ready = perf_counter()
    digest = film_scope.write_opaque(path, pixels, bounds)
    end = perf_counter()
    return (ready - start) * 1000, (end - start) * 1000, bounds, digest


def compare(folder, width, height, hdr):
    pixels = np.random.default_rng(739).random((height, width, 4), dtype=np.float32)
    if hdr:
        pixels *= 2
        pixels -= .125
        bounds = [-.25, 2.]
    else:
        pixels *= .875
        pixels += .0625
        bounds = [.03125, .96875]
    pixels[..., 3] = 1
    # Both extrema are outside the bottom-up histogram sample.
    pixels[-1, 1, 0], pixels[-1, 2, 2] = bounds
    paths = {fn: folder / (fn.__name__ + '.rgb') for fn in (beta23, beta24)}
    times = {beta23: [], beta24: []}
    for trial, reverse in enumerate((False, False, True, True, False)):
        order = (beta24, beta23) if reverse else (beta23, beta24)
        results = {fn: fn(pixels, paths[fn]) for fn in order}
        assert results[beta23][2] == results[beta24][2] == bounds
        assert results[beta23][3] == results[beta24][3]
        assert paths[beta23].read_bytes() == paths[beta24].read_bytes()
        if trial:  # Discard one warm-up pair, then AB, BA, BA, AB.
            for fn in order:
                times[fn].append(results[fn][:2])
    print(f'{width}x{height} {"HDR" if hdr else "SDR"} bounds={bounds} scope bytes and digest match')
    for fn, samples in times.items():
        ready, total = zip(*samples)
        print(f'  {fn.__name__} median ready={median(ready):.2f} total={median(total):.2f} ms',
              'pairs:', ' '.join(f'{r:.2f}/{t:.2f}' for r, t in samples))


if __name__ == '__main__':
    print(platform.system(), platform.machine(), 'Python', platform.python_version(), 'NumPy', np.__version__)
    print('Opaque RGBA validation + scope only, four warm pairs (ready/total ms), no GPU or EXR')
    with TemporaryDirectory() as root:
        for size in ((3600, 2400), (7008, 4672)):
            for hdr in (False, True):
                compare(Path(root), *size, hdr)
