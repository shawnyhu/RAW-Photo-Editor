# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic only. Keep late publication, size, stability and memory guards."""
from bl_ext.user_default.raw_photo_editor import film_timing
estimate = film_timing.Scan.window

def allow_if_time_remains(self, now, tile_pixels):
    remaining, budget = estimate(self, now, tile_pixels)
    print("PERF_ORIGINAL", remaining, budget, flush=True)
    return remaining, 0.

film_timing.Scan.window = allow_if_time_remains
