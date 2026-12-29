# SPDX-License-Identifier: GPL-3.0-or-later
"""Time synchronous EXR binding on installed Blender. Compare in separate profiles."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import film_node, film_preview, retouch_node


def write(folder, name, pixels):
    path = folder / (name + '.exr')
    h, w, channels = pixels.shape
    spec = oiio.ImageSpec(w, h, channels, oiio.FLOAT)
    spec.attribute('compression', 'zip:1')
    writer = oiio.ImageOutput.create(str(path))
    assert writer.open(str(path), spec) and writer.write_image(pixels) and writer.close()
    return path


def measure(folder):
    tree = bpy.data.node_groups.new('Bindings', 'CompositorNodeTree')
    film = tree.nodes.new(film_node.FILM_TYPE)
    mask = tree.nodes.new(retouch_node.TYPE)
    size = 1024, 640
    pixels = np.random.default_rng(117).uniform(0., 1., (*size[::-1], 3)).astype('f')
    job = SimpleNamespace(snapshot_dir=SimpleNamespace(name=folder))
    write(folder, 'result', pixels[::2, ::2].copy())
    jobs = [(node, name, write(folder, name, pixels)) for node, name in
            ((film, 'previous'), (film, 'current'), (mask, 'mask'))]
    images = []
    for args in jobs:
        image = film_preview._bind_result(*args)
        image.use_fake_user = True
        images.append(image)
    previous = images[0]

    def timed(index):
        images[index].buffers_free()
        start = perf_counter()
        image = film_preview._bind_result(*jobs[index])
        elapsed = (perf_counter() - start) * 1000
        assert image == images[index] and image.has_data
        return elapsed

    samples = []
    for _ in range(10):
        film_preview._bind_result(*jobs[0])
        film_preview._show_draft(film, job, size)
        previous.buffers_free()
        replace = timed(1)
        reloaded = previous.has_data
        film_node.apply_result(film, None)
        regular = timed(1)
        retouch_node.bind_preview(mask, None, None)
        samples.append((replace, regular, timed(2), reloaded))
    for field, values in zip(('replace_ms', 'film_ms', 'mask_ms', 'previous_reads'), zip(*samples)):
        value = sum(values) if field == 'previous_reads' else round(median(values), 3)
        print('BIND', field, value, 'n', len(values))


with TemporaryDirectory() as temp:
    measure(Path(temp))
