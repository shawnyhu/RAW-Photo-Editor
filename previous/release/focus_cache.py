# SPDX-License-Identifier: GPL-3.0-or-later
"""Bridge a pinned arrow-key switch with pixels from an earlier completed Viewer.

Only the UI timer copies a crop. The gallery checks its input files and
graph before reuse. Drawing never reads a file, starts a job or binds an
Image. Native composition remains the authority for every switch.
"""
from collections import OrderedDict
from dataclasses import dataclass
from math import ceil, floor, isfinite
import time

import bpy
from bpy.app.handlers import persistent
import gpu
from gpu_extras.presets import draw_texture_2d
import numpy as np

from . import film_display, focus_stamp, native_effects, preview_guard, preview_view, viewer_background


_MAX_BYTES = 64 << 20
_MAX_PHOTOS = 4
_entries = OrderedDict()
_overlay = None
_handle = None


@dataclass
class _Crop:
    view: preview_view.ViewerSnapshot
    stamp: tuple
    origin: tuple
    pixels: np.ndarray


@dataclass
class _Overlay:
    crop: _Crop
    request: object
    revision: int
    controls: tuple
    expires: float
    texture: object = None


def dismiss():
    global _overlay
    _overlay = None


@persistent
def clear(*_):
    dismiss()
    _entries.clear()


def _display(scene, space):
    return (space.mode == 'VIEW' and not space.show_repeat and space.image
            and space.image.type == 'COMPOSITING' and space.image.use_view_as_render
            and space.display_channels in {'COLOR', 'COLOR_ALPHA'}
            and bpy.data.colorspace.working_space == 'Linear Rec.709' and film_display._standard_srgb(scene))


def _bounds(view):
    # The full Viewer is already in memory for the edited thumbnail. Bound
    # the additional copy, including edge padding for subpixel rounding.
    w, h = view.size
    x, y = view.center
    left = max(0, floor(x*w - view.width/2) - 8)
    bottom = max(0, floor(y*h - view.height/2) - 8)
    right = min(w, ceil(x*w + view.width/2) + 8)
    top = min(h, ceil(y*h + view.height/2) + 8)
    if left >= right or bottom >= top or (right-left)*(top-bottom)*16 > _MAX_BYTES//2:
        return
    return left, bottom, right, top


def remember(scene, photo, stack, source, viewer):
    """Copy only the visible, opaque part of a validated linear RGBA frame."""
    from . import adaptive_preview, edited_preview
    manager = bpy.context.window_manager
    uid = scene.session_uid
    if not manager.blender_raw_keep_focus:
        return
    _entries.pop(uid, None)
    try:
        if (_overlay or len(manager.windows) != 1 or edited_preview.fitting(scene)
                or not photo or not photo.image or photo.image.size[:] != source.shape[1::-1]):
            return
        viewers = tuple(preview_view._viewers(scene))
        if len(viewers) != 1:
            return
        window, area, region = viewers[0]
        view = preview_view._snapshot(window, area, region)
        if (area.spaces.active.image != viewer or view.size != source.shape[1::-1] or abs(view.zoom - 1.) > .0001
                or adaptive_preview.source_edge(photo) != max(view.size)
                or not _display(scene, area.spaces.active)):
            return
        box = _bounds(view)
        if not box:
            return
        stamp = focus_stamp.stamp(scene, photo, stack=stack)
        if not stamp:
            return
        x, y, right, top = box
        crop = source[y:top, x:right]
        if not np.all(crop[..., 3] == 1.) or not np.isfinite(crop).all():
            return
        while (len(_entries) >= _MAX_PHOTOS
               or sum(c.pixels.nbytes for c in _entries.values()) + crop.nbytes > _MAX_BYTES):
            _entries.popitem(last=False)
        # A contiguous slice can still hold the whole photograph alive.
        _entries[uid] = _Crop(view, stamp, (x, y), crop.copy(order='C'))
    except (AttributeError, IndexError, KeyError, MemoryError, ReferenceError, RuntimeError, TypeError, ValueError):
        return  # A thumbnail must never depend on successful caching.


def _controls(scene):
    # Native enable flags, order and exposure can bypass RNA node callbacks.
    effects = scene.compositor_effects
    render = scene.render
    return (scene.frame_current_final, render.resolution_percentage, render.resolution_x, render.resolution_y,
            render.pixel_aspect_x, render.pixel_aspect_y, render.compositor_device, render.compositor_precision,
            tuple((e.node_group.session_uid, e.enable_for_preview, native_effects.effect_node(e).mute) for e in effects),
            native_effects.get_input_value(effects[1], 'Exposure'))


def bound_raster(photo):
    """Check the pinned pair without writing into a running compositor."""
    from . import catalog
    scene = photo.scene
    item = _entries.get(scene.session_uid) if scene else None
    if not item or photo.packed or not catalog.is_raster(photo):
        return False
    try:
        if item.stamp != focus_stamp.stamp(scene, photo):
            return False
        node = native_effects.effect_node(scene.compositor_effects[1])
        return (node.auto_exposure != 'SMART'
                and catalog.request(photo, 'preview')['key'] == photo.decode_key
                and catalog.request(photo, 'preview', recipe=node)['key'] == photo.decode_key)
    except (AttributeError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return False


def show(context, photo, request):
    global _overlay
    dismiss()
    scene = context.window.scene
    item = _entries.get(scene.session_uid)
    if item is None:
        return
    try:
        if (not request.focus or request.decode_key or not request.matches(context.window)
                or not request.focus.matches(context) or request.focus.size != item.view.size
                or not context.window_manager.blender_raw_keep_focus or len(context.window_manager.windows) != 1
                or not _display(scene, context.space_data) or bpy.app.is_job_running('RENDER')):
            return
        if not photo or photo.status != 'Ready':
            return
        if item.stamp != focus_stamp.stamp(scene, photo):
            _entries.pop(scene.session_uid, None)
            return
        _entries.move_to_end(scene.session_uid)
        _overlay = _Overlay(item, request, preview_guard.focus_revision, _controls(scene),
                            time.monotonic() + (8. if request.interrupted else 2.))
        context.area.tag_redraw()
    except (AttributeError, IndexError, KeyError, ReferenceError, RuntimeError, TypeError, ValueError):
        dismiss()


def reap():
    """Drop the texture on the main thread, including for a closed Viewer."""
    from . import edited_preview
    state = _overlay
    if state and (state.request.decode_key or state.revision != preview_guard.focus_revision
                  or edited_preview._fit_requests.get(state.crop.view.key[1]) is not state.request
                  or time.monotonic() >= state.expires):
        dismiss()


def _position(context, state):
    scene, space = context.scene, context.space_data
    if (not state.request.matches(context.window) or not context.window_manager.blender_raw_keep_focus
            or len(context.window_manager.windows) != 1 or not _display(scene, space)
            or bpy.app.is_job_running('RENDER') or _controls(scene) != state.controls):
        return
    old = state.crop.view
    live = preview_view._snapshot(context.window, context.area, context.region)
    if (old.key != live.key or old.size != live.size or live.width != old.width or live.height != old.height
            or abs(live.zoom - 1.) > .0001):
        return
    bounds = viewer_background.image_bounds(context.region)
    if not bounds or not all(map(isfinite, bounds)):
        return
    u, v, right, top = bounds
    w, h = old.size
    if max(abs(right-u-w), abs(top-v-h)) > .05:
        return
    dx, dy = preview_view._focus_offset(context, state.request.focus.point, live.center, live.size, 1.)
    if max(abs(dx), abs(dy)) > .1:
        return
    x, y = state.crop.origin
    height, width = state.crop.pixels.shape[:2]
    if (u+x > max(0., u)+.01 or v+y > max(0., v)+.01
            or u+x+width < min(live.width, right)-.01 or v+y+height < min(live.height, top)-.01):
        return
    return u+x, v+y


def active():
    return _overlay is not None and _overlay.texture is not None


def _draw():
    state = _overlay
    if not state or bpy.context.area.as_pointer() != state.crop.view.key[3]:
        return
    try:
        reap()
        if not _overlay:
            return
        pos = _position(bpy.context, state)
        if pos is None:
            dismiss()
            return
        pixels = state.crop.pixels
        h, w = pixels.shape[:2]
        if state.texture is None:
            data = gpu.types.Buffer('FLOAT', pixels.size, pixels.ravel())
            state.texture = gpu.types.GPUTexture((w, h), format='RGBA16F', data=data)
        blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
        try:
            gpu.state.blend_set('NONE')
            gpu.state.depth_test_set('NONE')
            draw_texture_2d(state.texture, pos, w, h, is_scene_linear_with_rec709_srgb_target=True)
        finally:
            gpu.state.depth_test_set(depth)
            gpu.state.blend_set(blend)
    except Exception as exc:
        dismiss()
        print("Pinned photo preview unavailable:", exc)


def register():
    global _handle
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        handlers.append(clear)
    _handle = bpy.types.SpaceImageEditor.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    clear()
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        handlers.remove(clear)
    if _handle is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
