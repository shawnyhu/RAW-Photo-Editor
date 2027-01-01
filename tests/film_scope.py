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

from bl_ext.user_default.raw_photo_editor import catalog, film_reuse, film_scope, levels_math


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
