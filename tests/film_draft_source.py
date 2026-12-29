# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with Blender's bundled Python, or blender -b -P tests/film_draft_source.py -- --installed."""
from contextlib import closing
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
import OpenImageIO as oiio

if '--installed' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import film_backend, spektrafilm_engine as engine
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    import film_backend
    import spektrafilm_engine as engine


def write(path, width, height, channels, red):
    pixels = np.full((height, width, channels), .25, dtype=np.float32)
    pixels[..., 0] = red
    if channels == 4:
        pixels[..., 3] = np.linspace(0, 1, width)
        pixels[..., :3] *= pixels[..., 3:4]
    spec = oiio.ImageSpec(width, height, channels, oiio.FLOAT)
    spec.attribute('compression', 'none')
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), spec) and writer.write_image(pixels)


def render(rgba, *, gain, **recipe):
    # Exercise in-place mutation across repeated EV, stock and alpha changes.
    rgba[..., :3] *= gain
    return rgba


def check(folder):
    source, other = folder / 'source.exr', folder / 'other.exr'
    destination = folder / 'result.exr'
    cache = {}
    reads = []
    open_image = oiio.ImageInput.open

    def reader(path):
        handle = open_image(path)
        if handle is None:
            return None
        proxy = Mock(wraps=handle)
        reads.append(proxy.read_image)
        return proxy

    def run(ev, gain, draft=True, use_cache=True):
        size = film_backend.process(source, destination, dict(gain=gain), draft=draft, raw_exposure=ev,
                                    draft_cache=cache if use_cache else None)
        with closing(open_image(str(destination))) as result:
            return size, result.read_image(format=oiio.FLOAT)

    with (patch.object(engine, 'render_rgba', side_effect=render),
          patch.object(oiio, 'ImageInput', open=reader)):
        for channels in (3, 4):
            write(source, 960, 480, channels, .1)
            for i, (ev, gain) in enumerate(((.25, 1.), (1., .8), (-.5, 1.4), (.25, 1.))):
                domain, pixels = run(ev, gain)
                assert reads[-1].call_count == int(i == 0)
                assert domain == (960, 480) and pixels.shape == (320, 640, 4)
                assert len(cache) == 1 and next(iter(cache.values())).nbytes <= 640*640*16
                np.testing.assert_array_equal(pixels, run(ev, gain, use_cache=False)[1])
            domain, full = run(.25, 1., draft=False)
            assert reads[-1].called and full.shape == (480, 960, 4)
            np.testing.assert_array_equal(full, run(.25, 1., draft=False, use_cache=False)[1])

        # Replace the file with the same size, dimensions and mtime.
        old = source.stat()
        write(other, 960, 480, 4, .8)
        os.utime(other, ns=(old.st_atime_ns, old.st_mtime_ns))
        assert other.stat().st_size == old.st_size
        other.replace(source)
        _, changed = run(.25, 1.)
        assert reads[-1].called and not np.array_equal(changed, pixels)
        np.testing.assert_array_equal(changed, run(.25, 1., use_cache=False)[1])
        with (patch.object(film_backend, 'source_id', side_effect=[film_backend.source_id(source), None]),
              np.testing.assert_raises(OSError)):
            run(0., 1.)
        assert not cache
        run(0., 1.)
        source.write_bytes(b'corrupt')
        with np.testing.assert_raises(OSError):
            run(0., 1.)
        write(source, 256, 96, 3, .5)
        for _ in range(2):
            assert run(0., 1.)[1].shape == (96, 256, 4) and reads[-1].called
    print('PASS one reduced draft input, exact RGB/RGBA and EV, fresh full scans and replaced source')


with TemporaryDirectory() as folder:
    check(Path(folder))
