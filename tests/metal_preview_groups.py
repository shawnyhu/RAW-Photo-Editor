# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure Metal threadgroup shapes without changing the installed extension.

Run in a clean Apple Silicon Blender process with the add-on enabled. Alternate
fresh renderer sessions in two balanced blocks. Each measured render follows
a Fit of the same chart. Compare every native FP32 RGBA bit, including alpha.
"""
import ctypes as ct
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np

from bl_ext.user_default.raw_photo_editor import spektrafilm_engine as engine


def measure():
    assert sys.platform == 'darwin' and not engine.backend_error()
    print('METAL_LIBRARY', sha256(Path(engine._library()._name).read_bytes()).hexdigest())
    y, x = np.ogrid[:2400, :3600]
    image = np.empty((2400, 3600, 4), np.float32)
    image[..., 0] = (x % 257) / 256
    image[..., 1] = (y % 129) / 128
    image[..., 2] = ((x * 31 + y * 197) % 257) / 256
    image[..., 3] = 1
    fit = image[:683, :1024].copy()
    stock = 'fujifilm_eterna_250'
    cfg = engine.stock_defaults(stock)
    params = dict(cfg['parameters'], process=0, filmFormat=0, scannerEnabled=False,
                  grainSeed=12345, grainAnimate=False)
    digests = {}
    for i, shape in enumerate(('auto', '32x8', '32x8', 'auto', '32x8', 'auto', 'auto', '32x8')):
        with patch.dict(os.environ, SPEKTRAFILM_THREADGROUP=shape), engine.preview_session() as batch:
            for phase, pixels in (('fit', fit), ('native', image), ('repeat', image)):
                start = perf_counter()
                frame = engine.render_rgba(pixels, film=stock, paper=cfg['target_print'],
                                           grain=True, grain_model=1, frame=1., parameters=params)
                result = dict(order=i, mode=shape, phase=phase, seconds=perf_counter()-start)
                for key in ('command_ms', 'gpu_ms', 'setup_ms'):
                    get = getattr(engine._library(), 'photo_film_last_' + key)
                    get.restype = ct.c_double
                    result[key] = get()
                assert frame.shape == pixels.shape and frame.dtype == np.float32 and np.isfinite(frame).all()
                result['digest'] = sha256(frame).hexdigest()
                print('PERF_GROUP', json.dumps(result), flush=True)
                assert digests.setdefault(pixels.shape, result['digest']) == result['digest']
                del frame
            assert batch.created == 1 and batch.reused == 2
    print('PASS Metal threadgroup parity', flush=True)


if __name__ == '__main__':
    measure()
