# SPDX-License-Identifier: GPL-3.0-or-later
"""Run Blender -b --offline-mode --python-exit-code 1 -P tests/render_benchmark.py.

Requires an installed extension and working native Metal/Vulkan device. No fallback.
Times exclude chart construction, device probe and assertions.
"""
import json
import platform
import statistics
import time

import bpy
import numpy as np

from bl_ext.user_default.raw_photo_editor import film_node, spektrafilm_engine as engine


def check_render(width, height, repeats, recipe):
    y, x = np.ogrid[0:1:complex(height), 0:1:complex(width)]
    chart = np.empty((height, width, 3), np.float32)
    chart[..., 0] = .005 + .9 * x
    chart[..., 1] = .005 + .9 * y
    chart[..., 2] = .005 + .45 * (x + y)
    durations = []
    maximum = 0.
    reference = None
    for index in range(1 + repeats):
        start = time.perf_counter()
        pixels = engine.render(chart, **recipe)
        elapsed = time.perf_counter() - start
        print('FRAME', width, height, index, round(elapsed, 5), flush=True)
        durations.append(elapsed)
        assert pixels.shape == chart.shape and np.isfinite(pixels).all()
        if reference is None:
            assert np.ptp(pixels) > .01 and np.max(np.abs(chart - pixels)) > .01
            reference = pixels.copy()
        else:
            maximum = max(maximum, float(np.max(np.abs(pixels - reference))))
            assert maximum < 1e-4, maximum
        del pixels
    print('BENCH', json.dumps(dict(size=[width, height], first_s=durations[0],
                                   median_repeat_s=statistics.median(durations[1:]),
                                   repeats=repeats, max_drift=maximum)), flush=True)
    if width == 128:
        print('CHART', json.dumps(reference[6::12, 8::16].reshape(-1).tolist()), flush=True)


print('DEVICE', platform.system(), platform.machine(), bpy.app.version_string, flush=True)
error = engine.backend_error()
assert not error, error
tree = bpy.data.node_groups.new('Film benchmark', 'CompositorNodeTree')
try:
    node = tree.nodes.new(film_node.FILM_TYPE)
    node.film = 'kodak_portra_400'
    node.grain = node.halation = False
    settings = film_node.recipe(node)
    print('RECIPE', settings['film'], settings['paper'], flush=True)
    check_render(128, 96, 4, settings)
    check_render(960, 640, 3, settings)
finally:
    bpy.data.node_groups.remove(tree)
print('PASS installed native film benchmark', flush=True)
