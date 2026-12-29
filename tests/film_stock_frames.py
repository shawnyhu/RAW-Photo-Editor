# SPDX-License-Identifier: GPL-3.0-or-later
"""Emit full float digests from a stable test chart in an installed Blender.

Run this in both profiles on the same device, with the same environment.
Compare the FILM_PIXELS lines byte-for-byte. To test small tile boundaries
in isolation, force SPEKTRAFILM_VULKAN_TILE_MODE=tiled in both processes.
"""
from hashlib import sha256
import numpy as np


def render(engine):
    for stock in engine.stocks()[0]:
        yield stock, 'standard', 193, 129, {}
    for label, controls in (
            ('long-tail', dict(dirCouplersDiffusionUm=97., dirCouplersDiffusionTailUm=999.,
                               dirCouplersDiffusionTailWeight=.75)),
            ('halation', dict(halation=True, halationBoostEv=2.)),
            ('diffusion', dict(cameraDiffusionEnabled=True, cameraDiffusionStrength=1.6)),
            ('print', dict(printDiffusionEnabled=True, printDiffusionStrength=1.8)),
            ('no-dir', dict(dirCouplersAmount=0.))):
        yield 'fujifilm_eterna_250', label, 1043, 675, controls


def check(engine):
    with engine.preview_session():
        for stock, label, width, height, controls in render(engine):
            cfg = engine.stock_defaults(stock)
            recipe = dict(cfg['parameters'], process=0 if cfg['target_print'] else 1)
            image = np.random.default_rng(77).random((height, width, 4), dtype=np.float32)
            image[:, :width//4, :3] *= .01
            image[height//2:, width//2:, :3] = [.42, .21, .11]
            image[:, width//2:width//2+3, :3] = [4., 8., 2.]
            image[height//3:height//3+1, :, :3] = .0001
            image[..., 3] = 1.
            result = engine.render_rgba(
                image, film=stock, paper=cfg['target_print'] or '', grain=True, grain_model=1,
                halation=controls.pop('halation', False), frame=1., parameters=recipe,
                effects=dict(scannerEnabled=False, **controls))
            assert result.shape == image.shape and result.dtype == np.float32
            assert np.isfinite(result).all() and np.ptp(result[..., :3]) > .01, stock
            print('FILM_PIXELS', stock, label, width, height, sha256(result).hexdigest(), flush=True)


if __name__ == '__main__':
    from bl_ext.user_default.raw_photo_editor import spektrafilm_engine
    check(spektrafilm_engine)
