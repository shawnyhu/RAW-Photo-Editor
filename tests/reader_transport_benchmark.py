# SPDX-License-Identifier: GPL-3.0-or-later
"""Time full-float Reader transport in an isolated installed Blender profile.

blender -b --offline-mode --python-exit-code 1 -P tests/reader_transport_benchmark.py

On Apple Silicon add -- --large-original to exercise the guarded full-size
Reader path with 7008x4672 RGB, including the real cache space check.

First load means a new Image ID, not a cold OS disk cache. Source preparation,
pixel checks and statistics are outside the timings. Only one EXR is kept.
"""
from contextlib import closing
from hashlib import sha256
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import catalog, raw_backend as raw


large = '--large-original' in sys.argv
WIDTH, HEIGHT = (7008, 4672) if large else (3600, 2400)


def source(folder, kind):
    """Generate gradients, fine texture and noise without a camera file."""
    jpeg = kind == 'jpeg'
    rng = np.random.default_rng(78)
    data = np.empty((HEIGHT, WIDTH, 3), np.uint8 if jpeg else np.uint16)
    x = np.linspace(0, 1, WIDTH, dtype=np.float32)
    for start in range(0, HEIGHT, 128):
        block = data[start:start+128]
        y = np.arange(start, start+len(block), dtype=np.float32)[:, None] / HEIGHT
        luma = .14 + .56*y + .18*np.sin(17*x + 3*y) + .04*np.sin(541*x - 79*y)
        for i, tint in enumerate((.12*x, .03, .12*(1-x))):
            noise = rng.standard_normal(luma.shape, dtype=np.float32)
            linear = np.clip(luma + tint + .008*noise, 0, 1)
            block[..., i] = np.rint(linear**(1/2.2)*255) if jpeg else np.rint(linear*16383)*4
    if jpeg:
        path = folder / 'input.jpg'
        spec = oiio.ImageSpec(WIDTH, HEIGHT, 3, oiio.UINT8)
        spec.attribute('CompressionQuality', 90)
        with closing(oiio.ImageOutput.create(str(path))) as output:
            assert output.open(str(path), spec) and output.write_image(data)
        pixels, name = raw.raster.read(str(path), for_resize=True)
        return pixels, dict(matrix=np.eye(3, dtype=np.float32), input_name=name)
    # Synthetic camera RGB after demosaicing, including out-of-gamut values.
    matrix = np.array([[1.58, -.38, -.14], [-.23, 1.35, -.12], [.03, -.26, 1.48]], dtype=np.float32)
    return data, dict(matrix=matrix, divisor=65535., input_name='Synthetic camera', wb=(5100., 4.))


def digest(image):
    assert image.is_float and tuple(image.size) == (WIDTH, HEIGHT)
    pixels = np.empty(WIDTH*HEIGHT*4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    assert np.isfinite(pixels).all()
    return sha256(pixels).hexdigest()


def measure(folder, kind, trial, codec, pixels, options):
    key = sha256(f'{kind}-{trial}-{codec}'.encode()).hexdigest()
    path = folder / (key + '.exr')
    request = dict(key=key, output=str(path))
    if large:
        from bl_ext.user_default.raw_photo_editor import reader_exchange
        settings = dict(camera_input='IMAGE' if kind == 'jpeg' else 'AUTO', preview=False)
        offer = dict(request, mode='preview', settings=settings, source='input.jpg' if kind == 'jpeg' else 'input.dng')
        budget = reader_exchange.offer(offer) if codec == 'none' else 0
        assert bool(budget) == (codec == 'none')
        options = dict(options, reader_budget=budget)
    start = perf_counter()
    raw._write_image(path, pixels, **options, fast_zip=True, temporary=not large and codec == 'none')
    written = perf_counter()
    image = catalog._cached_image(request)
    loaded = perf_counter()
    try:
        first = digest(image)
        image.buffers_free()
        assert not image.has_data
        restart = perf_counter()
        bound = catalog._cached_image(request, bound=image)
        reloaded = perf_counter()
        assert bound == image and digest(bound) == first
        with closing(oiio.ImageInput.open(str(path))) as reader:
            spec = reader.spec()
            assert spec.nchannels == 3 and spec.format == oiio.FLOAT
            assert spec.get_string_attribute('compression').partition(':')[0] == codec
        metadata = (raw.decode_metadata(path, include_source_edge=True),
                    raw.metering._read_exr(path), raw.metering._read_exr(path, film=True))
        print('PERF_READER_TRANSPORT', json.dumps(dict(
            source=kind, trial=trial, codec=codec, width=WIDTH, height=HEIGHT, file_bytes=path.stat().st_size,
            write_ms=round(1000*(written-start), 3), load_ms=round(1000*(loaded-written), 3),
            reload_ms=round(1000*(reloaded-restart), 3), rgba_sha256=first)), flush=True)
        return first, metadata
    finally:
        catalog._recent_images.remove(image.name)
        bpy.data.images.remove(image)
        path.unlink()


assert bpy.app.background
with TemporaryDirectory() as temp:
    if large:
        assert sys.platform == 'darwin'
    for kind in ('jpeg', 'camera_rgb'):
        pixels, options = source(Path(temp), kind)
        reference = None
        for trial, codec in enumerate(('zip', 'none', 'none', 'zip'), 1):
            if large:
                # Each request owns its marker. Don't let the next trial see it.
                with TemporaryDirectory(dir=temp, prefix='.refine-test-') as stage:
                    result = measure(Path(stage), kind, trial, codec, pixels, options)
            else:
                result = measure(Path(temp), kind, trial, codec, pixels, options)
            if reference is None:
                reference = result
            assert result == reference, (kind, trial, codec)
        del pixels
print('PASS Reader transport, identical Blender float RGBA and metering metadata', flush=True)
