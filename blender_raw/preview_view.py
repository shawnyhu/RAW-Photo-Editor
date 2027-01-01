# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep the native Image Editor framing stable across preview size changes."""

from dataclasses import dataclass, field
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
    detail_visible: bool = True
    zoom_drawn: bool = field(default=True, compare=False)

    @property
    def size(self):
        return self.image_width, self.image_height


def detail_visible(space):
    """Only a normal color Viewer can display the transient Film texture."""
    image = space.image
    return bool(image and image.type == 'COMPOSITING' and image.use_view_as_render
                and space.mode == 'VIEW' and not space.show_repeat
                and space.display_channels in {'COLOR', 'COLOR_ALPHA'})


def _read_size(image):
    return tuple(image.size)


def _current_bounds(view, w, h):
    """Reject the previous View2D mask during an Image Editor resize.

    The header can draw with a new region width but the old mask. One
    pixel of window growth could then hide a one-pixel buffer mismatch.
    Probe just inside both edges and just outside each edge separately.
    """
    project = view.view_to_region
    unproject = view.region_to_view
    clipped = (12000, 12000)  # Blender's V2D_IS_CLIPPED on both axes.
    return (tuple(project(*unproject(w - .5, h - .5), clip=True)) == (w - 1, h - 1)
            and tuple(project(*unproject(w + .5, h * .5), clip=True)) == clipped
            and tuple(project(*unproject(w * .5, h + .5), clip=True)) == clipped)


def viewer_size(scene, area, region=None):
    """Confirm the actual Viewer buffer without asking for its CPU pixels.

    In Blender 5.3 Image.size acquires a host buffer, including for a GPU
    compositor. SpaceImageEditor.zoom uses the current buffer dimensions
    and View2D extent, even during the draw preceding pan/zoom restoration.
    Accept only a close match on both axes to a known, full-size canvas.
    Never infer buffer size from the intended zoom_percentage alone.
    """
    space = area.spaces.active
    image = space.image
    try:
        render = scene.render
        width, height = render.resolution_x, render.resolution_y
        if (image.type == 'COMPOSITING' and image.has_data and space.mode == 'VIEW'
                and render.resolution_percentage == 100 and min(width, height) > 256):
            if region is None:
                region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if region and region.type == 'WINDOW' and min(region.width, region.height) > 1:
                w, h = region.width, region.height
                u, v = region.view2d.region_to_view(0, 0)
                x, y = region.view2d.region_to_view(w, h)
                zx, zy = space.zoom
                dx, dy = (x - u) * zx, (y - v) * zy
                # Leave room for float32 rounding without accepting even
                # a one-pixel difference. Resize and stale views fall back.
                if (0. < zx <= 256. and 0. < zy <= 256. and dx > 0. and dy > 0.
                        and abs(w / dx - width) < .05 and abs(h / dy - height) < .05
                        and _current_bounds(region.view2d, w, h)):
                    return width, height
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError, OverflowError):
        pass
    return _read_size(image)


def completed_size(scene, viewer):
    """Use geometry only from an editor attached to this exact Viewer."""
    for window in bpy.context.window_manager.windows:
        if window.scene != scene:
            continue
        for area in window.screen.areas:
            if area.type == 'IMAGE_EDITOR' and area.spaces.active.image == viewer:
                return viewer_size(scene, area)
    return _read_size(viewer)


def _viewers(scene, *, check_size=True):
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
                    or not image.has_data):
                continue
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if (region and min(region.width, region.height) > 1
                    and (not check_size or min(viewer_size(scene, area, region)) > 0)):
                yield window, area, region


def _snapshot(window, area, region):
    space = area.spaces.active
    image = space.image
    key = (window.scene.session_uid, window.as_pointer(), window.screen.session_uid,
           area.as_pointer(), region.as_pointer(), image.session_uid)
    w, h = region.width, region.height
    u, v = region.view2d.region_to_view(0, 0)
    x, y = region.view2d.region_to_view(w, h)
    # The zoom setter is immediate. Until the next draw, View2D can
    # still describe Fit, including its old center before a simultaneous pan.
    zoom = space.zoom_percentage / 100.
    size = viewer_size(window.scene, area, region)
    drawn = isclose((x - u) * size[0] * zoom, w, abs_tol=1., rel_tol=.001)
    return ViewerSnapshot(key, w, h, zoom, *size, ((u + x) / 2., (v + y) / 2.),
                          detail_visible(space), drawn)


def capture_views(scene):
    """Read every visible photo Viewer without changing the active editor."""
    views = (_snapshot(*viewer) for viewer in _viewers(scene, check_size=False))
    return tuple(view for view in views if min(view.size) > 0)


def _same_aspect(before, after):
    # Transform and decoding may round the short edge to different pixels.
    ratio = max(after) / max(before)
    return all(abs(n - b * ratio) <= 2 * max(1., ratio) for n, b in zip(after, before))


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
        if not before or now.size == before.size or not _same_aspect(before.size, now.size):
            continue
        ratio = max(now.size) / max(before.size)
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


@dataclass(frozen=True)
class BrowseFocus:
    area: int
    region: int
    size: tuple
    point: tuple

    def matches(self, context):
        return (context.area.as_pointer(), context.region.as_pointer()) == (self.area, self.region)


def debug_viewer(scene):
    """An explicit Viewer can show a different canvas from the photograph."""
    from . import scene_pipeline
    active = scene.compositor_effects.active
    return active and any(effect == active for effect, _, _ in
                          scene_pipeline.node_instances(scene, 'CompositorNodeViewer'))


def _source_canvas(photo):
    """Only transfer a point when the displayed axes still match the Reader."""
    from . import adjust_effects, compositor, crop_node, film_bake, film_node, scene_pipeline
    scene = photo.scene
    if scene.animation_data or scene.render.resolution_percentage != 100 or debug_viewer(scene):
        return False
    reader = False
    for _, node, _ in scene_pipeline.upstream(scene):
        kind = node.bl_idname
        if kind == compositor.READER_TYPE:
            if reader or node.photo_uid != photo.uid:
                return False
            reader = True
        elif kind == crop_node.TYPE:
            # Reflections and half turns can leave both dimensions unchanged.
            try:
                if not node.node_tree or not film_bake.identity_card(node):
                    return False
            except KeyError:  # A manually edited Transform group.
                return False
        elif kind in film_node.FILM_TYPES:
            if not node.live_preview:
                return False
        elif (kind != compositor.DEVELOPER_TYPE and kind not in adjust_effects.PHOTO_NODES
              and kind not in adjust_effects.NODES and node.type not in {'GROUP_INPUT', 'REROUTE'}):
            return False
    return reader


def capture_focus(context, photo):
    from . import adaptive_preview, catalog, gallery
    space = context.space_data
    native = adaptive_preview.source_edge(photo)
    if not native or not space.image or not space.image.has_data:
        return
    view = _snapshot(context.window, context.area, context.region)
    if min(view.size) <= 0 or not at_actual_pixels(view.zoom * max(view.size), native) or not _source_canvas(photo):
        return
    reader_size = catalog.preview_size(photo.image)
    if view.size != reader_size:
        # A full Reader can arrive before Film finishes replacing the proxy.
        # Only that exact outgoing canvas is safe to inspect during a swap.
        swap = adaptive_preview._swap
        if (not swap or swap[:2] != (photo.scene.session_uid, photo.decode_key)
                or not _same_aspect(view.size, reader_size)
                or not any(v.key == view.key and v.size == view.size for v in swap[2])):
            return
    left, right = gallery.visible_horizontal_span(context)
    if right <= left:
        return
    point = (view.center[0] + (left + right - view.width) / (2 * view.zoom * view.image_width),
             view.center[1])
    if all(0. <= x <= 1. for x in point):
        return BrowseFocus(context.area.as_pointer(), context.region.as_pointer(), view.size, point)


def _focus_offset(context, point, center, size, zoom):
    from . import gallery
    # The Scopes sidebar can cover the native center of the Viewer.
    # Account for this at the target zoom in current image pixels.
    left, right = gallery.visible_horizontal_span(context)
    dx = (point[0] - center[0]) * size[0] + (context.region.width - left - right) / (2 * zoom)
    dy = (point[1] - center[1]) * size[1]
    return dx, dy


def restore_focus(context, photo, focus):
    """Keep an aligned view intact, or establish a known origin before panning."""
    from . import adaptive_preview, catalog, viewer_background
    space = context.space_data
    if (not focus.matches(context) or not viewer_background.is_viewer(context) or space.show_repeat
            or photo != adaptive_preview._visible() or not bpy.ops.image.view_pan.poll()):
        return False
    size = viewer_size(context.scene, context.area, context.region)
    if size != catalog.preview_size(photo.image) or not _same_aspect(focus.size, size) or not _source_canvas(photo):
        return False
    zoom = adaptive_preview.source_edge(photo) / max(size)
    if not zoom:
        return False
    if (size == focus.size and isclose(space.zoom_percentage, 100. * zoom, abs_tol=.001)
            and all(isclose(axis, zoom, rel_tol=1e-4) for axis in space.zoom)):
        # Reopening an identically sized cached Reader can preserve both
        # native offsets. A Fit/Pan cycle would introduce rounding drift.
        view = _snapshot(context.window, context.area, context.region)
        delta = _focus_offset(context, focus.point, view.center, size, zoom)
        if max(abs(value) for value in delta) * zoom < .01:
            return True
    if 'FINISHED' not in bpy.ops.image.view_all(fit_view=True):
        return False
    # Blender's Fit centers a texel. Starting from exactly (.5, .5) adds
    # half a proxy pixel on each arrow, magnified again during refinement.
    fitted = tuple(.5 + .5 / n for n in size)
    delta = _focus_offset(context, focus.point, fitted, size, zoom)
    bpy.ops.image.view_pan(offset=delta)
    space.zoom_percentage = 100. * zoom
    context.area.tag_redraw()
    return True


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
            if not bpy.ops.image.view_pan.poll():
                return False
            bpy.ops.image.view_pan(offset=_focus_offset(bpy.context, focus, view.center, view.size, zoom))
        area.spaces.active.zoom_percentage = 100. * zoom
        area.tag_redraw()
        return True
