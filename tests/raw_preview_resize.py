# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify that preview white balance and output share one camera RGB resize."""
from contextlib import nullcontext
import sys
from pathlib import Path
from unittest.mock import patch

import bpy
import numpy as np

if "bl_ext.user_default.raw_photo_editor" in bpy.context.preferences.addons:
    from bl_ext.user_default.raw_photo_editor import input_icc, raw_backend as raw
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender_raw"))
    import input_icc
    import raw_backend as raw


def check(channels, mode, percent, *, clipped, legacy=False, profile='AUTO'):
    # The 2x decoder output contains optical padding. Legacy sample coordinates
    # refer to this padding, but final pixels always use the cropped image.
    frame = np.random.default_rng(42).integers(2000, 25000, size=(80, 1800, channels), dtype=np.uint16)
    frame[..., 0] //= 2
    if clipped:
        frame[20:40, 100:150, :3] = (65535, 60123, 62222)
    sizes = raw._SensorSizes(3600, 160, 0, 0, 100, 8, 3400, 144, 0)
    crop = frame[4:76, 50:1750]
    settings = dict(preview=True, preview_percent=percent, white_balance=mode, camera_input=profile,
                    neutral_x=.25, neutral_y=.5, legacy_sample_frame=legacy, profile_path='test.icc')
    calibration = {50721: np.eye(3)}
    # Compute the old two-pass result, including a separate output resize and
    # the original full-resolution highlight correction.
    samples = raw._resized(frame if legacy else crop, 1600)
    neutral = []
    expected_matrix, _ = raw._camera_transform((2., 1., 1.), {}, calibration, settings, samples,
                                               wb_only=profile == 'ICC', camera_neutral=neutral)
    if clipped:
        expected = raw._CameraHighlights(crop, neutral).resized(1600, percent)
    else:
        expected = raw._resized(raw._resized(crop, 1600), percent=percent)

    with patch.object(raw, '_resized', wraps=raw._resized) as resize, \
         patch.object(input_icc, 'open_transform', return_value=nullcontext(lambda x: x)), \
         patch.object(raw, '_write_image') as write:
        raw._write_camera_rgb('unused', frame, (2., 1., 1.), {}, calibration, settings,
                              profile, 'photo.arw', sizes)
    output, matrix = write.call_args.args[1:3]
    np.testing.assert_array_equal(output, expected)
    np.testing.assert_array_equal(matrix, expected_matrix)
    # The float correction is still resized independently of the 16-bit base.
    calls = [c for c in resize.call_args_list if isinstance(c.args[0], np.ndarray)
             and c.args[0].dtype == np.uint16 and max(c.args[0].shape[:2]) > 1600]
    assert len(calls) == (2 if legacy else 1), calls


check(3, 'AUTO', 100, clipped=True)
check(4, 'AUTO', 50, clipped=True, profile='ICC')
check(3, 'SAMPLE', 50, clipped=False)
check(4, 'SAMPLE', 100, clipped=False, profile='DCP')
check(3, 'SAMPLE', 50, clipped=True, legacy=True)
print('PASS shared WB resize, preserved highlights, percentages, ICC input and legacy Sony crop')


def check_highlight_strips():
    # The first clipped patch crosses a strip boundary. Another strip contains
    # no clipped pixels at all, and must contribute exactly zero correction.
    frame = np.full((1937, 2011, 3), 24752, dtype=np.uint16)
    frame[493:561, :8] = (65535, 59991, 65022)
    frame[-3:, -8:] = (65000, 57211, 49833)
    highlights = raw._CameraHighlights(frame, (.5, 1., .625))
    mask, delta = highlights._correction(frame)
    reference = np.zeros(frame.shape, dtype=np.float32)
    reference[mask] = delta
    assert reference.any()
    expected = raw._resized(frame, 923) + raw._resized(reference, 923)
    np.testing.assert_array_equal(highlights.resized(923, 100), expected)
    print('PASS streamed highlight recovery is identical to full-frame float correction')


check_highlight_strips()
