# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with external Python on Windows and pass the installed Blender executable.

    python tests/film_dir_compare.py C:/path/to/blender.exe

A fresh process per policy ensures the native Vulkan loader sees the selected
environment. Every pixel of each float32 output must match a full-frame scan.
"""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter


def render(engine):
    import numpy as np

    stock = 'fujifilm_eterna_250'
    cfg = engine.stock_defaults(stock)
    recipe = dict(cfg['parameters'], process=0)
    with engine.preview_session():
        # Uneven block sizes, strong edges near both the previous and new
        # internal boundaries, and different vertical support for each tail.
        for width, height, grain, tail in ((1621, 1301, True, 200.), (887, 1291, False, 0.),
                                            (2385, 1153, True, 160.)):
            rgba = np.random.default_rng(821).random((height, width, 4), dtype=np.float32)
            rgba[:, 510:514, :3] = .0001
            rgba[:, 830:834, :3] = 2.
            rgba[638:642, :, :3] = .0001
            rgba[654:658, :, :3] = 2.
            if width == 2385:
                # The edge-balanced centres meet at x=1200.
                rgba[:, 1198:1202, :3] = 2.
                rgba[590:594, :, :3] = .0001
            rgba[..., 3] = 1.
            start = perf_counter()
            result = engine.render_rgba(
                rgba, film=stock, paper=cfg['target_print'], grain=grain, grain_model=1,
                halation=False, frame=1., parameters=recipe,
                effects=dict(scannerEnabled=False, dirCouplersDiffusionUm=20.,
                             dirCouplersDiffusionTailUm=tail, dirCouplersDiffusionTailWeight=.06))
            elapsed = perf_counter() - start
            assert result.shape == rgba.shape and result.dtype == np.float32
            assert np.isfinite(result).all() and np.ptp(result[..., :3]) > .1
            print('DIR_FRAME', width, height, sha256(result).hexdigest(), round(elapsed, 4), flush=True)


def compare(blender):
    reference = None
    for label, policy in (('full', {'TILE_MODE': 'legacy'}), ('adaptive', {'TILE_MODE': 'tiled'}),
                          ('limited', {'TILE_MODE': 'tiled', 'TRANSIENT_BUDGET_MB': '512'})):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith('SPEKTRAFILM_VULKAN_TILE_') and k != 'SPEKTRAFILM_VULKAN_TRANSIENT_BUDGET_MB'}
        env.update({'SPEKTRAFILM_VULKAN_' + k: v for k, v in policy.items()})
        cmd = [blender, '-b', '--offline-mode', '--gpu-backend', 'opengl', '--python-exit-code', '1',
               '-P', str(Path(__file__).resolve()), '--', '--worker']
        run = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        log = run.stdout.decode(errors='replace')
        if run.returncode or 'Python context internal state bug' in log:
            raise RuntimeError(log[-3000:])
        rows = [s for s in log.splitlines() if s.startswith('DIR_FRAME ')]
        assert len(rows) == 3, log[-3000:]
        for row in rows:
            print('DIR_COMPARE', label, row, flush=True)
        frames = [s.split()[1:4] for s in rows]
        if reference is None:
            reference = frames
        assert reference == frames, (reference, label, frames)
    print('PASS Vulkan DIR and Production grain match across full, adaptive and constrained tile grids', flush=True)


if __name__ == '__main__':
    if sys.platform != 'win32' or not __debug__:
        raise RuntimeError('Use Windows and enabled Python assertions')
    if '--worker' in sys.argv:
        from bl_ext.user_default.raw_photo_editor import spektrafilm_engine
        render(spektrafilm_engine)
    else:
        compare(sys.argv[1])
