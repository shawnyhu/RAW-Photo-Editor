# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure Fit revisits separately from the native six-effect Viewer.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 -P tests/fit_revisit_ui.py -P tests/adaptive_preview_ui.py \
    -- /path/to/fresh-marker --auto-look
"""
from pathlib import Path
import sys
from time import monotonic

import bpy
import gpu
import numpy as np

from bl_ext.user_default.raw_photo_editor import edited_preview, film_preview, focus_cache, gallery


assert not bpy.app.background and ('--auto-look' in sys.argv or '--large-fit' in sys.argv)
assert any(Path(arg).name == 'adaptive_preview_ui.py' for arg in sys.argv)
visits = []
probe = None
activate, stop = gallery._activate, film_preview._stop


def observe():
    # Read only the first actual cached draw in this visit. Native Viewer
    # pixels can be on a different framebuffer and have their own timing.
    if not visits or not focus_cache.active():
        return
    visit = visits[-1]
    state = focus_cache._overlay
    if visit.get('sampled') or not state.fit or bpy.context.area.as_pointer() != state.crop.view.key[3]:
        return
    visit['sampled'] = True  # A swallowed draw exception must fail verification.
    region = bpy.context.region
    request = edited_preview._fit_requests.get(bpy.context.window.as_pointer())
    if (request is not state.request or request.decode_key or request.uid != visit['uid']
            or not request.matches(bpy.context.window) or state.crop.stamp[1] != visit['uid']):
        return
    rgba = gpu.state.active_framebuffer_get().read_color(
        region.width//2 - 2, region.height//2 - 2, 4, 4, 4, 0, 'FLOAT')
    r, g, b, a = np.array(rgba, dtype=np.float32).reshape(-1, 4).mean(axis=0)
    visit['rgba'] = tuple(float(v) for v in (r, g, b, a))
    if (b-r if visit['blue'] else r-b) > .05:
        visit['paint'] = monotonic() - visit['start']
        print('FIT_PAINT', len(visits), visit['uid'], f'{visit["paint"]:.4f}s', visit['rgba'], flush=True)


def switched(context, index, photo, *args, **kwargs):
    global probe
    if probe is None:
        probe = bpy.types.SpaceImageEditor.draw_handler_add(observe, (), 'WINDOW', 'POST_PIXEL')
    visit = dict(uid=photo.uid, blue=photo.name.endswith('blue.jpg'),
                 stored=photo.scene.session_uid in focus_cache._fits, start=monotonic())
    visits.append(visit)
    result = activate(context, index, photo, *args, **kwargs)
    state = focus_cache._overlay
    visit['offered'] = bool(state and state.fit and state.request.uid == photo.uid)
    print('FIT_OFFER', len(visits), visit['stored'], visit['offered'], flush=True)
    return result


def verify():
    gallery._activate, film_preview._stop = activate, stop
    if probe is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(probe, 'WINDOW')
    try:
        assert len(visits) == 4 and not visits[0]['offered'], visits
        assert all('paint' in v for v in visits[1:]), visits
        assert not focus_cache.active() and not edited_preview._fit_requests
        print('PASS three edited Fit revisits painted before native completion', flush=True)
    finally:
        stop()


gallery._activate, film_preview._stop = switched, verify
