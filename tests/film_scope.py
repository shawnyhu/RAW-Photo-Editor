# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender. Exercise bounded scopes against real float EXR readback."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import catalog, film_backend, film_reuse, film_scope, levels_math


def check_measured(folder):
    """Match the legacy bottom-up byte stream, including exact RGB bounds."""
    path = folder / 'measured.rgb'
    rng = np.random.default_rng(237)

    def check(pixels, fast):
        before = pixels.tobytes()
        expected = film_scope.write(path, pixels)
        data = path.read_bytes()
        measured = []
        film_backend._validate_output(pixels, None, bounds=measured)
        assert bool(measured) == fast
        if fast:
            with patch.object(levels_math, 'analyze', side_effect=AssertionError('second scan')):
                digest = film_scope.write_opaque(path, pixels, measured)
            assert path.read_bytes() == data and digest == expected == sha256(data).hexdigest()
        assert pixels.tobytes() == before

    # Odd and prime dimensions, one-pixel strips, partial batches, and
    # ranges where including opaque alpha would produce the wrong endpoint.
    for w, h, low, high in ((1, 1, 1., 1.), (1, 127, 1.2, 4.), (1001, 999, .1, .9),
                            (2017, 611, -.4, .7), (1003, 1399, -1., 2.)):
        rgba = rng.random((h, w, 4), dtype=np.float32) * (high - low) + low
        rgba[..., 3] = 1
        rgba[0, 0, 0], rgba[-1, -1, 2] = low, high
        check(rgba, True)
    check(rgba[::-1, ::2], False)
    rgba = np.ones((129, 13, 4), dtype=np.float32)
    rgba[0, 0, 0] = 0.
    check(rgba, True)
    rgba[64, 2, 1] = -0.
    check(rgba, False)
    for invalid in (np.nan, np.inf, -np.inf):
        rgba[-1, -1, 2] = invalid
        bounds = []
        try:
            film_backend._validate_output(rgba, None, bounds=bounds)
        except RuntimeError:
            assert not bounds
        else:
            raise AssertionError('Invalid output accepted after a signed-zero tie')
    print('PASS measured scope matches reference bytes, opaque extrema and signed-zero fallback')


def check_scope_hash(image, dest, path, digest):
    # 999,999 pixels at stride three fill the largest complete RGB payload.
    data = path.read_bytes()
    assert len(data) == film_scope._HEADER.size + (1_000_000 // 3) * 12
    assert sha256(data).hexdigest() == digest
    stats = {}
    assert film_scope._scope_digest(data, stats) == digest
    if sys.platform in {'win32', 'darwin'}:
        assert stats['hash_provider'] == 'system'
    for fallback in (None, lambda address, size: None):
        with patch.object(film_reuse, '_pixel_provider', return_value=fallback):
            assert film_scope._scope_digest(data) == digest

    # Flip a low bit in the range and then the samples, preserving size,
    # valid dimensions and finite floats. Neither may populate the cache.
    for offset in (8, len(data) - 4):
        with path.open('r+b') as stream:
            stream.seek(offset)
            stream.write(bytes([data[offset] ^ 1]))
        film_scope.receive(image, dest, path, digest)
        assert film_scope.lookup(image) is None
        path.write_bytes(data)

    # Measure only verification, on identical immutable bytes in both orders.
    reference, selected = [], []
    pair = [(lambda block: sha256(block).hexdigest(), reference), (film_scope._scope_digest, selected)]
    for order in (pair, pair[::-1], pair, pair[::-1]):
        for calculate, samples in order:
            start = perf_counter()
            result = calculate(data)
            samples.append((perf_counter() - start) * 1000)
            assert result == digest
    print('PERF_SCOPE_HASH', json.dumps(dict(
        bytes=len(data), trials=len(selected), provider=stats['hash_provider'],
        reference_ms=round(median(reference), 4), selected_ms=round(median(selected), 4))), flush=True)


def exercise(folder, w, h, index):
    rgba = np.random.default_rng(index).uniform(-.03, 2., size=(h, w, 4)).astype('f')
    rgba[..., 3] = 1.
    rgba[-1, -1, 0] = 9.
    path = folder / 'result.rgb'
    digest = film_scope.write(path, rgba)
    assert path.stat().st_size <= 4_000_016
    exr = folder / 'result.exr'
    writer = oiio.ImageOutput.create(str(exr))
    assert writer.open(str(exr), oiio.ImageSpec(w, h, 4, oiio.FLOAT))
    assert writer.write_image(rgba) and writer.close()
    key = sha256(exr.read_bytes()).hexdigest()
    dest = exr.rename(folder / (key + '.exr'))
    image = catalog._cached_image(dict(key=key, output=str(dest)))
    if index == 0:
        check_scope_hash(image, dest, path, digest)
    film_scope.receive(image, dest, path, '0' * 64)
    assert film_scope.lookup(image) is None
    film_scope.receive(image, dest, path, digest)
    sample = film_scope.lookup(image)
    assert sample is not None and not sample.values.flags.writeable and not sample.rgb.flags.writeable
    real = np.empty(w*h*4, dtype=np.float32)
    image.pixels.foreach_get(real)
    reference = levels_math.analyze(real.reshape(h, w, 4))
    assert sample.count == reference.count and (sample.low, sample.high) == (reference.low, reference.high)
    assert sample.rgb.tobytes() == reference.rgb.tobytes()
    return image, dest


with TemporaryDirectory() as root:
    folder = Path(root)
    check_measured(folder)
    for i in range(5):
        image, dest = exercise(folder, 1001 if not i else 29, 999 if not i else 31, i)
        if not i:
            first = image
    assert len(film_scope._recent) == 4 and film_scope.lookup(first) is None
    image.alpha_mode = 'STRAIGHT'
    assert film_scope.lookup(image) is None
    image.alpha_mode = 'PREMUL'
    with dest.open('ab') as stream:
        stream.write(b'!')
    assert film_scope.lookup(image) is None
    image, _ = exercise(folder, 35, 17, 6)
    image.pack()
    assert film_scope.lookup(image) is None
    image, _ = exercise(folder, 36, 17, 7)
    image.pixels[0] = 1.
    assert film_scope.lookup(image) is None
    film_scope.clear()
print('PASS Film scopes, EXR pixels, bounded history and invalidation')
