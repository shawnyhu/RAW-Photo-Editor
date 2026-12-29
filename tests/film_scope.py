# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender. Exercise bounded scopes against real float EXR readback."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import catalog, film_scope, levels_math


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
    film_scope.receive(image, dest, path, '0' * 64)
    assert film_scope.lookup(image) is None
    film_scope.receive(image, dest, path, digest)
    sample = film_scope.lookup(image)
    assert sample is not None and not sample.values.flags.writeable
    real = np.empty(w*h*4, dtype=np.float32)
    image.pixels.foreach_get(real)
    reference = levels_math.analyze(real.reshape(h, w, 4))
    assert sample.count == reference.count and (sample.low, sample.high) == (reference.low, reference.high)
    assert sample.rgb.tobytes() == reference.rgb.tobytes()
    return image, dest


with TemporaryDirectory() as root:
    folder = Path(root)
    for i in range(5):
        image, dest = exercise(folder, 979 if not i else 29, 687 if not i else 31, i)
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
