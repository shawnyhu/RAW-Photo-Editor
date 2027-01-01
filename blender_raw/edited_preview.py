# SPDX-License-Identifier: GPL-3.0-or-later
"""Frame the selected photo in the Viewer and capture its color-managed thumbnail."""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import tempfile
import time

import bpy
from bpy.app.handlers import persistent
import numpy as np

from . import catalog, compositor, focus_cache, jobs, preview_view


_finished = None
_settled = None
_returned = None
_fit_requests = {}
_deferred = {}


@dataclass
class _FitRequest:
    screen_id: int
    scene_id: int
    uid: str
    fallback: float = 0.
    decode_key: str = ''
    focus: preview_view.BrowseFocus | None = None
    interrupted: bool = False
    refresh_large: bool = False
    cached_fit: bool = False
    # Unlike interrupted, this stays set after the recovery composite.
    verify_pixels: bool = False
    painted: tuple | None = None
    activate_by: float = 0.

    def matches(self, window):
        return (window and window.screen.session_uid == self.screen_id
                and window.scene.session_uid == self.scene_id
                and window.scene.get(compositor.PHOTO_TAG) == self.uid)


def fit_on_switch(context, scene, uid, deferred=(), *, verify_pixels=False):
    if bpy.app.background:
        return
    _cancel()
    focus_cache.dismiss()
    for window in context.window_manager.windows:
        if (window == context.window or window.scene == scene) and any(a.type == 'IMAGE_EDITOR' for a in window.screen.areas):
            if window == context.window:
                key = window.as_pointer()
                if key in _deferred and _deferred[key][0] != window.screen.session_uid:
                    _resume(key)
                _deferred.pop(key, None)
                if deferred:
                    _deferred[key] = (window.screen.session_uid, deferred)
            key = window.as_pointer()
            previous = _fit_requests.get(key)
            _fit_requests[key] = _FitRequest(window.screen.session_uid, scene.session_uid, uid,
                                             interrupted=bool(previous),
                                             verify_pixels=bool(previous or deferred or verify_pixels))
    _schedule_fit()


def defer_cached_fit(context, photo):
    """Let a cached Fit get the first redraw before explicitly requesting a full composite."""
    window = context.window
    if (bpy.app.background or not window or len(context.window_manager.windows) != 1
            or context.window_manager.blender_raw_keep_focus or not window.workspace.get('blender_raw_workspace')
            or not photo.image or not catalog.preview_ready(photo.image) or photo.status != 'Ready' or photo.packed):
        return False
    # The gallery activates on mouse release, just before its modal operator exits.
    modal = window.modal_operators
    if modal and (len(modal) != 1 or modal.get('BLENDER_RAW_OT_gallery_click') is None):
        return False
    request = _fit_requests.get(window.as_pointer())
    if (not request or request.verify_pixels or not request.matches(window) or photo.uid != request.uid
            or not focus_cache.fit_candidate(window.scene) or jobs.export_running()):
        return False
    # show_fit runs later in the same operator, after Reader validation.
    # A missed draw or an invalidated overlay must not strand the refresh.
    request.activate_by = time.monotonic() + .10
    return True


def resume_missed_fit(window, request):
    # Don't wait even one timer tick if the full stamp or framing check failed.
    if (request and request.activate_by and not request.cached_fit and not request.decode_key
            and request.matches(window) and not bpy.app.is_job_running('COMPOSITE')
            and not bpy.app.is_job_running('RENDER') and not jobs.export_running()):
        request.activate_by = 0.
        effects = window.scene.compositor_effects
        if effects.active:
            effects.active = effects.active


def fitting(scene):
    return any(item.scene_id == scene.session_uid for item in _fit_requests.values())


def browse_focus(context):
    from . import adaptive_preview
    if not context.window_manager.blender_raw_keep_focus:
        return
    pending = _fit_requests.get(context.window.as_pointer())
    if pending:
        # A rapid second press can arrive with no Reader, or the old Viewer
        # still on screen. Continue only the original, deliberate inspection.
        if pending.matches(context.window) and pending.focus and pending.focus.matches(context):
            return pending.focus
        return
    photo = adaptive_preview._visible()
    if photo and photo.scene == context.scene:
        return preview_view.capture_focus(context, photo)


def keep_browse_focus(context, uid, focus):
    request = _fit_requests.get(context.window.as_pointer())
    if request and request.uid == uid and request.matches(context.window):
        request.focus = focus
        focus_cache.show(context, catalog.lookup_photo(context.window.scene, uid), request)


def awaiting_viewer(context):
    """True only for the temporarily empty editor waiting for a new Reader."""
    entry = _deferred.get(context.window.as_pointer())
    return bool(entry and entry[0] == context.screen.session_uid and context.area.as_pointer() in entry[1])


def _schedule_fit(*, ready=False):
    if not _fit_requests:
        return
    if bpy.app.timers.is_registered(_fit_views):
        if not ready:
            return
        # A completed frame should not wait out the 150 ms retry
        # for a busy compositor. Keep all image operators on the UI timer.
        bpy.app.timers.unregister(_fit_views)
    bpy.app.timers.register(_fit_views, first_interval=0. if ready else .05)


def reader_ready(photo):
    """Attach a deferred Viewer on the next UI tick instead of waiting for the retry."""
    if any(key in _deferred and request.uid == photo.uid and request.scene_id == photo.scene.session_uid
           for key, request in _fit_requests.items()):
        _schedule_fit(ready=True)


def _resume(key, window=None):
    screen_id, areas = _deferred.pop(key)
    screen = next((s for s in bpy.data.screens if s.session_uid == screen_id), None)
    if not screen:
        return
    restored = False
    for area in screen.areas:
        if (area.as_pointer() in areas and area.type == 'IMAGE_EDITOR' and not area.spaces.active.image):
            viewer = compositor.viewer_image()
            if viewer:
                viewer.use_view_as_render = True
                area.spaces.active.image = viewer
                area.tag_redraw()
                restored = True
    if restored and window and window.screen == screen:
        effects = window.scene.compositor_effects
        if effects.active:
            effects.active = effects.active


@persistent
def _restore_viewers(*_):
    # Never serialize an intentionally empty editor while an import is running.
    for key in tuple(_deferred):
        _resume(key)


def _fit_views():
    windows = {w.as_pointer(): w for w in bpy.context.window_manager.windows}
    busy = bpy.app.is_job_running("COMPOSITE")
    retry = False
    finishing = False
    # Finish other windows first. While a second Viewer of the same scene
    # still awaits Fit, adaptive_preview._visible() cannot restore the pin.
    for key, request in sorted(_fit_requests.items(), key=lambda item: item[1].focus is not None):
        window = windows.get(key)
        if not request.matches(window):
            if key in _deferred:
                _resume(key)
            del _fit_requests[key]
            continue
        scene = window.scene
        uid = request.uid
        photo = catalog.lookup_photo(scene, uid)
        if key in _deferred:
            if busy or (photo and not photo.image and not photo.error and jobs.developing(uid)):
                retry = True
                continue
            _resume(key, window)
            # Fit only after Blender has evaluated the newly attached Viewer.
            retry = True
            continue
        viewers = [a for a in window.screen.areas if a.type == 'IMAGE_EDITOR'
                   and a.spaces.active.image and a.spaces.active.image.type == 'COMPOSITING']
        if not viewers or not photo or photo.error:
            del _fit_requests[key]
            continue
        if photo.status != 'Ready' or not photo.image or busy:
            retry |= busy or jobs.developing(uid)
            if (busy and request.focus and request.decode_key and request.decode_key == photo.decode_key
                    and time.monotonic() < request.fallback):
                finishing = True
            continue
        if request.interrupted and (request.focus or request.cached_fit):
            # A→B→A can deliver an old A completion followed by a B write
            # into the shared Viewer. Drain both before asking for one fresh A.
            if jobs.developing(uid) or bpy.app.is_job_running('RENDER'):
                retry = True
                continue
            request.verify_pixels = True
            request.interrupted = False
            if scene.compositor_effects.active and not preview_view.debug_viewer(scene):
                request.fallback = time.monotonic() + 2.
                if request.refresh_large:
                    request.refresh_large = False
                    compositor.tag_preview_effects(scene)
                scene.compositor_effects.active = scene.compositor_effects.active
                retry = True
                continue
        if request.activate_by:
            if bpy.app.is_job_running('RENDER') or jobs.export_running():
                retry = True
                continue
            # A native composite triggered by the switch itself may have
            # completed before the timer. Never schedule a duplicate.
            if request.cached_fit and not request.verify_pixels and not request.painted and not request.decode_key:
                if not window.modal_operators and time.monotonic() < request.activate_by:
                    finishing = True
                    continue
            request.activate_by = 0.
            if not request.decode_key and scene.compositor_effects.active:
                scene.compositor_effects.active = scene.compositor_effects.active
                retry = True
                continue
        size = preview_view.viewer_size(scene, viewers[0])
        # Until the new image arrives, Blender can still expose the previous
        # photo's canvas. Edited graphs may produce a custom-sized Viewer.
        if min(size) <= 0:
            continue
        # Two consecutive shots often have identical dimensions. Wait for a
        # completed frame of this Reader before moving the inspection point.
        focus = request.focus if bpy.context.window_manager.blender_raw_keep_focus else None
        if (size != (scene.render.resolution_x, scene.render.resolution_y)
                or ((focus or request.cached_fit) and request.decode_key != photo.decode_key)):
            focus = None
            # A composite of the initial 1920 x 1080 placeholder can complete
            # before the Reader. Only permit a custom canvas after a settled
            # composite of this decode. Most photos take the exact-size path.
            if jobs.developing(uid):
                retry = True
                continue
            if not request.fallback:
                request.verify_pixels = True
                # A new switch can cancel the previous job and swallow the
                # next Viewer update. Ask once after the Reader settles.
                # Only a matching composite_post may restore the pin.
                if ((request.focus or request.cached_fit) and not request.decode_key and not bpy.app.is_job_running("RENDER")
                        and scene.compositor_effects.active and not preview_view.debug_viewer(scene)):
                    scene.compositor_effects.active = scene.compositor_effects.active
                # Explicit Viewer nodes opt out of thumbnail capture and never
                # receive a signature. Bound this wait independently of it.
                request.fallback = time.monotonic() + 2.
                retry = True
                continue
            if time.monotonic() < request.fallback:
                retry = True
                continue
        del _fit_requests[key]
        for area in viewers:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            if region:
                with bpy.context.temp_override(window=window, area=area, region=region):
                    if bpy.ops.image.view_all.poll():
                        if focus and preview_view.restore_focus(bpy.context, photo, focus):
                            from . import adaptive_preview
                            adaptive_preview.request_actual_pixels(photo)
                        else:
                            bpy.ops.image.view_all(fit_view=True)
    focus_cache.reap()
    if finishing:
        return .02
    return .15 if retry else None


def _signature(scene):
    from . import scene_pipeline
    if not scene or not scene.get(compositor.STUDIO_TAG):
        return None
    uid = scene.get(compositor.PHOTO_TAG)
    photo = catalog.lookup_photo(scene, uid)
    if not photo or not photo.image or not photo.decode_key or photo.status != 'Ready' or jobs.developing(uid):
        return None
    if preview_view.debug_viewer(scene):
        return None
    return (scene.as_pointer(), uid, scene_pipeline.stack_signature(scene), photo.decode_key)


@persistent
def _cancel(*_):
    global _finished, _settled, _returned
    _finished = _settled = _returned = None
    focus_cache.prepared_draw = None
    for request in tuple(_fit_requests.values()):
        request.verify_pixels = True


@persistent
def _post(scene, *_):
    global _finished, _settled, _returned
    # Blender 5.3 can run composite_pre on the compositor thread. Traversing
    # the stack there invokes Python property callbacks concurrently with the
    # UI. Observe only completed frames and revalidate on the main timer.
    _finished = _settled = _returned = None
    focus_cache.prepared_draw = None
    if bpy.app.background:
        return
    uid = scene.get(compositor.PHOTO_TAG)
    if not uid or not any(w.scene == scene for w in bpy.context.window_manager.windows):
        return
    if any(r.interrupted and (r.focus or r.cached_fit) and r.scene_id == scene.session_uid for r in _fit_requests.values()):
        return  # Only the compositor request sent after the burst can commit.
    if len(_fit_requests) == 1 and focus_cache.active():
        request = next(iter(_fit_requests.values()))
        photo = catalog.lookup_photo(scene, uid)
        if (request.scene_id == scene.session_uid and request.uid == uid
                and (previous := focus_cache.handoff_token(scene, photo, request))
                and not jobs.developing(uid) and not preview_view.debug_viewer(scene)):
            # The native completion still drives the handoff. Do not traverse
            # the same graph twice or read back the Viewer for a duplicate.
            request.decode_key = photo.decode_key
            request.fallback = time.monotonic() + .75
            _settled = previous
            _schedule_fit(ready=True)
            return
    token = _signature(scene)
    if token:
        from . import adaptive_preview
        swap = adaptive_preview._swap
        if swap and swap[:2] == (scene.session_uid, token[-1]):
            # Restore Fit or the live pan on the next UI tick, not up to
            # 200 ms later when polling an in-flight Film pass.
            jobs._wake_scheduler()
    if _fit_requests:
        matched = ready = False
        for request in tuple(_fit_requests.values()):
            if request.scene_id == scene.session_uid and request.uid == uid:
                matched = True
                if token:
                    if (len(_fit_requests) == 1 and request.cached_fit and request.painted
                            and not request.verify_pixels and not request.interrupted and not request.decode_key):
                        _returned = token, request.painted
                    request.decode_key = token[-1]
                    if not request.fallback:
                        request.fallback = time.monotonic() + .75
                    ready = True
        if matched:
            _schedule_fit(ready=ready)
    if token:
        _finished = token
        if not bpy.app.timers.is_registered(_commit):
            bpy.app.timers.register(_commit, first_interval=.35)
        canvas = adaptive_preview._idle_canvas
        views = canvas.prepared_view
        if (not _fit_requests and not adaptive_preview._swap and views and len(views) == 1
                and canvas.prepared == (uid, token[-1]) and views[0].detail_visible and views[0].zoom < .96
                and views[0].image_width * views[0].image_height <= focus_cache._FIT_REUSE_PIXELS):
            focus_cache.prepared_draw = _PreparedDraw(token, views[0])
            if not bpy.app.timers.is_registered(_after_paint):
                bpy.app.timers.register(_after_paint, first_interval=.05)


@dataclass
class _PreparedDraw:
    token: tuple
    view: preview_view.ViewerSnapshot
    painted: bool = False


def _after_paint():
    """Finish the settled proxy once drawn while preserving the ordinary debounce on a miss."""
    from . import adaptive_preview, film_preview, preview_guard
    ticket = focus_cache.prepared_draw
    if not ticket or ticket.token is not _finished or not bpy.app.timers.is_registered(_commit):
        return
    if not ticket.painted:
        return .024  # The original .35 s timer remains armed.
    focus_cache.prepared_draw = None
    canvas = adaptive_preview._idle_canvas
    if (_fit_requests or _returned or adaptive_preview._swap or preview_guard.busy()
            or len(bpy.context.window_manager.windows) != 1 or jobs.export_running()
            or film_preview.busy() or film_preview.interacting() or adaptive_preview._modal()
            or canvas.prepared_view != (ticket.view,)):
        return
    photo = adaptive_preview._visible()
    if (not photo or canvas.prepared != (photo.uid, photo.decode_key)
            or ticket.token[0] != photo.scene.as_pointer() or ticket.token[1] != photo.uid
            or ticket.token[-1] != photo.decode_key):
        return
    views = preview_view.capture_views(photo.scene)
    if views != (ticket.view,) or not views[0].zoom_drawn:
        return
    # Save the same verified thumbnail first. IdleCanvas still checks the
    # source file, graph, free memory and disk before launching a native pass.
    bpy.app.timers.unregister(_commit)
    _commit()
    if _settled is ticket.token:
        jobs._wake_scheduler()


def _read_small(viewer, width, height, scene, photo, stack):
    # Read the completed preview. This does not request a compositor render.
    # gpu.texture.from_image does not expose the actual Viewer image on all backends.
    data = np.empty(width * height * 4, dtype=np.float32)
    viewer.pixels.foreach_get(data)
    source = data.reshape(height, width, 4)
    focus_cache.remember(scene, photo, stack, source, viewer)
    scale = min(1, 240 / max(width, height))
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    xs = np.arange(w)
    ys = np.arange(h)
    small = np.zeros((h, w, 4), dtype=np.float32)
    for offset_y in (.25, .75):
        y = ((ys + offset_y) * height / h).astype(int)
        for offset_x in (.25, .75):
            x = ((xs + offset_x) * width / w).astype(int)
            small += source[y[:, None], x]
    return (w, h), (small * .25).ravel()


def _commit():
    global _finished, _settled, _returned
    focus_cache.prepared_draw = None
    returned, _returned = _returned, None
    token, _finished = _finished, None
    if not token or bpy.app.is_job_running("COMPOSITE"):
        return
    scene = next((s for s in bpy.data.scenes if s.as_pointer() == token[0]), None)
    if (not scene or not any(w.scene == scene for w in bpy.context.window_manager.windows)
            or token != _signature(scene)):
        return
    viewer = next((i for i in bpy.data.images if i.type == 'COMPOSITING'), None)
    if not viewer or not viewer.has_data:
        return
    width, height = preview_view.completed_size(scene, viewer)
    if width < 1 or height < 1:
        return
    photo = catalog.lookup_photo(scene, token[1])
    _settled = token
    if width * height > focus_cache._FIT_REUSE_PIXELS and focus_cache.confirm_fit(scene, photo, token[2], viewer):
        return
    if width * height > focus_cache._THUMBNAIL_PIXELS:
        # A full frame can complete before the Viewer restores zoom/pan.
        # Only the idle scheduler may read it, after a matching redraw.
        return
    # Trust only the exact completion that followed the validated Fit draw.
    # A repeat composite with an equal signature must make its own decision.
    if (returned and returned[0] is token and width * height > focus_cache._FIT_REUSE_PIXELS
            and focus_cache.reuse_thumbnail(scene, photo, token, viewer, returned[1])):
        return
    size, pixels = _read_small(viewer, width, height, scene, photo, token[2])
    # An empty Viewer can complete during a photo switch. Keep the last visible
    # thumbnail (or the camera thumbnail) instead of baking transparency to black.
    empty = not np.any(pixels[3::4] > 0)
    compositor.check_viewer_pixels(scene, viewer, empty=empty)
    if empty:
        return
    image = bpy.data.images.new(".Blender Photo Editor Thumbnail", *size, alpha=True, float_buffer=True)
    settings = scene.render.image_settings
    thumb_scene = scene
    try:
        if (settings.file_format not in {"PNG", "JPEG"} or settings.color_management != "FOLLOW_SCENE"
                or settings.color_mode == "BW"):
            # Preserve the Viewer's display transform even when a different
            # format or color space has been selected for final delivery.
            thumb_scene = scene.copy()
            thumbnail_format = thumb_scene.render.image_settings
            thumbnail_format.media_type = "IMAGE"
            thumbnail_format.file_format = "PNG"
            thumbnail_format.color_mode = "RGB"
            thumbnail_format.color_depth = "8"
            thumbnail_format.color_management = "FOLLOW_SCENE"
        suffix = thumb_scene.render.file_extension
        image.pixels.foreach_set(pixels)
        image.update()
        with tempfile.TemporaryDirectory(dir=catalog.cache_dir()) as folder:
            path = Path(folder) / ('preview'+suffix)
            image.save_render(str(path), scene=thumb_scene)
            payload = path.read_bytes()
            target = catalog.cache_dir() / ('edited-'+hashlib.sha256(payload).hexdigest()+suffix)
            if not target.is_file():
                os.replace(path, target)
        if photo.get("edited_thumbnail_path") != str(target):
            photo["edited_thumbnail_path"] = str(target)
            photo["edited_thumbnail_bytes"] = payload
            for win in bpy.context.window_manager.windows:
                for area in win.screen.areas:
                    if area.type == 'NODE_EDITOR':
                        area.tag_redraw()
        focus_cache.remember_thumbnail(scene, token[2], target)
    finally:
        if thumb_scene != scene:
            bpy.data.scenes.remove(thumb_scene)
        bpy.data.images.remove(image)


@persistent
def _clear(*_):
    _fit_requests.clear()
    _deferred.clear()
    _cancel()


_handlers = ((bpy.app.handlers.save_pre, _restore_viewers),
             (bpy.app.handlers.undo_pre, _restore_viewers),
             (bpy.app.handlers.redo_pre, _restore_viewers),
             (bpy.app.handlers.undo_pre, _clear),
             (bpy.app.handlers.redo_pre, _clear),
             (bpy.app.handlers.composite_cancel, _cancel),
             (bpy.app.handlers.composite_post, _post),
             (bpy.app.handlers.load_pre, _clear))


def register():
    bpy.types.WindowManager.blender_raw_keep_focus = bpy.props.BoolProperty(
        name='Keep 1:1 Focus',
        description='Keep the same detail centered when using Left/Right at 1:1 on photos with matching framing',
        default=False, options={'SKIP_SAVE'})
    for handler, callback in _handlers:
        handler.append(callback)
    focus_cache.register()


def unregister():
    focus_cache.unregister()
    del bpy.types.WindowManager.blender_raw_keep_focus
    _restore_viewers()
    if bpy.app.timers.is_registered(_fit_views):
        bpy.app.timers.unregister(_fit_views)
    if bpy.app.timers.is_registered(_commit):
        bpy.app.timers.unregister(_commit)
    if bpy.app.timers.is_registered(_after_paint):
        bpy.app.timers.unregister(_after_paint)
    for handler, callback in _handlers:
        handler.remove(callback)
    _clear()
