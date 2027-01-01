# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender. Add -- --real-film for the actual Production scan worker."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    film_backend, film_preview, film_reuse, film_scope, film_session, film_tile, levels_math, spektrafilm_engine,
)


SIZE = (218, 173)
BOX = (12, 0, 205, 153)


def request(folder, **changes):
    data = dict(name='region-' + uuid4().hex, size=SIZE, box=BOX, levels='auto')
    data.update(changes)
    film_session.publish(folder / 'region.json', data)
    return folder / (data['name'] + '.npy')


def read(path):
    with closing(oiio.ImageInput.open(str(path))) as reader:
        return reader.read_image(format=oiio.FLOAT)


def expected(pixels, box, levels):
    # Compute the reference on the whole frame before cropping. The test
    # deliberately puts its darkest and brightest colors outside the box.
    x, y, right, top = box
    if levels == 'auto':
        rgb = pixels[..., :3]
        bounds = levels_math.auto_points(float(rgb.min()), float(rgb.max()))
        if bounds:
            pixels = levels_math.apply(pixels, *bounds)
    elif levels:
        pixels = pixels.copy()
        for channel in range(3):
            pixels[..., channel] = np.interp(pixels[..., channel], np.float32(levels), [0., .25, .5, .75, 1.])
    result = pixels[::-1][y:top, x:right].copy()
    for axis, (start, end, extent) in enumerate(zip(box[:2], box[2:], SIZE)):
        ramp = np.linspace(0, 1, min(film_tile.FEATHER, end-start), dtype='f')
        channel = result[..., 3] if axis == 0 else result[..., 3].T
        if start:
            channel[:, :len(ramp)] *= ramp
        if end != extent:
            channel[:, -len(ramp):] *= ramp[::-1]
    return result


def check_pixels(path, image):
    array = np.load(path, allow_pickle=False)
    assert array.dtype == np.float32 and array.shape == image.shape
    assert array.flags.c_contiguous
    np.testing.assert_array_equal(array.view("u4"), image.view("u4"))
    path.unlink()


def exercise(folder, pixels):
    target, hint = folder / 'result.exr', folder / 'region.json'
    original = pixels.tobytes()
    width, height = SIZE

    def process(opaque=True, **kwargs):
        settings = dict(interactive=True, receipt={}, scope={}, timings={}, region=hint)
        settings.update(kwargs)
        with patch.object(film_backend, '_render_pixels', return_value=(pixels, SIZE, opaque)):
            assert film_backend.process(None, target, {}, **settings) == SIZE
        assert pixels.tobytes() == original and read(target).tobytes() == original
        return settings

    normal = process()
    for box, levels in ((BOX, 'auto'), ((0, 12, 137, height), None),
                        (BOX, (0., .2, .4, .65, 1.)), ((0, 2, width, 3), 'auto')):
        output = request(folder, box=box, levels=levels)
        # Only the private region may be changed. The EXR is still unwritten.
        target.unlink()
        publish = film_session._publish_region

        def before_exr(*args):
            result = publish(*args)
            assert output.exists() and not target.exists()
            return result

        with (patch.object(levels_math, 'analyze', wraps=levels_math.analyze) as analyze,
              patch.object(film_session, '_publish_region', side_effect=before_exr)):
            settings = process()
            analyze.assert_called_once()
        assert settings['scope'] == normal['scope']
        assert settings['timings']['region_pixels'] == (box[2]-box[0]) * (box[3]-box[1])
        check_pixels(output, expected(pixels, box, levels))
    print('PASS bottom-up row order, boundary and single-row crops, manual/auto/no Levels, exact RGBA, feather and one full scope')

    output = request(folder)
    with patch.object(film_scope, 'write', side_effect=OSError('disk full')):
        assert process()['scope'] == {}
    with patch.object(film_session, 'disk_usage') as storage:
        storage.return_value.free = 1 << 20
        assert process()['scope'] == normal['scope']
        storage.assert_called_once_with(folder)
    with patch.object(np, 'save', side_effect=OSError('disk full')):
        assert process()['scope'] == normal['scope']
    process(scope=None)
    process(opaque=False)
    process(temporary=True)
    process(draft=True)
    process(interactive=False)
    process(receipt=None)
    assert not output.exists()
    for changes in (dict(name='../outside'), dict(size=(height, width)), dict(box=(0, 0, width, height)),
                    dict(box=(-1, 0, 50, 80)),
                    dict(box=(0, 0, width+1, 80)), dict(box=(0., 0, width, height)), dict(levels=[1, 0])):
        request(folder, **changes)
        process()
    for corrupt in (b'{"invalid"', b'[]', b'x' * 4097):
        hint.write_bytes(corrupt)
        process()
    # Check the limits without allocating a large backing buffer.
    for width, height, box in ((4000, 6010, BOX), (4000, 3200, (0, 0, 2000, 1501))):
        flat = np.broadcast_to(pixels[0, 0], (height, width, 4))
        request(folder, size=(width, height), box=box, levels=None)
        assert not film_session._publish_region(hint, flat, None)
    # A large, already-painted scan may copy an exact small region.
    # Broadcast so even a 33 MP boundary test cannot allocate a full frame.
    for width, height, box, accept in ((6048, 4032, BOX, True), (6000, 5501, BOX, False),
                                       (6048, 4032, (0, 0, 1501, 1000), False)):
        flat = np.broadcast_to(pixels[0, 0], (height, width, 4))
        output = request(folder, size=(width, height), box=box, levels=None, painted_large=True)
        assert bool(film_session._publish_region(hint, flat, None)) == accept
        if accept:
            assert np.array_equal(np.load(output)[60, 60], flat[0, 0])
            output.unlink()
    assert not list(folder.glob('*.npy'))
    assert not (folder.parent / 'outside.npy').exists()
    assert {p.name for p in folder.iterdir()} == {'region.json', 'result.exr', 'result.rgb'}
    print('PASS absent or corrupt input, failed publication, alpha, draft and export bypass')


def measured(folder, pixels):
    """Exercise the actual read, validate, crop, EXR and scope order without a GPU."""
    source, target = folder / 'source.exr', folder / 'result.exr'
    assert oiio.ImageBuf(pixels).write(str(source), oiio.FLOAT)
    original = pixels.tobytes()
    expected_scope = film_scope.write(folder / 'reference.rgb', pixels)
    output = request(folder)
    scope = {}
    write = film_scope.write_opaque

    def after_region(*args):
        assert output.is_file()
        return write(*args)

    with (patch.object(spektrafilm_engine, 'render_rgba', return_value=pixels),
          patch.object(film_reuse, 'identify'),
          patch.object(levels_math, 'analyze', side_effect=AssertionError('second scan')),
          patch.object(film_scope, 'write_opaque', side_effect=after_region) as observed):
        assert film_backend.process(source, target, {}, interactive=True, raw_exposure=0.,
                                    receipt={}, scope=scope, region=folder / 'region.json') == SIZE
        observed.assert_called_once()
    assert scope == {'digest': expected_scope}
    assert (folder / 'result.rgb').read_bytes() == (folder / 'reference.rgb').read_bytes()
    assert pixels.tobytes() == read(target).tobytes() == original
    check_pixels(output, expected(pixels, BOX, 'auto'))
    print('PASS native crop before scope sampling with unchanged full-frame auto levels and float EXR')


def diagnostics(source, pixels):
    # Older bridges may expose a subset of the thread-local counters.
    lib = SimpleNamespace(photo_film_last_command_ms=Mock(return_value=20.5),
                          photo_film_last_gpu_ms=Mock(return_value=0.),
                          photo_film_last_setup_ms=Mock(return_value=float('nan')),
                          photo_film_last_memory_mode=Mock(return_value=1),
                          photo_film_last_scratch_allocated_bytes=Mock(return_value=2**33))
    system = SimpleNamespace(platform='darwin')
    with (patch.object(spektrafilm_engine, 'sys', system),
          patch.object(spektrafilm_engine, '_library', return_value=lib) as library,
          patch.object(spektrafilm_engine, 'render_rgba', return_value=pixels)):
        film_backend._render_pixels(source, {}, raw_exposure=0.)
        library.assert_not_called()
        stats = {}
        film_backend._render_pixels(source, {}, raw_exposure=0., timings=stats)
        assert {k: v for k, v in stats.items() if k.startswith('metal_')} == dict(
            metal_command_ms=20.5, metal_gpu_ms=0., metal_mode=1, metal_scratch_allocated_bytes=2**33)
        with spektrafilm_engine.export_session() as batch, patch.object(film_reuse, 'read', return_value=pixels):
            batch.scans = ('cached',)
            film_backend._render_pixels(source, {}, raw_exposure=0., timings={}, reuse=True)
            assert batch.scan_hits == 1
        system.platform = 'win32'
        film_backend._render_pixels(source, {}, raw_exposure=0., timings={})
        library.assert_called_once_with()
    print('PASS optional Metal diagnostics only for measured native calls on Mac')


def real(folder, pixels):
    image = folder / 'source.exr'
    assert oiio.ImageBuf(pixels).write(str(image), oiio.FLOAT)
    worker = film_preview.warm_session()
    recipe = dict(film='fujifilm_eterna_250', grain=True, grain_model=1, halation=False, frame=1.)
    try:
        frames = []
        for i in range(2):
            work = folder / str(i)
            work.mkdir()
            if i:
                replaced = request(work, box=(0, 20, 120, 156))
                output = request(work)
            film_session.publish(worker.folder / 'next.json', dict(
                folder=str(work), source=str(image), recipe=recipe, draft=False, exposure=0.,
                native_scan='same-photo', levels_scope=True, verify_cache=str(folder), measure=True))
            deadline = time.monotonic() + 120
            while not (work / 'done.json').is_file():
                assert worker.process.poll() is None and time.monotonic() < deadline
                time.sleep(.02)
            result = json.loads((work / 'done.json').read_text())
            assert result.get('created') == 1 and result['reused'] == i, result
            proof = json.loads((work / 'result.verified').read_text())
            assert proof['scope'] == sha256((work / 'result.rgb').read_bytes()).hexdigest()
            rgba = read(work / 'result.exr')
            frames.append((rgba.tobytes(), proof['scope']))
            if i:
                assert not replaced.exists() and result['timings']['region_pixels'] == (BOX[2]-BOX[0]) * (BOX[3]-BOX[1])
                check_pixels(output, expected(rgba, BOX, 'auto'))
            else:
                assert 'region_pixels' not in result['timings']
        assert frames[0] == frames[1]
        print('PASS native Eterna 250 Production, latest crop, unchanged whole-frame floats and scope')
    finally:
        film_preview._stop()


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    pixels = np.random.default_rng(631).uniform(.18, .65, (*SIZE[::-1], 4)).astype('f')
    pixels[..., 3] = 1.
    pixels[0, 0, :2] = [.13, .81]
    (root / 'cases').mkdir()
    exercise(root / 'cases', pixels)
    (root / 'measured').mkdir()
    measured(root / 'measured', pixels)
    diagnostics(root / 'measured' / 'source.exr', pixels)
    if '--real-film' in sys.argv:
        real(root, pixels)
