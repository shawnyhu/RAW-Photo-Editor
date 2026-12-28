# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep the native Image Editor framing stable across preview size changes."""

from dataclasses import dataclass
from math import isclose, isfinite

import bpy


@dataclass(frozen=True)
class ViewerSnapshot:
    # Never hold RNA references across a compositor job, undo or layout change.
    key: tuple
    width: int
    height: int
    zoom: float
    image_width: int
    image_height: int
    center: tuple

    @property
    def size(self):
        return self.image_width, self.image_height


def _viewers(scene):
    if bpy.app.background or not scene:
        return
    for window in bpy.context.window_manager.windows:
        if window.scene != scene:
            continue
        for area in window.screen.areas:
            if area.type != 'IMAGE_EDITOR':
                continue
            space = area.spaces.active
            image = space.image
            if (space.mode != 'VIEW' or not image or image.type != 'COMPOSITING'
                    or not image.has_data or min(image.size) <= 0):
                continue
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if region and min(region.width, region.height) > 1:
                yield window, area, region


def _snapshot(window, area, region):
    space = area.spaces.active
    image = space.image
    key = (window.scene.session_uid, window.as_pointer(), window.screen.session_uid,
           area.as_pointer(), region.as_pointer(), image.session_uid)
    w, h = region.width, region.height
    u, v = region.view2d.region_to_view(0, 0)
    x, y = region.view2d.region_to_view(w, h)
    # zoom_percentage tracks the native zoom even *before* the next redraw.
    # space.zoom is derived from the last draw and the current image size.
    return ViewerSnapshot(key, w, h, space.zoom_percentage / 100., *image.size,
                          ((u + x) / 2., (v + y) / 2.))


def capture_views(scene):
    """Read every visible photo Viewer without changing the active editor."""
    return tuple(_snapshot(*viewer) for viewer in _viewers(scene))


def restore_views(scene, snapshots):
    """Consume once when Viewer pixels change. Return the number of adjusted areas.

    Use the live pan and zoom so navigation during background work survives.
    Leave unrelated image editors and actual changes of composition alone.
    """
    previous = {view.key: view for view in snapshots}
    count = 0
    for window, area, region in _viewers(scene):
        now = _snapshot(window, area, region)
        before = previous.get(now.key)
        if not before or now.size == before.size:
            continue
        ratio = max(now.size) / max(before.size)
        # Transform and decoding may round the short edge to different pixels.
        if any(abs(n - b * ratio) > 2 * max(1., ratio) for n, b in zip(now.size, before.size)):
            continue
        space = area.spaces.active
        # View2D can still describe the old frame. Infer which image dimensions
        # its normalized center refers to, then scale the pan in image pixels.
        drawn = space.zoom[0] * now.image_width
        old_draw = isclose(drawn, now.zoom * before.image_width, rel_tol=1e-4)
        basis = before.size if old_draw else now.size
        delta = tuple((c - .5) * size * (new / old - 1.)
                      for c, size, old, new in zip(now.center, basis, before.size, now.size))
        if not all(map(isfinite, delta)):
            continue
        with bpy.context.temp_override(window=window, area=area, region=region):
            if not bpy.ops.image.view_pan.poll():
                continue
            # The native percentage setter preserves fractional pan offsets.
            # view_zoom_ratio rounds them and drifts across repeated switches.
            space.zoom_percentage = 100. * now.zoom / ratio
            bpy.ops.image.view_pan(offset=delta)
            area.tag_redraw()
            count += 1
    return count


def at_actual_pixels(displayed_edge, full_edge):
    return isclose(displayed_edge, full_edge, abs_tol=1., rel_tol=.001)


def toggle_actual_pixels(context, full_long_edge, *, focus=None):
    """Toggle Fit / 1:1, optionally centering a normalized point in this Viewer."""
    viewers = (v for v in _viewers(context.scene) if v[0] == context.window)
    viewer = max(viewers, key=lambda v: (v[1] == context.area, v[2].width * v[2].height),
                 default=None)
    if not viewer or not full_long_edge or full_long_edge <= 0:
        return False
    window, area, region = viewer
    if focus is not None and (area != context.area or not all(0. <= x <= 1. for x in focus)):
        return False
    view = _snapshot(*viewer)
    with bpy.context.temp_override(window=window, area=area, region=region):
        if at_actual_pixels(view.zoom * max(view.size), full_long_edge):
            return bpy.ops.image.view_all.poll() and 'FINISHED' in bpy.ops.image.view_all(fit_view=True)
        zoom = full_long_edge / max(view.size)
        if focus is not None:
            from . import gallery
            # The Scopes sidebar can cover the native center of the Viewer.
            # Account for this at the target zoom in current image pixels.
            if not bpy.ops.image.view_pan.poll():
                return False
            left, right = gallery.visible_horizontal_span(bpy.context)
            dx = (focus[0] - view.center[0]) * view.image_width + (view.width - left - right) / (2 * zoom)
            dy = (focus[1] - view.center[1]) * view.image_height
            bpy.ops.image.view_pan(offset=(dx, dy))
        area.spaces.active.zoom_percentage = 100. * zoom
        area.tag_redraw()
        return True
