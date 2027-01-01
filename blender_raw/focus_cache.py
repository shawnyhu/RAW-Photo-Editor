# SPDX-License-Identifier: GPL-3.0-or-later
"""Bridge Fit and pinned switches with pixels from an earlier completed Viewer.

Only the UI timer samples the photo. The gallery checks its input files and
graph before reuse. Drawing never reads a file, starts a job or binds an
Image. Native composition remains the authority for every switch.
"""
from collections import OrderedDict
from dataclasses import dataclass
from math import ceil, floor, isfinite
import os
import sys
import time

import bpy
from bpy.app.handlers import persistent
import gpu
from gpu_extras.presets import draw_texture_2d
import numpy as np

from . import (film_display, focus_memory, focus_stamp, native_effects, preview_guard, preview_view,
               viewer_background)


_MAX_BYTES = 64 << 20
_MAX_PHOTOS = 4
_entries = OrderedDict()
_fits = OrderedDict()
_FIT_BYTES = 32 << 20
# A four-megapixel Viewer already needs 64 MB of temporary float RGBA.
# Keep the larger, hard readback cutoff separate (also used for macOS).
_FIT_REUSE_PIXELS = 4_000_000
_THUMBNAIL_PIXELS = 12_000_000
_overlay = None
_handle = None
_watch = None
_waiting = None
prepared_draw = None

# On macOS 15 and 26 a full-size revisit can report completion while
# Blender's shared Viewer still holds the preceding scene's pixels.
_MAC_LARGE_REVISIT = sys.platform == 'darwin' and os.uname().release.split('.')[0] in {'24', '25'}


@dataclass
class _Crop:
    view: preview_view.ViewerSnapshot
    stamp: tuple
    origin: tuple
    pixels: np.ndarray
    native_keys: tuple = ()
    thumbnail: str = ''


@dataclass
class _Overlay:
    crop: _Crop
    request: object
    revision: int
    controls: tuple
    expires: float
    texture: object = None
    fit: bool = False


def dismiss():
    global _overlay
    if _overlay and _overlay.fit and getattr(_overlay.request, 'activate_by', 0.):
        _overlay.request.activate_by = -1.  # Expired, still requires a native refresh.
    _overlay = None


def clear_pinned():
    global _watch, _waiting
    if _overlay and not _overlay.fit:
        dismiss()
    _entries.clear()
    _watch = _waiting = None


@persistent
def clear(*_):
    dismiss()
    clear_pinned()
    _fits.clear()


def await_redraw(views):
    """View2D still has the old offset immediately after restoring a zoom."""
    global _waiting
    _waiting = views[0].key if len(views) == 1 else None


def _display(scene, space):
    return (space.mode == 'VIEW' and not space.show_repeat and space.image
            and space.image.type == 'COMPOSITING' and space.image.use_view_as_render
            and space.display_channels in {'COLOR', 'COLOR_ALPHA'}
            and bpy.data.colorspace.working_space == 'Linear Rec.709' and film_display._standard_srgb(scene))


def _bounds(view):
    # Bound the retained copy, including edge padding for subpixel rounding.
    w, h = view.size
    x, y = view.center
    # A full 1920 x 1080 viewport fits with two pixels of padding.
    for pad in (8, 2):
        left = max(0, floor(x*w - view.width/2) - pad)
        bottom = max(0, floor(y*h - view.height/2) - pad)
        right = min(w, ceil(x*w + view.width/2) + pad)
        top = min(h, ceil(y*h + view.height/2) + pad)
        if left < right and bottom < top and (right-left)*(top-bottom)*16 <= _MAX_BYTES//2:
            return left, bottom, right, top


def _covers(previous, view):
    # Reframing the same point can shift View2D by a fraction of a pixel.
    # Avoid reading a large Viewer again just because floor/ceil changed.
    if (not previous or previous.view.key != view.key or previous.view.size != view.size
            or previous.view.width != view.width or previous.view.height != view.height):
        return False
    x, y = previous.origin
    h, w = previous.pixels.shape[:2]
    iw, ih = view.size
    cx, cy = view.center
    return (x <= max(0, floor(cx*iw-view.width/2)-1) and x+w >= min(iw, ceil(cx*iw+view.width/2)+1)
            and y <= max(0, floor(cy*ih-view.height/2)-1) and y+h >= min(ih, ceil(cy*ih+view.height/2)+1))


def follow(photo, views, now, token):
    """Refresh once after a settled pan or enabling the pin without recompositing."""
    global _watch
    if (not token or _overlay or len(views) != 1 or abs(views[0].zoom - 1.) > .0001
            or not bpy.context.window_manager.blender_raw_keep_focus):
        _watch = None
        return
    view = views[0]
    if view.key == _waiting:
        return
    # A new completed frame already passed the thumbnail delay. Take it
    # on the first idle tick after View2D has drawn the restored position.
    # A subsequent pan of that same frame needs its own quiet period.
    if not _watch or _watch[1] is not token:
        _watch = (view, token, now)
    elif _watch[0] != view:
        _watch = (view, token, now + .7)
        return
    if now < _watch[2]:
        return
    _watch = (view, token, float('inf'))
    previous = _entries.get(view.key[0])
    if previous and previous.stamp[0] == token[2] and _covers(previous, view):
        return
    from . import catalog, edited_preview
    scene = photo.scene
    try:
        if (not _bounds(view) or scene.as_pointer() != token[0] or photo.uid != token[1]
                or photo.decode_key != token[3] or photo.packed or edited_preview.fitting(scene)
                or view.size != catalog.preview_size(photo.image) or edited_preview._signature(scene) != token
                or catalog.request(photo, 'preview')['key'] != photo.decode_key):
            return
        viewer = next((i for i in bpy.data.images if i.session_uid == view.key[-1]), None)
        if viewer and viewer.has_data:
            remember(scene, photo, token[2], None, viewer)
    except (AttributeError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return


def _read_crop(viewer, size, box):
    # RNA slices allocate and read the entire property on every access.
    # Read once after settling, then immediately release the staging array.
    data = np.empty(size[0]*size[1]*4, dtype=np.float32)
    viewer.pixels.foreach_get(data)
    x, y, right, top = box
    return data.reshape(size[1], size[0], 4)[y:top, x:right].copy(order='C')


def _fit_pixels(source):
    # Average linear pixels by strips, without another full-size buffer or
    # retaining the original. Include partial blocks along the last edges.
    height, width = source.shape[:2]
    step = ceil(max(width, height) / 1024)
    if step > 6 or min(width, height) < step * 8:
        return
    if step == 1:
        # Most first Fits are already 1024 px. Avoid the strip sums and
        # retain only the visible pixels, even if the array is a slice.
        if np.all(source[..., 3] == 1.) and np.isfinite(source).all():
            return source.copy(order='C')
        return
    h, w = ceil(height / step), ceil(width / step)
    pixels = np.zeros((h, w, 4), dtype=np.float32)
    for first in range(0, h, 16):
        rows = source[first*step:(first+16)*step]
        if not np.all(rows[..., 3] == 1.):
            return
        block = pixels[first:first+16]
        sums = rows[::step].copy()
        for offset in range(1, step):
            part = rows[offset::step]
            sums[:len(part)] += part
        for offset in range(step):
            part = sums[:, offset::step]
            block[:, :part.shape[1]] += part
    pixels *= 1. / (step * step)
    if width % step:
        pixels[:, -1] *= step / (width % step)
    if height % step:
        pixels[-1] *= step / (height % step)
    if np.isfinite(pixels).all():
        return pixels


def _remember_fit(scene, photo, stack, source, viewer):
    # Reuse the thumbnail readback only. Never force another full-size read.
    from . import adaptive_preview
    if (source is None or len(scene.compositor_effects) != 6 or photo.packed
            or focus_memory.available() < 512 << 20):
        return
    proxy = adaptive_preview.bound_limit(photo)
    if proxy:
        # Save only the same composited Fit that the user already saw. Never
        # read the native canvas, a screen framebuffer or another EXR for it.
        edge = adaptive_preview.source_edge(photo)
        height, width = source.shape[:2]
        if (proxy > 2560 or edge <= max(width, height)
                or edge * round(edge * min(width, height) / max(width, height)) <= _FIT_REUSE_PIXELS):
            return
    viewers = tuple(preview_view._viewers(scene))
    if len(viewers) != 1:
        return
    window, area, region = viewers[0]
    space = area.spaces.active
    if (not window.workspace.get('blender_raw_workspace') or space.image != viewer
            or not _display(scene, space)):
        return
    view = preview_view._snapshot(window, area, region)
    if view.size != source.shape[1::-1]:
        return
    stamp = focus_stamp.stamp(scene, photo, stack=stack)
    if not stamp:
        return
    keys = focus_stamp.native_keys(scene, photo, stamp, proxy) if proxy else ()
    if proxy and not keys:
        return
    previous = _fits.pop(scene.session_uid, None)
    if previous and previous.stamp == stamp:
        pixels = previous.pixels
    else:
        pixels = _fit_pixels(source)
    if pixels is None or pixels.nbytes > _FIT_BYTES:
        return
    while (len(_fits) >= _MAX_PHOTOS
           or sum(c.pixels.nbytes for c in _fits.values()) + pixels.nbytes > _FIT_BYTES):
        _fits.popitem(last=False)
    _fits[scene.session_uid] = _Crop(view, stamp, (0, 0), pixels, keys)


def remember_thumbnail(scene, stack, path):
    """Record a successfully saved thumbnail for this specific completed frame."""
    item = _fits.get(scene.session_uid)
    if item and item.stamp[0] == stack:
        item.thumbnail = str(path)


def confirm_fit(scene, photo, stack, viewer):
    """Promote a validated Fit, reporting whether its gallery thumbnail can stay."""
    from . import adaptive_preview, film_preview
    item = _fits.get(scene.session_uid)
    if not item or not item.native_keys:
        return
    try:
        manager = bpy.context.window_manager
        if (_overlay or not photo or adaptive_preview.bound_limit(photo)
                or manager.blender_raw_keep_focus or len(manager.windows) != 1):
            return
        (window, area, region), = preview_view._viewers(scene)
        if area.spaces.active.image != viewer or not _display(scene, area.spaces.active):
            return
        view = preview_view._snapshot(window, area, region)
        if (item.view.key != view.key or max(view.size) <= max(item.view.size)
                or view.size != (scene.render.resolution_x, scene.render.resolution_y)
                or item.stamp[0][2:4] != item.view.size or stack[2:4] != view.size
                or not preview_view._same_aspect(item.view.size, view.size)):
            return
        saved = bool(item.thumbnail and photo.get('edited_thumbnail_path') == item.thumbnail
                     and 'edited_thumbnail_bytes' in photo)
        stamp = focus_stamp.stamp(scene, photo, stack=stack)
        if not stamp:
            # A native Reader can precede the corresponding Film scan.
            # Keep the last finished thumbnail, never promote this mixed
            # frame. Binding the new scan triggers its own composite_post.
            return (saved and item.native_keys[0] == photo.decode_key and len(scene.compositor_effects) == 6
                    and film_preview._worker_phase(native_effects.effect_node(scene.compositor_effects[4])) is not None)
        if not focus_stamp.same_refinement(item.stamp, stamp, item.native_keys):
            _fits.pop(scene.session_uid, None)
            return
        # Future visits require the full stamp, including the original-size
        # scan, decode key and file identities, just like an ordinary Fit.
        _fits[scene.session_uid] = _Crop(view, stamp, (0, 0), item.pixels,
                                          thumbnail=item.thumbnail if saved else '')
        return saved
    except (AttributeError, IndexError, KeyError, MemoryError, OSError, ReferenceError, RuntimeError,
            TypeError, ValueError):
        return


def reuse_thumbnail(scene, photo, token, viewer, painted):
    """Skip only the gallery readback after an uninterrupted, unchanged Fit."""
    from . import adaptive_preview, edited_preview, jobs
    item, revision = painted
    try:
        manager = bpy.context.window_manager
        if (revision != preview_guard.focus_revision or _fits.get(scene.session_uid) is not item
                or item.native_keys or not item.thumbnail or not photo
                or photo.get('edited_thumbnail_path') != item.thumbnail or 'edited_thumbnail_bytes' not in photo
                or _overlay or edited_preview.fitting(scene) or manager.blender_raw_keep_focus
                or len(manager.windows) != 1 or adaptive_preview.bound_limit(photo)
                or bpy.app.is_job_running('RENDER') or jobs.export_running()):
            return False
        (window, area, region), = preview_view._viewers(scene)
        if area.spaces.active.image != viewer or not _display(scene, area.spaces.active):
            return False
        view = preview_view._snapshot(window, area, region)
        return (view.key == item.view.key and view.size == item.view.size == preview_view.viewer_size(scene, area, region)
                and view.size == (scene.render.resolution_x, scene.render.resolution_y)
                and item.stamp == focus_stamp.stamp(scene, photo, stack=token[2]))
    except (AttributeError, IndexError, KeyError, MemoryError, OSError, ReferenceError, RuntimeError,
            TypeError, ValueError):
        return False


def remember(scene, photo, stack, source, viewer):
    """Keep a Fit preview or a pinned crop from the validated linear frame."""
    from . import adaptive_preview, catalog, edited_preview
    manager = bpy.context.window_manager
    uid = scene.session_uid
    try:
        if (_overlay or len(manager.windows) != 1 or edited_preview.fitting(scene)
                or not photo or not photo.image or (source is None and not manager.blender_raw_keep_focus)):
            return
        size = source.shape[1::-1] if source is not None else preview_view.completed_size(scene, viewer)
        if catalog.preview_size(photo.image) != size:
            return
        if not manager.blender_raw_keep_focus:
            _remember_fit(scene, photo, stack, source, viewer)
            return
        viewers = tuple(preview_view._viewers(scene))
        if len(viewers) != 1:
            return
        window, area, region = viewers[0]
        view = preview_view._snapshot(window, area, region)
        if (view.key == _waiting or adaptive_preview._swap or area.spaces.active.image != viewer
                or view.size != size or abs(view.zoom - 1.) > .0001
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
        previous = _entries.pop(uid, None)
        if source is None:
            # Revisit the same field of view without a second large readback.
            if previous and previous.stamp == stamp and _covers(previous, view):
                _entries[uid] = previous
                return
            from . import jobs
            if (preview_guard.busy() or jobs.export_running() or adaptive_preview.running()
                    or not focus_memory.permits(size)):
                return
            crop = _read_crop(viewer, size, box)
        else:
            crop = source[y:top, x:right]
        if not np.all(crop[..., 3] == 1.) or not np.isfinite(crop).all():
            return
        while (len(_entries) >= _MAX_PHOTOS
               or sum(c.pixels.nbytes for c in _entries.values()) + crop.nbytes > _MAX_BYTES):
            _entries.popitem(last=False)
        # A contiguous slice can still hold the whole photograph alive.
        _entries[uid] = _Crop(view, stamp, (x, y), crop if source is None else crop.copy(order='C'))
    except (AttributeError, IndexError, KeyError, MemoryError, OSError, ReferenceError, RuntimeError,
            TypeError, ValueError):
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


def _refresh_large(scene, request):
    from . import compositor
    if request.interrupted or preview_guard.busy():
        # Drain the earlier scene first. Only the current request's timer
        # may force evaluation, and only after Blender releases the graph.
        request.refresh_large = request.interrupted = True
    else:
        compositor.tag_preview_effects(scene)


def fit_candidate(scene):
    """Scheduling hint only. show_fit must validate the complete stamp before any draw."""
    item = _fits.get(scene.session_uid)
    if not item or item.native_keys:
        return False
    w, h = item.view.size
    return (_FIT_REUSE_PIXELS < w*h <= _THUMBNAIL_PIXELS
            and (w, h) == (scene.render.resolution_x, scene.render.resolution_y))


def show_fit(context, photo):
    """Bridge a normal return while Blender composites the same canvas again."""
    global _overlay
    from . import catalog, edited_preview, jobs
    if not _fits or bpy.app.background or not context.window:
        return
    window = context.window
    request = edited_preview._fit_requests.get(window.as_pointer())
    try:
        scene = window.scene
        item = _fits.get(scene.session_uid)
        if (not item or item.native_keys or not request or request.focus or request.decode_key
                or not request.matches(window)
                or request.uid != photo.uid or context.window_manager.blender_raw_keep_focus
                or len(context.window_manager.windows) != 1 or not window.workspace.get('blender_raw_workspace')
                or bpy.app.is_job_running('RENDER') or jobs.export_running() or photo.status != 'Ready'):
            return
        viewers = tuple(preview_view._viewers(scene))
        if len(viewers) != 1:
            return
        _, area, region = viewers[0]
        space = area.spaces.active
        if not _display(scene, space) or preview_view.viewer_size(scene, area, region) != item.view.size:
            return
        if (item.stamp != focus_stamp.stamp(scene, photo)
                or catalog.request(photo, 'preview')['key'] != photo.decode_key):
            _fits.pop(scene.session_uid, None)
            return
        # Assigning the shared Viewer can bring back the zoom used at
        # proxy resolution. Establish this switch's intended Fit now, before
        # its first draw, only when the old and new canvases already agree.
        w, h = item.view.size
        fill = space.zoom_percentage / 100. * max(w / region.width, h / region.height)
        if not .9 <= fill <= 1.01:
            if preview_guard.busy() or window.modal_operators:
                return
            with context.temp_override(window=window, area=area, region=region):
                if not bpy.ops.image.view_all.poll() or bpy.ops.image.view_all(fit_view=True) != {'FINISHED'}:
                    return
        if w*h > _THUMBNAIL_PIXELS and _MAC_LARGE_REVISIT:
            _refresh_large(scene, request)
        _fits.move_to_end(scene.session_uid)
        _overlay = _Overlay(item, request, preview_guard.focus_revision, _controls(scene),
                            time.monotonic() + 8., fit=True)
        request.cached_fit = True
        area.tag_redraw()
    except (AttributeError, IndexError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        dismiss()
    finally:
        edited_preview.resume_missed_fit(window, request)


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
        large = item.view.image_width * item.view.image_height > 12_000_000
        if large and _MAC_LARGE_REVISIT:
            _refresh_large(scene, request)
        # A busy software compositor can take several seconds even for a
        # small image. The matching composite, edits or a new selection
        # retire this overlay immediately. Time is only a last-resort guard.
        lifetime = 30. if large else 8.
        _overlay = _Overlay(item, request, preview_guard.focus_revision, _controls(scene),
                            time.monotonic() + lifetime)
        context.area.tag_redraw()
    except (AttributeError, IndexError, KeyError, ReferenceError, RuntimeError, TypeError, ValueError):
        dismiss()


def reap():
    """Drop the texture on the main thread, including for a closed Viewer."""
    from . import edited_preview
    state = _overlay
    if state and (state.request.decode_key or state.revision != preview_guard.focus_revision
                  or edited_preview._fit_requests.get(state.crop.view.key[1]) is not state.request
                  or (time.monotonic() >= state.expires and not bpy.app.is_job_running('COMPOSITE'))):
        dismiss()


def _position(context, state):
    scene, space = context.scene, context.space_data
    pinned = context.window_manager.blender_raw_keep_focus
    if (not state.request.matches(context.window) or (state.fit and pinned) or (not state.fit and not pinned)
            or len(context.window_manager.windows) != 1 or not _display(scene, space)
            or bpy.app.is_job_running('RENDER') or _controls(scene) != state.controls
            or any(a.type == 'NODE_EDITOR' and a.ui_type == 'CompositorNodeTree'
                   and a.spaces.active.edit_tree for a in context.window.screen.areas)):
        return
    old = state.crop.view
    live = preview_view._snapshot(context.window, context.area, context.region)
    if (old.key != live.key or old.size != live.size or live.width != old.width or live.height != old.height
            or (not state.fit and abs(live.zoom - 1.) > .0001)):
        return
    bounds = viewer_background.image_bounds(context.region)
    if not bounds or not all(map(isfinite, bounds)):
        return
    u, v, right, top = bounds
    w, h = old.size
    if state.fit:
        # Only cover a centered native Fit. Leave zoom, pan, resize, and
        # any view too large for the retained texture to Blender.
        width, height = right-u, top-v
        th, tw = state.crop.pixels.shape[:2]
        if (viewer_background.is_viewer(context) and not context.window.modal_operators
                and .9 <= max(width/live.width, height/live.height) <= 1.01
                and max(abs(u+right-live.width), abs(v+top-live.height)) <= 4.
                and max(width/tw, height/th) <= 1.5 and abs(width/w-height/h) < .001):
            return u, v
        return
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


def handoff_token(scene, photo, request):
    """A warm return already has a crop. Never use this to authorize a draw.

    The only work we may skip is capturing the same thumbnail/crop again.
    A new visit always revalidates the entire stack and source in show().
    """
    state = _overlay
    if (not state or state.fit or state.request is not request or request.interrupted or request.decode_key
            or not state.texture or state.revision != preview_guard.focus_revision
            or time.monotonic() >= state.expires):
        return False
    try:
        manager = bpy.context.window_manager
        view = state.crop.view
        if (len(manager.windows) == 1 and manager.blender_raw_keep_focus
                and request.matches(manager.windows[0]) and state.controls == _controls(scene)
                and photo and photo.image and photo.status == 'Ready' and not photo.error
                and photo.decode_key == state.crop.stamp[3]
                and (view.image_width * view.image_height > 12_000_000 or 'edited_thumbnail_bytes' in photo)
                and not bpy.app.is_job_running('RENDER')):
            return scene.as_pointer(), photo.uid, state.crop.stamp[0], photo.decode_key
    except (AttributeError, IndexError, KeyError, ReferenceError, RuntimeError, TypeError, ValueError):
        return False


def _draw():
    global _waiting
    # Match the actual Image Editor paint. No reads, operators or timers here.
    pending = prepared_draw
    if pending and not pending.painted:
        ctx = bpy.context
        image = ctx.space_data.image
        if image and pending.view.key == (ctx.scene.session_uid, ctx.window.as_pointer(), ctx.screen.session_uid,
                                          ctx.area.as_pointer(), ctx.region.as_pointer(), image.session_uid):
            pending.painted = True
    if (_waiting and bpy.context.area.as_pointer() == _waiting[3]
            and bpy.context.scene.session_uid == _waiting[0]
            and bpy.context.region.as_pointer() == _waiting[4]):
        _waiting = None  # Only signal the scheduler. Never read pixels here.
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
            if state.fit:
                _, _, right, top = viewer_background.image_bounds(bpy.context.region)
                w, h = right-pos[0], top-pos[1]
            draw_texture_2d(state.texture, pos, w, h, is_scene_linear_with_rec709_srgb_target=True)
            if state.fit and not state.request.verify_pixels:
                state.request.painted = state.crop, state.revision
        finally:
            gpu.state.depth_test_set(depth)
            gpu.state.blend_set(blend)
    except Exception as exc:
        dismiss()
        print("Photo preview unavailable:", exc)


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
