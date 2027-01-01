# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --offline-mode --python-exit-code 1 -P tests/film_tile.py -- --installed --real-film"""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import Mock, patch

import numpy as np
import OpenImageIO as oiio

if '--installed' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import (
        film_backend, film_session, film_tile, levels_math, spektrafilm_engine as engine)
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    import film_backend
    import film_session
    import film_tile
    import levels_math
    import spektrafilm_engine as engine


RECIPE = dict(film='kodak_portra_400', grain=False, halation=False, frame=1.,
              parameters=dict(process=0, filmFormat=4),
              effects=dict(scannerEnabled=False, dirCouplersDiffusionUm=20.,
                           dirCouplersDiffusionTailUm=200., dirCouplersDiffusionTailWeight=.06))


def policy():
    size, span = (7008, 4672), (911.5, 551.25)
    recipe = deepcopy(RECIPE)
    shape = None
    for center in ((.5, .5), (.85, .35), (0., 0.), (1., 1.)):
        tile = film_tile.plan(recipe, size, center, span)
        assert tile and tile['recipe']['_draft'] and recipe == RECIPE
        x, y, end_x, end_y = tile['box']
        l, b, r, t = tile['padded']
        assert 0 <= l <= x < end_x <= r <= size[0]
        assert 0 <= b <= y < end_y <= t <= size[1]
        assert shape is None or (r-l, t-b) == shape
        shape = (r-l, t-b)
        for d, c, s, lo, hi, a, z in zip(size, center, span, (x, y), (end_x, end_y), (l, b), (r, t)):
            assert lo <= max(0, c*d - s/2 - film_tile.FEATHER)
            assert hi >= min(d, c*d + s/2 + film_tile.FEATHER)
            radius = 3 * 2.7684 * 200 * max(size) / 35000
            assert a == 0 or lo-a >= radius
            assert z == d or z-hi >= radius
        if film_tile._METAL:
            assert tile['recipe']['_tile'] == (*size, l, size[1] - t)
            assert tile['recipe']['effects'] == recipe['effects']
            continue
        for key in ('dirCouplersDiffusionUm', 'dirCouplersDiffusionTailUm'):
            np.testing.assert_allclose(tile['recipe']['effects'][key] * max(shape), recipe['effects'][key] * max(size))
    for bad in ({'grain': True}, {'halation': True}, {'engine': 'other'},
                {'parameters': {'enlargerScale': 2}}, {'parameters': {'enlargerOffsetXPercent': .25}},
                {'effects': {'cameraDiffusionEnabled': True}}, {'effects': {'printDiffusionEnabled': True}},
                {'effects': {'scannerEnabled': True}}, {'parameters': {'filmFormat': -1}}):
        assert film_tile.plan(bad, size, (.5, .5), span) is None
    for center, field in (((.5, .5), size), ((.5, .5), (0., 1.)), ((float('nan'), .5), span), ((2., 2.), span)):
        assert film_tile.plan(recipe, size, center, field) is None
    limited = dict(effects=dict(dirCouplersDiffusionUm=50., dirCouplersDiffusionTailWeight=0.))
    adjusted = film_tile.plan(limited, size, (.5, .5), span)
    assert adjusted['recipe']['effects']['dirCouplersDiffusionUm'] == (50. if film_tile._METAL else 100.)
    radius = film_tile._grain_radius
    stock = dict(grainParticleAreaUm2=.32, grainParticleScale=(1., 1.3, .5),
                 grainParticleScaleLayers=(1., .4, .25))
    assert radius(stock, 9.7) == 16 and radius({}, 9.7) == 64
    assert radius(dict(stock, grainSublayersEnabled=False), 9.7) == 64
    assert radius(dict(stock, grainMicroStructure=(4., 30.)), 9.7) == 64
    assert radius(dict(stock, grainBlurDyeCloudsUm=10.), 1.) == 64
    for pitch in (.6, 1., 2., 5., 9.7, 16., 31.):
        for amount in (.01, .3, 1., 2., 5.):
            params = dict(stock, grainParticleAreaUm2=amount)
            for share in (0., 1e-10, .01, .4, 1.):
                count = max(.001, pitch**2 * share / (amount * 1.3))
                sigma = np.sqrt(max(1.e-6, share * 17) / count)
                assert radius(params, pitch) >= min(64, np.ceil(3 * sigma))
    # The Vulkan radius bound applies only when the unchanged native
    # grain recipe carries the full-image origin through the crop.
    for dims in ((3600, 2400), (7008, 4672), (4672, 7008)):
        sigma = 2.7684 * 200 * max(dims) / 35000
        saved = int(np.ceil(4 * sigma)) - min(256, int(np.ceil(3 * sigma)))
        for center in ((.5, .5), (.01, .98), (.99, .02)):
            for grain in (False, True):
                r = dict(recipe, grain=grain, grain_model=1)
                with patch.object(film_tile, '_VULKAN', False), patch.object(film_tile, '_METAL', False):
                    base = film_tile.plan(r, dims, center, span)
                with patch.object(film_tile, '_VULKAN', True), patch.object(film_tile, '_METAL', False):
                    bounded = film_tile.plan(r, dims, center, span)
                assert bounded['box'] == base['box']
                if not grain:
                    assert bounded == base
                    continue
                x, y, right, top = bounded['padded']
                l, b, rr, tt = base['padded']
                assert (rr-l-right+x, tt-b-top+y) == (2*saved, 2*saved)
                assert bounded['recipe']['_tile'] == (*dims, x, dims[1] - top)
                assert bounded['recipe']['effects'] == r['effects']
    for dims in ((3600, 2400), (4115, 2743), (2743, 4115)):
        for center in ((0., 0.), (.13, .24), (.5, .5), (.51, .49), (1., 1.)):
            for grain in (False, True):
                r = dict(recipe, grain=grain, grain_model=1)
                with patch.object(film_tile, '_VULKAN', False), patch.object(film_tile, '_METAL', False):
                    base = film_tile.plan(r, dims, center, span)
                with patch.object(film_tile, '_VULKAN', False), patch.object(film_tile, '_METAL', True):
                    aligned = film_tile.plan(r, dims, center, span)
                x, y, right, top = base['padded']
                l, b, rr, tt = aligned['padded']
                assert aligned['box'] == base['box']
                assert 0 <= l <= x < right <= rr <= dims[0] and 0 <= b <= y < top <= tt <= dims[1]
                assert l % 16 == (dims[1] - tt) % 16 == 0
                assert rr == dims[0] or rr % 16 == 0
                assert not b or (dims[1] - b) % 16 == 0
                assert (rr-l) - (right-x) <= 30 and (tt-b) - (top-y) <= 30
                assert aligned['recipe']['_tile'] == (*dims, l, dims[1] - tt)
                assert aligned['recipe']['effects'] == r['effects']
    with patch.object(film_tile, '_METAL', True):
        # 767 squared fits the old 60% limit. Its expanded support does not.
        flat = dict(effects=dict(dirCouplersAmount=0.))
        assert film_tile.plan(flat, (1000, 1000), (.5, .5), (670, 670)) is None
    print('PASS ROI guards, feather, pan reuse, DIR support and compensation', flush=True)


def window_reads(folder):
    # Probe extreme widths without allocating full-width panoramic images.
    for width, channels, compression, step in (
        (4095, 3, 'zip', 128), (4096, 3, 'zip:1', 256), (7008, 3, 'zip', 240),
        (7008, 4, 'zip', 176), (7008, 4, 'zips', 128), (7008, 4, 'none', 128),
        (81920, 4, 'zip', 16), (81921, 4, 'zip', 15), (1310720, 4, 'zip', 1),
    ):
        spec = oiio.ImageSpec(width, 621, channels, oiio.FLOAT)
        spec.attribute('compression', compression)
        spec.y = -67
        for offset in (0, 1, 15, 17):
            intervals = list(film_backend._window_strips(spec, spec.y+offset, 600))
            assert intervals[1][1] - intervals[1][0] == step
            end = 0
            for a, b in intervals:
                assert a == end < b and (b-a) * width * channels * 4 <= 20 << 20
                if b < 600 and step >= 16 and compression in {'zip', 'zip:1'}:
                    assert (offset + b) % 16 == 0
                end = b
            assert end == 600
    with np.testing.assert_raises(ValueError):
        list(film_backend._window_strips(oiio.ImageSpec(1310721, 1, 4, oiio.FLOAT), 0, 1))

    path = str(folder / 'strips.exr')
    for width, channels, compression in ((4096, 3, 'zip:1'), (273, 4, 'zip'), (253, 4, 'none')):
        height = 357
        spec = oiio.ImageSpec(width, height, channels, oiio.FLOAT)
        spec.attribute('compression', compression)
        spec.x = spec.full_x = -19
        spec.y = spec.full_y = -57
        data = np.random.default_rng(18).random((height, width, channels), dtype=np.float32)
        data[::3, :, 0] = -0.
        data[::5, :, 2] = 10.
        with closing(oiio.ImageOutput.create(path)) as writer:
            assert writer.open(path, spec)
            assert writer.write_image(data)
        with closing(oiio.ImageInput.open(path)) as reader:
            actual = reader.spec()
            assert (actual.x, actual.y) == (spec.x, spec.y)
            for bottom, top in ((0, height-11), (13, height), (79, 80)):
                tile = dict(size=(width, height), padded=(33, bottom, 217, top))
                result = film_backend._read_window(reader, actual, tile)
                expected = data[height-top:height-bottom, 33:217]
                np.testing.assert_array_equal(result.view('u4'), expected.view('u4'))
            # Reuse only ungraded sensor rows. Mutating the first crop
            # must not affect the second, even where both crops overlap.
            retained = {}
            first = dict(size=(width, height), padded=(0, 7, 129, 307), _retain=retained)
            second = dict(size=(width, height), padded=(101, 7, 229, 307), _reuse=retained)
            film_backend._read_window(reader, actual, first)[:] = -1.
            assert 0 < sum(row.nbytes for row in retained.values()) <= film_backend._PAN_ROWS_LIMIT
            actual_pan = film_backend._read_window(Mock(read_scanlines=Mock(
                side_effect=AssertionError('horizontal pan re-read cached rows'))), actual, second)
            assert not retained
            expected = data[height-307:height-7, 101:229]
            np.testing.assert_array_equal(actual_pan.view('u4'), expected.view('u4'))
            with patch.object(film_backend, '_PAN_ROWS_LIMIT', width * channels * 4 * 128):
                film_backend._read_window(reader, actual, first)
                assert sum(v.nbytes for v in retained.values()) <= film_backend._PAN_ROWS_LIMIT
                moved = dict(second, padded=(101, 6, 229, 306))
                actual_pan = film_backend._read_window(reader, actual, moved)
                assert not retained
                np.testing.assert_array_equal(actual_pan.view('u4'), data[height-306:height-6, 101:229].view('u4'))
        del data
    print('PASS bounded ZIP scanlines, warm horizontal pan, shifted rows, negative EXR origin and float32 bits', flush=True)


def chart(path, size, channels):
    width, height = size
    pixels = np.empty((height, width, channels), np.float32)
    pixels[..., 0] = np.linspace(.02, .82, width)
    pixels[..., 1] = np.linspace(.07, .57, height)[:, None]
    pixels[..., 2] = .15
    pixels[::17, ::13, 2] = .9
    if channels == 4:
        pixels[..., 3] = 1.
        pixels[:, ::3, 3] = .375
        pixels[::7, :, 3] = 0.
        pixels[..., :3] *= pixels[..., 3:]
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), oiio.ImageSpec(width, height, channels, oiio.FLOAT))
        assert writer.write_image(pixels)


def reference(source, output, ev):
    film_backend.process(source, output, RECIPE, raw_exposure=ev)
    with closing(oiio.ImageInput.open(str(output))) as reader:
        return reader.read_image(format=oiio.FLOAT)[::-1]


def display_rows():
    # The visible rectangle skips padding on both sides and has a negative
    # row stride. Compare all channels and padding against the RGB-only path.
    rng = np.random.default_rng(27)
    plan = dict(size=(357, 205), box=(0, 0, 357, 205))
    for low, high in ((0., 1.), (.15783, .78364), (-.385, 1.375), (0., 1.2e-38)):
        pixels = rng.random((209, 399, 4), dtype=np.float32)
        pixels[..., :3] *= high
        pixels[::3, ::7, 0] = -0.
        pixels[..., 3] = 1.
        expected = pixels.copy()
        rgb = expected[206:1:-1, 18:375, :3]
        points = levels_math.even_points(low, high)
        with np.errstate(over='raise', invalid='raise'):
            rgb -= low
            rgb /= high - low
            np.clip(rgb, 0., 1., out=rgb)
            with patch.dict(sys.modules, film_tile=film_tile, levels_math=levels_math):
                assert film_session._display_pixels(pixels[206:1:-1, 18:375], plan, points)
        np.testing.assert_array_equal(pixels.view('u4'), expected.view('u4'))
    print('PASS bottom-up linear Levels preserves all RGB and alpha bits and padding', flush=True)


def preparation_poll(folder):
    # An unused prepare hint must not keep the worker polling rapidly.
    clock = Mock(now=0.)
    clock.monotonic.side_effect = lambda: clock.now
    clock.sleep.side_effect = lambda seconds: setattr(clock, 'now', clock.now + seconds)
    (folder / 'prepare-detail').touch()
    with (patch.dict(sys.modules, film_backend=film_backend, spektrafilm_engine=engine),
          patch.object(engine, 'preview_session') as session,
          patch.object(film_session, 'time', clock)):
        film_session.serve(folder, None)
    session.return_value.__enter__.return_value.prepare.assert_called_once_with(preview=True)
    delays = [call.args[0] for call in clock.sleep.call_args_list]
    short = delays.index(.03)
    assert 1.5 <= sum(delays[:short]) < 1.51 and max(delays[:short]) < .01
    assert set(delays[short:]) == {.03}
    print('PASS idle poll interval restored after unused zoom hint', flush=True)


def overlay(folder, source, tile, ev, roi):
    # Deliberately use global endpoints different from this top-left detail.
    previous = folder / 'previous.exr'
    with closing(oiio.ImageOutput.create(str(previous))) as writer:
        assert writer.open(str(previous), oiio.ImageSpec(2, 257, 4, oiio.FLOAT))
        data = np.full((257, 2, 4), .5, np.float32)
        data[..., 3] = 1.
        data[0, 0, 0], data[-1, 1, 2] = .125, .875
        assert writer.write_image(data)
    stale = folder / 'detail-unused.npy'
    stale.touch()
    request = dict(plan=tile, source=str(source), exposure=ev, previous=str(previous), name='overlay', levels='auto')
    target = folder / 'overlay.npy'
    # The worker imports these as standalone modules, even for an installed package.
    with patch.dict(sys.modules, film_tile=film_tile, levels_math=levels_math):
        film_session._detail(folder, request, Mock())
    assert not stale.exists() and not (folder / 'staging.npy').exists()
    if np.any(roi[..., 3] != 1.):
        assert not target.exists()
        return
    result = np.load(target, allow_pickle=False)
    np.testing.assert_array_equal(result[..., :3], np.clip((roi[..., :3] - .125) / .75, 0., 1.))
    # Keep actual photo edges opaque. Fade only where the fitted photo continues.
    alpha = result[..., 3]
    assert alpha[-1, 0] == 1. and alpha[0, 0] == alpha[-1, -1] == 0.
    assert 0. < alpha[film_tile.FEATHER // 2, 0] < 1.
    np.testing.assert_array_equal(alpha[film_tile.FEATHER:, :-film_tile.FEATHER], 1.)
    target.unlink()
    print('PASS worker overlay uses global Auto Level and feathers only internal edges', flush=True)


def compare(folder, *, native):
    size, span = ((1280, 768), (185, 151)) if native else ((1537, 1057), (550.75, 318.5))
    source, output, dest = folder / 'input.exr', folder / 'output.exr', folder / 'detail.npy'
    for channels, ev in ([(3, .375)] if native else [(3, 1.), (4, -.5)]):
        chart(source, size, channels)
        start = monotonic()
        full = reference(source, output, ev)
        seconds = monotonic() - start
        assert full.shape == (*size[::-1], 4) and np.isfinite(full).all() and np.ptp(full[..., :3]) > .01
        for center in ((.57, .41), (.03, .97)):
            tile = json.loads(json.dumps(film_tile.plan(RECIPE, size, center, span)))
            x, y, end_x, end_y = tile['box']
            start = monotonic()
            film_tile.render(tile, source, ev, dest)
            elapsed = monotonic() - start
            roi = np.load(dest, allow_pickle=False)
            expected = full[y:end_y, x:end_x]
            assert roi.dtype == np.float32 and roi.shape == expected.shape and roi.flags.c_contiguous
            print('FILM_ROI', 'native' if native else 'mock', channels, center,
                  'full_s', round(seconds, 4), 'tile_s', round(elapsed, 4), 'padded', tile['padded'],
                  'max_error', float(np.abs(roi-expected).max()), flush=True)
            if native:
                np.testing.assert_allclose(roi, expected, atol=2e-4, rtol=8e-4)
            else:
                np.testing.assert_array_equal(roi, expected)
        if not native:
            overlay(folder, source, tile, ev, roi)
        with np.testing.assert_raises(ValueError):
            film_tile.render(dict(tile, size=[size[0]-1, size[1]]), source, ev, dest)
        np.testing.assert_array_equal(np.load(dest, allow_pickle=False), roi)


def grain_recipe():
    recipe = dict(RECIPE, film='fujifilm_eterna_250', grain=True, grain_model=1)
    params = engine.stock_defaults(recipe['film'])['parameters']
    recipe['parameters'] = dict(recipe['parameters'], **{k: v for k, v in params.items() if k.startswith('grain')})
    return recipe


def alignment_probe(folder):
    """Vary only the padded input origin and extent against the same native scan."""
    source, dest = folder / 'phase.exr', folder / 'roi.npy'
    for size in ((1280, 768), (1537, 1057)):
        width, height = size
        chart(source, size, 3)
        recipe = grain_recipe()
        reference = film_backend._render_pixels(source, recipe, raw_exposure=.375)[0][::-1]
        for step in (1, 2, 4, 8, 16, 32, 64, 128):
            errors = []
            for center in ((.57, .41), (.62, .425), (.28, .52)):
                with patch.object(film_tile, '_METAL', False):
                    plan = film_tile.plan(recipe, size, center, (185, 151))
                x, y, right, top = plan['box']
                # Tile boxes start at the bottom. The native grain origin is top-left.
                l, b, r, t = plan['padded']
                u, v = l // step * step, (height - t) // step * step
                end_x = min(width, (r + step - 1) // step * step)
                end_y = min(height, (height - b + step - 1) // step * step)
                plan['padded'] = u, height - end_y, end_x, height - v
                plan['recipe']['_tile'] = (*size, u, v)
                film_tile.render(plan, source, .375, dest)
                result = np.load(dest, allow_pickle=False)
                expected = reference[y:top, x:right]
                np.testing.assert_allclose(result, expected, atol=2e-4, rtol=8e-4)
                errors.append(float(np.max(np.abs(result - expected))))
            print('PERF_ALIGNMENT', size, step, errors, flush=True)


def grain_parity(folder):
    """Check both origins and the shifted overlap before applying preview levels."""
    size, span = (1280, 768), (185, 151)
    source, dest = folder / 'grain.exr', folder / 'grain.npy'
    chart(source, size, 3)
    recipe = grain_recipe()
    assert film_tile._grain_radius(recipe['parameters'], 35000 / size[0]) == 16
    full = film_backend._render_pixels(source, recipe, raw_exposure=.375)[0][::-1]
    clean = film_backend._render_pixels(source, dict(recipe, grain=False), raw_exposure=.375)[0][::-1]
    assert np.mean(abs(full - clean)) > 1e-6
    previous = None
    for center in ((.57, .41), (.62, .425), (.03, .97)):
        tile = json.loads(json.dumps(film_tile.plan(recipe, size, center, span)))
        assert tile and tile['recipe']['effects'] == recipe['effects']
        left, bottom, right, top = tile['padded']
        assert tile['recipe']['_tile'] == [*size, left, size[1] - top]
        x, y, r, t = tile['box']
        film_tile.render(tile, source, .375, dest)
        pixels = np.load(dest, allow_pickle=False)
        patch = full[y:t, x:r]
        print('FILM_ROI grain', center, 'padded', tile['padded'],
              'max_error', float(abs(pixels - patch).max()), flush=True)
        np.testing.assert_allclose(pixels, patch, atol=2e-4, rtol=8e-4)
        if previous:
            px, py, pr, pt, prior = previous
            l, b = max(x, px), max(y, py)
            rr, tt = min(r, pr), min(t, pt)
            if l < rr and b < tt:
                np.testing.assert_allclose(pixels[b-y:tt-y, l-x:rr-x], prior[b-py:tt-py, l-px:rr-px],
                                           atol=2e-4, rtol=8e-4)
        previous = x, y, r, t, pixels
    again = film_backend._render_pixels(source, recipe, raw_exposure=.375)[0][::-1]
    np.testing.assert_array_equal(full, again)
    with np.testing.assert_raises(ValueError):
        engine.render_rgba(pixels, **recipe, _draft=True, _tile=(100, 100, 0, 0))
    print('PASS Eterna 250 Production full, pan overlap, corner and second full scan', flush=True)


def mock_render(pixels, **recipe):
    height, width = pixels.shape[:2]
    if recipe.get('_draft'):
        assert 640 < width < 1537 and height < 1057
    else:
        assert (width, height) == (1537, 1057) and recipe == RECIPE
    np.testing.assert_array_equal(pixels[..., 3], 1.)
    # Sample the furthest tail in both axes to catch insufficient padding,
    # incorrect physical pitch, edge clamping and top/bottom reversal.
    edge = max(recipe.get('_tile', (width, height))[:2])
    distance = round(3 * 2.7684 * recipe['effects']['dirCouplersDiffusionTailUm'] * edge / 35000)
    result = pixels.copy()
    result[..., 0] += pixels[:, np.maximum(np.arange(width)-distance, 0), 1] * .5
    result[..., 1] += pixels[np.minimum(np.arange(height)+distance, height-1), :, 2] * .5
    return result


policy()
display_rows()
with TemporaryDirectory() as scratch:
    preparation_poll(Path(scratch))
    window_reads(Path(scratch))
    with patch.object(engine, 'render_rgba', new=mock_render):
        compare(Path(scratch), native=False)
    if '--real-film' in sys.argv:
        assert not engine.backend_error(), engine.backend_error()
        with engine.preview_session() as session:
            compare(Path(scratch), native=True)
            assert session.created == 1 and session.reused == 2
            grain_parity(Path(scratch))
            assert session.created == 1 and session.reused == 8
        if '--check-alignment' in sys.argv:
            with engine.preview_session():
                alignment_probe(Path(scratch))
        with engine.export_session(), np.testing.assert_raises(ValueError):
            engine.render_rgba(np.ones((16, 16, 4), np.float32), grain=True, grain_model=1,
                               _draft=True, _tile=(128, 128, 0, 0))
print('PASS full-EV Film detail, shared preview pipeline, linear RGBA and edge parity', flush=True)

if '--real-film' in sys.argv and sys.platform == 'darwin':
    with TemporaryDirectory() as scratch, engine.preview_session():
        folder = Path(scratch)
        for dims in ((1280,768), (1537,1057), (2414, 1350)):
            w, h = dims
            source, dest = folder/'chart.exr', folder/'tile.npy'
            chart(source,dims,3)
            for recipe in (RECIPE, grain_recipe()):
                ref = film_backend._render_pixels(source, recipe, raw_exposure=.375)[0][::-1]
                for center in ((.57,.41),(.62,.425),(.28,.52),(.03,.97)):
                    errors=[]
                    for pad in (0,16,32,64):
                        plan=film_tile.plan(recipe,dims,center,(185,151))
                        x,y,right,top=plan['box']
                        l,b,r,t=plan['padded']
                        l=max(0,l-pad)
                        t=min(h,t+pad)
                        plan['padded']=l,max(0,b-pad),min(w,r+pad),t
                        plan['recipe']['_tile']=(*dims,l,h-t)
                        film_tile.render(plan,source,.375,dest)
                        delta=np.abs(np.load(dest,allow_pickle=False)-ref[y:top,x:right])
                        errors.append([float(delta.max()),float(delta[48:-48,48:-48].max()),int(np.count_nonzero(delta))])
                    print('PERF_SUPPORT', w,h,recipe['grain'],center,errors, flush=True)
