# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare Production grain margins on local originals in an installed copy.

blender -b --offline-mode --python-exit-code 1 -P tests/film_tile_raw.py -- photo.arw photo.dng
"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from bl_ext.user_default.raw_photo_editor import film_tile, raw_backend, spektrafilm_engine as engine


def compare(source, folder):
    stock = 'fujifilm_eterna_250'
    record = engine.stock_defaults(stock)
    recipe = dict(film=stock, paper=record['target_print'], grain=True, grain_model=1,
                  halation=False, frame=1., parameters=dict(record['parameters'], filmFormat=4, process=0),
                  effects=dict(scannerEnabled=False, dirCouplersDiffusionUm=20.,
                               dirCouplersDiffusionTailUm=200., dirCouplersDiffusionTailWeight=.06))
    settings = dict(camera_input='AUTO', white_balance='CAMERA')
    preview = folder / 'fit.exr'
    exr = folder / 'full.exr'
    result = folder / 'pixels.npy'
    raw_backend.decode(source, preview, dict(settings, preview_limit=1024))
    size = raw_backend.decode(source, exr, settings)
    assert raw_backend.decode_metadata(preview, include_source_edge=True)[2] == max(size)
    print('RAW_DETAIL', source.suffix, size, flush=True)
    with engine.preview_session():
        for center in ((.57, .41), (.01, .98)):
            span = (406, 274)
            current = film_tile.plan(recipe, size, center, span)
            with patch.object(film_tile, '_grain_radius', return_value=64):
                previous = film_tile.plan(recipe, size, center, span)
            assert previous and current, 'Choose a larger original for the two crop sizes'
            assert previous['box'] == current['box'] and previous['padded'] != current['padded']
            assert film_tile.render(previous, exr, 0., result)
            reference = np.load(result, allow_pickle=False)
            assert film_tile.render(current, exr, 0., result)
            pixels = np.load(result, allow_pickle=False)
            assert np.isfinite(pixels).all() and np.max(pixels[..., :3]) > 0
            print('RAW_DETAIL', center, previous['padded'], current['padded'],
                  'max_error', float(np.max(abs(pixels - reference))), flush=True)
            np.testing.assert_allclose(pixels, reference, atol=2e-4, rtol=8e-4)


paths = sys.argv[sys.argv.index('--')+1:]
assert paths and not engine.backend_error()
for path in paths:
    with TemporaryDirectory(prefix='photo-grain-margin-') as directory:
        compare(Path(path).resolve(strict=True), Path(directory))
print('PASS Production grain margins on local originals', flush=True)
