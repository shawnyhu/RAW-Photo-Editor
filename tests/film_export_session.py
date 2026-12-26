# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare installed Lite batch renders to independent one-shot renders.

Optionally pass -- --reference PATH to compare against an earlier native library
directory. Keep the shaders and data beside it. Requires actual Metal or Vulkan.
"""
import ctypes as ct
from pathlib import Path
import sys
import time
from unittest.mock import patch

import bpy
import numpy as np

from bl_ext.user_default.raw_photo_editor import film_node, spektrafilm_engine as engine


def chart(width, height, gain):
    y, x = np.ogrid[0:1:complex(height), 0:1:complex(width)]
    image = np.empty((height, width, 3), np.float32)
    image[..., 0] = .01 + .9 * x
    image[..., 1] = .01 + .9 * y
    image[..., 2] = .2
    return image * np.float32(gain)


def timed(image, frame, recipe):
    start = time.perf_counter()
    result = engine.render(image, frame=frame, **recipe)
    seconds = time.perf_counter() - start
    assert result.shape == image.shape and np.isfinite(result).all()
    assert np.ptp(result) > .01 and np.max(np.abs(result-image)) > .01
    return result, seconds


def time_reference_probe(previous):
    start = time.perf_counter()
    if hasattr(previous, "photo_film_probe"):
        message = ct.create_string_buffer(2048)
        previous.photo_film_probe.argtypes = [ct.c_char_p, ct.c_size_t]
        assert previous.photo_film_probe(message, len(message)), message.value
    else:
        # The earlier Apple Silicon probe instantiated the complete renderer.
        previous.SpektraRendererCreate.argtypes = []
        previous.SpektraRendererCreate.restype = ct.c_void_p
        previous.SpektraRendererIsAvailable.argtypes = [ct.c_void_p]
        previous.SpektraRendererDestroy.argtypes = [ct.c_void_p]
        previous.SpektraRendererDestroy.restype = None
        handle = previous.SpektraRendererCreate()
        try:
            assert previous.SpektraRendererIsAvailable(handle)
        finally:
            previous.SpektraRendererDestroy(handle)
    print('REFERENCE_DEVICE_PROBE_S', time.perf_counter() - start, flush=True)


def exercise(node):
    # Node creation can already have probed the device. Measure a real call.
    engine.backend_error.cache_clear()
    start = time.perf_counter()
    error = engine.backend_error()
    print('DEVICE_PROBE_S', time.perf_counter() - start, flush=True)
    assert not error, error
    lib = engine._library()
    reference = lib.photo_film_render_parameters
    if '--reference' in sys.argv:
        path = Path(sys.argv[sys.argv.index('--reference') + 1]).resolve() / Path(lib._name).name
        previous = ct.CDLL(str(path))
        assert previous._handle != lib._handle
        time_reference_probe(previous)
        reference = previous.photo_film_render_parameters
        reference.argtypes, reference.restype = lib.photo_film_render_parameters.argtypes, ct.c_int

    # Changed input, odd width above Vulkan's tiling threshold, downsize, stock,
    # effects, frame, silver B&W print and direct slide scan.
    cases = [
        (128, 96, 1., 'kodak_portra_400', False, 1, False),
        (128, 96, 1.5, 'kodak_portra_400', False, 1, True),
        (960, 640, 1., 'kodak_portra_400', False, 1, False),
        (960, 640, .6, 'kodak_portra_400', False, 1, True),
        (2049, 1024, 1., 'kodak_portra_400', False, 1, False),
        (2049, 1024, .6, 'kodak_portra_400', False, 1, True),
        (128, 96, 1.5, 'kodak_portra_400', False, 1, False),
        (128, 96, 1., 'kodak_portra_800', False, 1, False),
        (128, 96, 1., 'kodak_portra_800', True, 1, False),
        (128, 96, .7, 'kodak_portra_800', True, 1, True),
        (128, 96, .7, 'kodak_portra_800', True, 2, False),
        (128, 96, 1., 'ilford_hp5_plus', False, 2, False),
        (128, 96, .5, 'ilford_hp5_plus', False, 2, True),
        (128, 96, 1., 'kodak_ektachrome_100', False, 2, False),
        (128, 96, .8, 'kodak_ektachrome_100', False, 2, True),
    ]
    renders = []
    with patch.object(lib, 'photo_film_render_parameters', new=reference):
        for w, h, gain, stock, effects, frame, _ in cases:
            film_node.apply_stock_defaults(node, stock)
            node.grain = node.halation = effects
            node.grain_model = 'Production'
            recipe = film_node.recipe(node)
            src = chart(w, h, gain)
            pixels, elapsed = timed(src, frame, recipe)
            renders.append((src, recipe, pixels, elapsed))
    with engine.export_session() as session:
        session.prepare()
        session.prepare()
        session.finish_prepare()
        assert session.handle.value and session.created == session.reused == 0
        prepared = session.handle.value
        for case, (src, recipe, expected, baseline) in zip(cases, renders):
            w, h, gain, stock, effects, frame, reuse = case
            before = session.reused
            actual, elapsed = timed(src, frame, recipe)
            if prepared is not None:
                assert session.handle.value == prepared
                prepared = None
            delta = float(np.max(np.abs(actual - expected)))
            print('SESSION', w, h, gain, stock, effects, frame, 'REUSE', session.reused - before,
                  'REF_S', round(baseline, 6), 'BATCH_S', round(elapsed, 6), 'DIFF', delta, flush=True)
            assert session.reused - before == int(reuse)
            if '--exact' in sys.argv:
                assert actual.tobytes() == expected.tobytes()
            else:
                assert delta < 1e-5
        assert session.created == 9 and session.reused == 6 and session.handle.value
        # A native error must discard the handle, including validation failures.
        bad = engine._Parameter(b'__invalid_parameter__', 0, (ct.c_double * 3)(0, 0, 0))
        image = np.ones((3, 4, 4), np.float32)
        out = np.empty_like(image)
        message = ct.create_string_buffer(512)
        ok = lib.photo_film_render_batch(ct.byref(session.handle), image.ctypes.data, out.ctypes.data,
                                         4, 3, ct.byref(bad), 1, 1., message, len(message))
        assert not ok and b'Unsupported' in message.value and not session.handle.value
        actual, _ = timed(src, frame, recipe)
        assert session.created == 10 and session.handle.value
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-5)
    assert not session.handle.value and engine._batch.get() is None
    # A capture failure can abandon the prepared renderer before the first frame.
    with engine.preview_session() as preview:
        preview.draft.prepare(preview=True)
        preview.reset()
        assert not preview.draft.handle.value and preview.draft._preparing is None
    with patch.object(lib, 'photo_film_batch_prepare', return_value=None):
        with engine.export_session() as fallback:
            fallback.prepare()
            actual, _ = timed(src, frame, recipe)
            assert fallback.created == 1 and fallback.handle.value
            np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-5)
    print('PASS native batch reuse, size/stock/effect/frame invalidation and error recovery', flush=True)


tree = bpy.data.node_groups.new('Film session test', 'CompositorNodeTree')
try:
    exercise(tree.nodes.new(film_node.FILM_TYPE))
finally:
    bpy.data.node_groups.remove(tree)
