# SPDX-License-Identifier: GPL-3.0-or-later
"""Run once per installed extension in separate Blender processes on the same Mac.

Compare the entire GRAIN_CHECK object between versions. Digests cover all four
native float32 channels before any display transform, file output or rounding.
"""
from hashlib import sha256
import json
import sys

import numpy as np

from bl_ext.user_default.raw_photo_editor import spektrafilm_engine as engine


def chart(width, height):
    # Odd dimensions and sharp edges exercise partial threadgroups and both
    # ends of each layer. Binary fractions make the input exactly reproducible.
    y, x = np.ogrid[:height, :width]
    rgba = np.empty((height, width, 4), np.float32)
    rgba[..., 0] = (x % 257) / 256
    rgba[..., 1] = (y % 129) / 128
    rgba[..., 2] = ((x * 31 + y * 197) % 257) / 256
    rgba[..., 3] = 1
    rgba[::5, ::7, :3] = (2, .125, .5)
    return rgba


def render(pixels, stock, model=1, **overrides):
    cfg = engine.stock_defaults(stock)
    params = dict(cfg['parameters'], process=0, filmFormat=0, scannerEnabled=False,
                  grainSeed=12345, grainAnimate=False)
    params.update(overrides)
    result = engine.render_rgba(pixels, film=stock, paper=cfg['target_print'],
                                grain=True, grain_model=model, frame=1., parameters=params)
    assert result.shape == pixels.shape and result.dtype == np.float32
    assert np.isfinite(result).all() and np.ptp(result[..., :3]) > .01, stock
    return sha256(result).hexdigest()


def main():
    assert sys.platform == 'darwin' and not engine.backend_error(), engine.backend_error()
    image = chart(1021, 153)
    small = chart(97, 61)
    original = sha256(image).digest()
    eterna = 'fujifilm_eterna_250'
    # Production uses 9 planes for RGB stocks, 12 for four-layer Acros
    # and only 3 when sublayers are disabled. Use a pronounced blur so
    # the test exercises neighboring samples even on a small synthetic chart.
    blur = dict(grainParticleAreaUm2=4., grainBlurDyeCloudsUm=9.)
    with engine.preview_session() as session:
        hashes = {
            'eterna250': render(image, eterna),
            'blur_xy': render(image, eterna, **blur),
            'blur_off': render(image, eterna, grainParticleAreaUm2=4., grainBlurDyeCloudsUm=0.),
            'controls': render(image, eterna, grainAmount=.71, grainSaturation=.63),
            'no_sublayers': render(image, eterna, grainSublayersEnabled=False),
            'eterna500_no_dir': render(image, 'fujifilm_eterna_500', dirCouplersAmount=0.),
            'portra400': render(image, 'kodak_portra_400', grainFinalBlurUm=0.),
            'acros_four_layers': render(image, 'fujifilm_acros_100_ii', **blur),
            'acros_no_sublayers': render(image, 'fujifilm_acros_100_ii', grainSublayersEnabled=False),
            'preview': render(small, eterna, model=0),
            'synthesis': render(small, eterna, model=2, grainSynthesisSamples=16),
            'eterna250_revisit': render(image, eterna),
        }
        assert session.created == 1 and session.reused == len(hashes) - 1
    assert sha256(image).digest() == original
    assert hashes['eterna250'] == hashes['eterna250_revisit']
    assert hashes['blur_xy'] != hashes['blur_off']
    assert hashes['eterna250'] != hashes['controls']
    assert hashes['acros_four_layers'] != hashes['acros_no_sublayers']
    print('GRAIN_CHECK', json.dumps(hashes, sort_keys=True, separators=(',', ':')), flush=True)


main()
