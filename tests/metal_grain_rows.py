# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --python-exit-code 1 -P tests/metal_grain_rows.py -- [--portrait] [--expect-split]."""
import ctypes as ct
from hashlib import sha256
import json
import sys
from time import monotonic

import numpy as np

from bl_ext.user_default.raw_photo_editor import spektrafilm_engine as engine


def stats():
    record = {}
    engine.record_metal_timings(record)
    for name in ('grain_dispatches', 'max_command_ms', 'max_gpu_ms', 'max_grain_command_ms',
                 'max_grain_gpu_ms', 'slowest_pass'):
        fn = getattr(engine._library(), 'photo_film_last_' + name, None)
        if fn is None:
            continue
        fn.argtypes = []
        fn.restype = {'grain_dispatches': ct.c_int, 'slowest_pass': ct.c_char_p}.get(name, ct.c_double)
        value = fn()
        record[name] = value.decode() if isinstance(value, bytes) else value
    return record


def compare():
    assert sys.platform == 'darwin' and not engine.backend_error(), engine.backend_error()
    width, height = (4033, 6049) if '--portrait' in sys.argv else (6048, 4032)
    name = 'fujifilm_acros_100_ii' if '--mono' in sys.argv else 'fujifilm_eterna_250'
    cfg = engine.stock_defaults(name)
    params = dict(cfg['parameters'], process=0, filmFormat=4, scannerEnabled=False,
                  grainSeed=12345, grainAnimate=True)
    args = dict(film=name, paper=cfg['target_print'], grain=True, grain_model=1,
                frame=2.75, parameters=params)
    data = np.empty((height, width, 4), np.float32)
    x = np.arange(width)[None, :]
    for lo in range(0, height, 192):
        hi = min(lo + 192, height)
        y = np.arange(lo, hi)[:, None]
        data[lo:hi, :, 0] = (x % 257) / 256
        data[lo:hi, :, 1] = (y % 129) / 128
        data[lo:hi, :, 2] = ((x * 31 + y * 197) % 257) / 256
        data[lo:hi, :, 3] = 1.
    initial = sha256(data).digest()
    outputs = []
    for preview in (False, True):
        with (engine.preview_session() if preview else engine.export_session()):
            started = monotonic()
            out = engine.render_rgba(data, **args)
            elapsed = monotonic() - started
            assert out.dtype == np.float32 and out.shape == data.shape
            assert all(np.isfinite(out[i:i+128]).all() for i in range(0, height, 128))
            outputs.append(sha256(out).hexdigest())
            del out
            assert sha256(data).digest() == initial
            row = dict(size=(width, height), film=name, preview=preview, seconds=elapsed,
                       digest=outputs[-1], **stats())
            print('PERF_GRAIN_ROWS', json.dumps(row), flush=True)
            if '--expect-split' in sys.argv:
                assert row['metal_mode'] in (1, 2) and row['max_grain_command_ms'] > 0
                step = max(1, 2_000_000 // width // 64) * 64
                expected = (height + step - 1) // step if preview else 1
                assert row['grain_dispatches'] == expected, (expected, row)
    assert outputs[0] == outputs[1], outputs
    print('PASS complete FP32 RGBA preview matches single-dispatch export', flush=True)


if __name__ == '__main__':
    compare()
