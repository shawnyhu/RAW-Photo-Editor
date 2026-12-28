# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the native Production export on both sides of a Vulkan tile boundary.

Run in fresh Blender processes with the default environment and with
SPEKTRAFILM_VULKAN_TILE_MODE=legacy. Both GRAIN_SUPPORT digests should
match across processes. Use separate processes so the native runtime
inherits the requested mode on Windows too.
"""
from hashlib import sha256
import os
from time import perf_counter

import numpy as np

from bl_ext.user_default.raw_photo_editor import spektrafilm_engine as engine


def run():
    mode = os.environ.get('SPEKTRAFILM_VULKAN_TILE_MODE', 'default')
    # Just over 2^21 pixels, which triggers the bridge's tiled path. One
    # sharp transition begins on the first 512 px internal block boundary.
    width, height = 7008, 300
    rgba = np.random.default_rng(4).random((height, width, 4), dtype=np.float32)
    rgba[:, :512, :] = .001
    rgba[..., 3] = 1.
    stock = 'fujifilm_eterna_250'
    cfg = engine.stock_defaults(stock)
    for extreme in (True, False):
        params = dict(cfg['parameters'], filmFormat=0, process=0, grainParticleAreaUm2=5.)
        if extreme:
            params.update(grainFinalBlurUm=25., grainBlurDyeCloudsUm=10.)
        start = perf_counter()
        with engine.export_session():
            result = engine.render_rgba(
                rgba, film=stock, paper=cfg['target_print'], grain=True, grain_model=1,
                halation=False, frame=1., parameters=params,
                effects=dict(scannerEnabled=False, dirCouplersDiffusionUm=20.,
                             dirCouplersDiffusionTailUm=200., dirCouplersDiffusionTailWeight=.06))
        elapsed = perf_counter() - start
        assert np.isfinite(result).all() and np.ptp(result[..., :3]) > .1
        print('GRAIN_SUPPORT', mode, 'extreme' if extreme else 'standard',
              sha256(result).hexdigest(), round(elapsed, 4), flush=True)


run()
