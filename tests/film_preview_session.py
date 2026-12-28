# SPDX-License-Identifier: GPL-3.0-or-later
"""Run inside installed Blender with a real Metal or Vulkan backend.

Compare every differently sized preview against its own fresh renderer.
The final repeated frame must survive both smaller and larger intermediates.
"""
from hashlib import sha256
from time import perf_counter

import bpy
import numpy as np

from bl_ext.user_default.raw_photo_editor import film_node, spektrafilm_engine as engine


def inputs():
    tree = bpy.data.node_groups.new('Preview transitions', 'CompositorNodeTree')
    node = tree.nodes.new(film_node.FILM_TYPE)
    eterna = 'fujifilm_eterna_250'
    # Change both axes, then one, including transposed and odd dimensions.
    # Include a frame change to check that it still resets the renderer.
    for w, h, stock, grain, glow, frame in (
        (512, 341, eterna, True, False, 1),
        (857, 573, eterna, True, False, 1),
        (192, 128, eterna, True, False, 1),
        (193, 128, 'kodak_portra_400', False, True, 1),
        (128, 193, 'ilford_hp5_plus', True, True, 1),
        (512, 341, eterna, True, False, 1),
        (512, 341, eterna, True, False, 2),
        (387, 256, 'kodak_ektachrome_100', False, False, 2),
    ):
        film_node.apply_stock_defaults(node, stock)
        node.grain, node.halation = grain, glow
        y, x = np.ogrid[:h, :w]
        rgb = np.empty((h, w, 3), np.float32)
        rgb[..., 0] = .01 + .95 * x / w
        rgb[..., 1] = .02 + .9 * y / h
        rgb[..., 2] = ((x * 31 + y * 197) % 257) / 256.
        yield rgb, dict(film_node.recipe(node), frame=frame)


def main():
    assert not engine.backend_error(), engine.backend_error()
    sequence = list(inputs())
    reference = []
    for pixels, recipe in sequence:
        start = perf_counter()
        expected = engine.render(pixels, **recipe)
        reference.append((expected, perf_counter() - start))
    previous = None
    with engine.preview_session() as session:
        for (pixels, recipe), (expected, cold) in zip(sequence, reference):
            count = session.reused
            start = perf_counter()
            result = engine.render(pixels, **recipe)
            elapsed = perf_counter() - start
            assert np.isfinite(result).all()
            reused = session.reused - count
            print('PREVIEW_GEOMETRY', pixels.shape[1], pixels.shape[0], recipe['film'],
                  'frame', recipe['frame'], 'reused', reused, 'fresh_s', round(cold, 5),
                  'session_s', round(elapsed, 5), 'max_diff', float(np.max(abs(result - expected))),
                  'sha256', sha256(result.tobytes()).hexdigest(), flush=True)
            assert reused == int(previous == recipe['frame'])
            previous = recipe['frame']
            assert result.tobytes() == expected.tobytes()
        assert session.created == 2 and session.reused == 6
    assert not session.handle.value
    np.testing.assert_array_equal(reference[0][0], reference[5][0])
    print('PASS preview geometry changes, fresh renderer parity, frame change and teardown')


main()
