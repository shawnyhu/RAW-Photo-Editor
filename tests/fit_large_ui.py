# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify large Fit handoff and ensure no native thumbnail readback.

Use --auto-look for the 3600×2400 chart with a saved Fit thumbnail. Use
--large-fit to exercise the actual 12 MP cutoff on a 4320×2880 chart.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 -P tests/fit_large_ui.py -P tests/fit_revisit_ui.py \
    -P tests/adaptive_preview_ui.py -- /path/to/fresh-marker --auto-look
"""
from pathlib import Path
import sys

import bpy

from bl_ext.user_default.raw_photo_editor import edited_preview, film_preview, focus_cache

assert not bpy.app.background and ('--auto-look' in sys.argv or '--large-fit' in sys.argv)
assert any(Path(arg).name == 'fit_revisit_ui.py' for arg in sys.argv)
read, confirm, stop = edited_preview._read_small, focus_cache.confirm_fit, film_preview._stop
normal = focus_cache._THUMBNAIL_PIXELS
if '--large-fit' not in sys.argv and not hasattr(focus_cache, '_FIT_REUSE_PIXELS'):
    focus_cache._THUMBNAIL_PIXELS = 8_000_000
promoted, oversized = {}, []


def check_read(viewer, width, height, scene, photo, stack):
    # A later visit has its own token and can check the new Viewer for
    # empty pixels. No native read is allowed up to and including promotion.
    if (width * height > focus_cache._THUMBNAIL_PIXELS
            or (width * height > 4_000_000
                and (photo.uid not in promoted or promoted[photo.uid] is edited_preview._settled))):
        oversized.append((width, height))
    return read(viewer, width, height, scene, photo, stack)


def check_confirm(scene, photo, stack, viewer):
    previous = focus_cache._fits.get(scene.session_uid)
    reused = confirm(scene, photo, stack, viewer)
    current = focus_cache._fits.get(scene.session_uid)
    if previous and previous.native_keys and current and not current.native_keys:
        if viewer.size[0] * viewer.size[1] <= focus_cache._THUMBNAIL_PIXELS:
            assert reused is True and photo['edited_thumbnail_path'] == previous.thumbnail
        assert previous.pixels is current.pixels
        assert previous.stamp[3] != current.stamp[3] == photo.decode_key
        assert current.view.size == tuple(viewer.size)
        assert max(current.pixels.shape) <= 1024
        promoted[photo.uid] = edited_preview._settled
        print('FIT_PROMOTE', photo.name, previous.view.size, current.view.size, flush=True)
    return reused


def finish():
    edited_preview._read_small, focus_cache.confirm_fit, film_preview._stop = read, confirm, stop
    focus_cache._THUMBNAIL_PIXELS = normal
    try:
        assert len(promoted) == 2 and not oversized, (list(promoted), oversized)
        print('PASS two validated Fit promotions without native readback', flush=True)
    finally:
        stop()


edited_preview._read_small, focus_cache.confirm_fit, film_preview._stop = check_read, check_confirm, finish
