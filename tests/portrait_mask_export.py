# SPDX-License-Identifier: GPL-3.0-or-later
"""Retouch export warmup, exact triangle support and real two-person masks.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/portrait_mask_export.py
For an installed copy omit --factory-startup and append -- --installed.
"""
from contextlib import closing
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='photo_helpers')
effects = helpers['native_effects']
addon = import_module(effects.__package__)
worker = import_module('.worker', addon.__name__)
mask = import_module('.portrait_mask', addon.__name__)


def previous_mean(values, radius):
    """Padded row prefixes and transposed second pass used before beta.10."""
    n = 2*radius + 1
    for _ in range(2):
        work = np.pad(values.astype(np.float64), ((0, 0), (radius+1, radius)), mode='edge')
        np.cumsum(work, axis=1, out=work)
        values = ((work[:, n:] - work[:, :-n]) / n).astype(np.float32).T
    return values


def exact_prefixes():
    rng = np.random.default_rng(428)
    for h, w in ((1, 2048), (3, 1536), (31, 511), (32, 512), (33, 513), (64, 919),
                 (65, 1024), (129, 1365), (233, 2048), (2048, 677)):
        values = rng.uniform(-1., 1., (h, w)).astype(np.float32)
        for a in (values, values[::-1, ::-1], np.asfortranarray(values)):
            radius = max(2, round(max(h, w) / 180))
            expected = previous_mean(a, radius)
            actual = mask._mean(a, radius)
            assert not np.shares_memory(actual, a)
            assert actual.tobytes() == expected.tobytes(), (h, w, a.strides)
    print('PASS streaming vertical prefixes match the transposed filter across edges and strip boundaries')


def exact_filter():
    """Check the guided filter against the original, non-reusing equations."""
    rng = np.random.default_rng(221)
    for h, w in ((1, 1), (3, 13), (65, 211), (911, 518)):
        rgb = rng.random((h, w, 3), dtype=np.float32)
        probability = rng.random((h, w), dtype=np.float32)
        guide = rgb @ np.array([.2126, .7152, .0722], np.float32)
        radius = max(2, round(max(h, w) / 180))
        mean = previous_mean(guide, radius)
        base = previous_mean(probability, radius)
        variance = previous_mean(guide * guide, radius) - mean * mean
        covariance = previous_mean(guide * probability, radius) - mean * base
        a = covariance / (variance + .0025)
        b = base - a * mean
        reference = previous_mean(a, radius) * guide + previous_mean(b, radius)
        assert mask._refine(rgb, probability).tobytes() == reference.tobytes()
    print('PASS guided filter identical float32 planes')


def exact_decode(folder):
    rng = np.random.default_rng(223)
    for channels in (3, 4):
        source = folder / f'portrait-{channels}.exr'
        pixels = rng.uniform(-.1, 1.2, (73, 2053, channels)).astype(np.float32)
        assert oiio.ImageBuf(pixels).write(str(source), oiio.FLOAT)
        with patch.object(mask, '_read_for_resize', wraps=mask._read_for_resize) as read:
            actual, *shape = mask._analysis_pixels(source)
            read.assert_called_once()
        with patch.object(mask, '_read_for_resize'):
            reference, *expected = mask._analysis_pixels(source)
        assert shape == expected and actual.tobytes() == reference.tobytes()
    print('PASS local scanline EXR read matches lazy RGB and RGBA triangle resize')


def exact_regions():
    rng = np.random.default_rng(73)
    for h, w, H, W in ((1, 7, 1, 301), (23, 1, 517, 1), (35, 51, 36, 53),
                       (77, 113, 159, 234), (31, 55, 403, 721)):
        pixels = np.zeros((h, w, 3), np.float32)
        for case in ('empty', 'first', 'last', 'partial', 'interior', 'distant', 'dense'):
            pixels.fill(0)
            if case == 'first':
                pixels[0, 0, 0] = 1
            elif case == 'last':
                pixels[-1, -1, 2] = 2**-12
            elif case == 'partial':
                pixels[:5, -7:, 1] = .7
            elif case == 'interior':
                pixels[h//2, w//2, 2] = .3
            elif case == 'distant':
                pixels[h//3, w//5, 0] = .4
                pixels[2*h//3, 4*w//5, 1] = .8
                pixels[h//4, w//2, 2] = .1
            elif case == 'dense':
                pixels[:] = rng.random(pixels.shape, dtype=np.float32)
            src = oiio.ImageBuf(pixels)
            roi = mask._mask_roi(*pixels.transpose(2, 0, 1), W, H)
            assert (roi is None) == (case == 'empty')
            if case == 'interior' and min(w, h) > 5:
                assert roi.width < W and roi.height < H
            for fmt in (oiio.FLOAT, oiio.HALF):
                spec = oiio.ImageSpec(W, H, 3, fmt)
                full, local = oiio.ImageBuf(spec), oiio.ImageBuf(spec, True)
                assert oiio.ImageBufAlgo.resize(full, src, filtername='triangle')
                if roi is not None:
                    assert oiio.ImageBufAlgo.resize(local, src, filtername='triangle', roi=roi)
                assert full.get_pixels(fmt).tobytes() == local.get_pixels(fmt).tobytes(), (case, w, h, fmt)
    print('PASS exact FLOAT and HALF mask enlargement including thin images, edges and distant regions')


def worker_setup(folder):
    bpy.context.scene.blender_raw.owner = True
    photo, scene = helpers['make_photo'](folder, 'warmup', np.ones((33, 71, 4), np.float32))
    effect = effects.create_effect(scene, addon.retouch_node.TYPE)
    node = effects.effect_node(effect)
    item = dict(name=photo.name, uid=photo.uid, path=str(folder / 'out.exr'))
    report = folder / 'events.jsonl'
    req = dict(items=[item], report=str(report), bindings={}, format_override='', staging=str(folder))
    prepare = mask.prepare_sessions
    threads = []

    def record():
        threads.append(prepare())
        return threads[-1]

    def fail_decode(*args, **kwargs):
        assert len(threads) == expected
        raise RuntimeError('deliberate decode failure')

    mask._session.cache_clear()
    with (patch.object(mask, 'prepare_sessions', side_effect=record),
          patch.object(addon.catalog, 'ensure_full', side_effect=fail_decode),
          patch.object(worker.traceback, 'print_exc'),
          addon.spektrafilm_engine.export_session() as batch):
        for selection, smoothing, low_memory, expected in (
                ('AUTO', 0, False, 0), ('COLOR', 8, False, 0),
                ('AUTO', 8, True, 0), ('AUTO', 8, False, 1)):
            node.selection, node.smoothing = selection, smoothing
            worker._export_items(dict(req, low_memory=low_memory), addon, batch)
            outcome = json.loads(report.read_text(encoding='utf-8').splitlines()[-1])
            assert outcome.get('error') == 'deliberate decode failure', outcome
    assert len(threads) == 1 and not threads[0].is_alive()
    assert mask._session.cache_info().currsize == 3 and prepare() is None
    print('PASS isolated model setup joins on failure and skips unused, color, low-memory and warm paths')


def multiple_faces(folder):
    fixture = oiio.ImageBuf(str(Path(__file__).with_name('fixtures') / 'astronaut.png'))
    rgb = fixture.get_pixels(oiio.FLOAT)
    pair = mask.portrait_faces.resize(np.concatenate([rgb, rgb], axis=1), 1152, 2304)
    linear = np.where(pair <= .04045, pair / 12.92, ((pair + .055) / 1.055) ** 2.4)
    source = folder / 'pair.exr'
    assert oiio.ImageBuf(linear).write(str(source), oiio.FLOAT)

    def analyze(path):
        mask.process(source, path)
        with closing(oiio.ImageInput.open(str(path))) as image:
            spec = image.spec()
            assert spec.get_int_attribute('retouch:faces') == 2
            assert (spec.width, spec.height) == (2304, 1152)
            data = image.read_image(format=oiio.HALF)
            assert data.any() and np.isfinite(data).all()
            return sha256(data).hexdigest(), spec.get_string_attribute('retouch:people')

    # First use the sessions created on the worker thread. Compare against
    # fresh, synchronous model loading and the original full-frame resize.
    candidate = analyze(folder / 'candidate.exr')
    mask._session.cache_clear()
    with (patch.object(mask, '_mask_roi', return_value=oiio.ROI()),
          patch.object(mask, '_mean', previous_mean),
          patch.object(mask, '_read_for_resize')):
        reference = analyze(folder / 'full.exr')
    assert candidate == reference
    print('PASS two-person mask and geometry identical', candidate[0])


exact_prefixes()
exact_filter()
exact_regions()
with TemporaryDirectory(prefix='photo-mask-export-') as tmp:
    exact_decode(Path(tmp))
    worker_setup(Path(tmp))
    multiple_faces(Path(tmp))
print('PORTRAIT_MASK_EXPORT_PASS')
