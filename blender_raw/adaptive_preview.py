# SPDX-License-Identifier: GPL-3.0-or-later
"""Resolve the visible photograph at screen density, independently of export."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time

import bpy
from bpy.app.handlers import persistent

from . import (catalog, compositor, edited_preview, film_node, focus_cache, preview_guard, preview_view,
               scene_pipeline, viewer_resolution, viewport_tile)


# Quantize demand to bound the number of EXRs generated while zooming.
# Zero always resolves to the same full decode as the final renderer.
_EDGES = (1024, 1600, 2560, 3840, 5120, 6400, 8192)
_INTERACTIONS = {
    'BLENDER_RAW_OT_pick_neutral', 'BLENDER_RAW_OT_pick_meter', 'BLENDER_RAW_OT_edit_crop',
    'BLENDER_RAW_OT_edit_skin_mask', 'BLENDER_RAW_OT_drag_level', 'IMAGE_OT_view_pan',
    'IMAGE_OT_view_zoom', 'IMAGE_OT_view_ndof', 'SCREEN_OT_region_scale',
}


_selection = 0
_initial = {}
_idle_canvas = viewer_resolution.IdleCanvas()


def selecting(photo):
    """Freeze first-frame demand until this Reader arrives, even through a resize."""
    global _swap, _intent, _failure, _fresh, _selection
    _selection += 1
    if bpy.app.background:
        return
    _idle_canvas.reset()
    if _worker and _worker.uid != photo.uid:
        _worker.cancel()
    viewport_tile.clear()
    if _swap and (not photo.scene or _swap[0] != photo.scene.session_uid or edited_preview.fitting(photo.scene)):
        _swap = None
    _intent = _failure = _fresh = None
    if photo.uid in _initial or photo.image:
        return
    _initial[photo.uid] = initial_limit(photo.scene)


def initial_limit(scene):
    span = max((max(r.width, r.height) for w in bpy.context.window_manager.windows if w.scene == scene
                for area in w.screen.areas if area.type == 'IMAGE_EDITOR'
                for r in area.regions if r.type == 'WINDOW'), default=0)
    # Start large screens with a useful first frame while capping first-paint
    # work. Actual aspect, crop and magnification determine the settled size.
    return next((e for e in _EDGES[:3] if e >= 1.06 * (span or 1400)), 2560)


def bound_limit(photo):
    # The current Reader is the source of truth even across undo and project reload.
    if photo.image:
        return photo.image.get('photo_editor_preview_limit', 1600)
    return _initial.get(photo.uid, 1600)


def source_edge(photo):
    image = photo.image
    if not image:
        return 0
    if not bound_limit(photo):
        size = image.size if image.has_data else catalog._preview_header(image)
        return max(size) if size else 0
    return image.get('photo_editor_source_edge', 0) if image.has_data else 0


def target_limit(current, native, zoom):
    """Choose a tier using image pixels per display pixel, including cropped views."""
    if current <= 0 or zoom <= 0:
        return None
    # Leave space for the next small zoom step. Downshift only after a much
    # larger move so a wheel step near a boundary never ping-pongs.
    if .48 < zoom < .96:
        return None
    demand = current * zoom * 1.08
    limit = next((size for size in _EDGES if size >= demand), 0)
    if native and (limit >= native or demand >= native):
        limit = 0
    size = limit or native
    if (not size or size == current or (zoom >= .96 and size < current)
            or (zoom <= .48 and size > current)):
        return None
    return limit


@dataclass
class _Decode:
    uid: str
    process: object
    folder: object
    started: float
    intent: tuple | None
    staging: TemporaryDirectory
    destination: Path
    cancelled: bool = False
    original: tuple | None = None
    reader_budget: int = 0
    speculative: bool = False
    developer: bool = False

    def cancel(self):
        # Keep the slot until poll confirms exit. In particular, an A-B-A
        # sequence must not adopt a partial result or start a third decoder.
        if not self.cancelled:
            self.cancelled = True
            if self.process.poll() is None:
                try:
                    self.process.kill()
                except ProcessLookupError:
                    pass

    def cleanup(self):
        try:
            self.folder.cleanup()
        finally:
            self.staging.cleanup()


def _start_decode(uid, req, now):
    from . import jobs, reader_exchange
    # The decoder writes a unique temporary EXR beside its output. Keep both
    # in a private directory on the cache volume so cancellation can remove
    # partial files without touching a simultaneous export of the same key.
    destination = Path(req['output'])
    staging = TemporaryDirectory(prefix='.refine-', dir=destination.parent)
    try:
        source = Path(req['source']) if req.get('source') else None
        original = (source, catalog.file_stamp(source)) if source else None
        request = dict(req, output=str(Path(staging.name) / 'preview.exr'))
        budget = reader_exchange.offer(req)
        if budget:
            request['reader_budget'] = budget
        process, folder = jobs._start(request)
    except Exception:
        staging.cleanup()
        raise
    return _Decode(uid, process, folder, now, _intent, staging, destination, original=original,
                   reader_budget=budget, speculative=bool(req.get("idle_original")))


# Completed background reads that the Viewer has not yet requested. Bound
# both ZIP and plain files, separately from Film's uncompressed byte budget.
# Only one decode slot can publish. Charge the exact size before moving it.
_UNCLAIMED_LIMIT = 512 << 20
_unclaimed = {}


def _has_room_for_original():
    # Reserve one typical 12 MP float RGB file plus EXR overhead. Avoid a
    # growing path collection even on highly compressible photos.
    return len(_unclaimed) < 8 and sum(_unclaimed.values()) <= _UNCLAIMED_LIMIT - (150 << 20)


_worker = None
_fresh = None
_intent = None
_due = 0.
_swap = None
_failure = None
_WAIT_FOR_DRAW = object()
_draw_wait = None


def _modal():
    # Blender's collection keys use native operator names, including for
    # Python-defined operators whose bl_idname is e.g. blender_raw.edit_crop.
    return any(window.modal_operators.get(name) is not None
               for window in bpy.context.window_manager.windows for name in _INTERACTIONS)


def _visible(*, recover=False):
    from . import jobs
    lib = catalog.library(bpy.context)
    if not 0 <= lib.active_index < len(lib.photos):
        return None
    photo = lib.photos[lib.active_index]
    scene = photo.scene
    if (not scene or not photo.image or photo.status != 'Ready' or scene.get(compositor.PHOTO_TAG) != photo.uid
            or jobs.developing(photo.uid) or edited_preview.fitting(scene)):
        return None
    if not source_edge(photo):
        if recover and not jobs.export_running() and catalog.take_preview_recheck(photo.image):
            jobs.preview_later(photo, immediate=True)
        return None
    return photo


@dataclass(frozen=True)
class _NativeFit:
    # Never retain an Image, scene, node, texture or other RNA reference.
    uid: str
    selection: int
    proxy_key: str
    view_key: tuple
    token: tuple
    path: Path
    size: tuple
    exposure: float
    recipe: tuple
    previous: int
    files: tuple
    controls: tuple
    revision: int
    focus: int
    painted: bool

    def deselected(self):
        return self.selection != _selection

    def files_current(self):
        try:
            return (viewport_tile._file_id(self.path) == self.files[0]
                    and viewport_tile._file_id(self.token[1]) == self.token[2])
        except OSError:
            return False

    def invalidated(self):
        return (self.deselected() or self.revision != preview_guard.detail_revision
                or self.focus != preview_guard.focus_revision
                or (self.painted and not viewport_tile.holds_painted(self.token)))


def native_snapshot(scene, detail, token):
    photo = _visible()
    if (not photo or photo.scene != scene or photo.image.session_uid != token[0]
            or _intent != (scene.session_uid, photo.uid, photo.decode_key, 0)
            or scene.frame_current_final != scene.frame_current + scene.frame_subframe
            or detail.invalidated() or _modal()):
        return None
    return _NativeFit(photo.uid, _selection, photo.decode_key, detail.view.key, token,
                      Path(detail.inputs['source']), detail.size, detail.inputs['exposure'],
                      tuple(detail.recipe.items()), detail.signature[2], detail.late_files, detail.controls,
                      detail.revision, detail.focus_revision, bool(detail.staged))


def _reader_slots(photo, developer):
    """Only a single unmodified Reader / Developer pair can share this binding."""
    from . import native_effects
    reader = native_effects.effect_node(photo.scene.compositor_effects[0])
    trees = [tree for tree in bpy.data.node_groups if not tree.library and tree.get(compositor.DECODE_TAG) == photo.uid]
    if (not reader or trees != [reader.node_tree] or developer.node_tree.library
            or list(compositor.developers_for(photo)) != [developer]):
        return ()
    slots = (reader.node_tree.nodes.get('Decoded Image'), developer.node_tree.nodes.get('As Shot RAW'),
             developer.node_tree.nodes.get('Developed RAW'))
    if all(n and n.bl_idname == 'CompositorNodeImage' and n.image == photo.image for n in slots):
        return slots
    return ()


def _bind_unloaded(slots, image):
    """Point just these three nodes at a verified EXR, without reading it into Blender."""
    # Blender synchronously decodes a file on CompositorNodeImage.image
    # assignment. Only remap an ID we just created, never the original,
    # whose other users can belong to arbitrary scenes or materials.
    old = tuple(n.image for n in slots)
    proxy = bpy.data.images.new('.Raw Reader transfer', width=1, height=1, float_buffer=True)
    try:
        for node in slots:
            node.image = proxy
        if proxy.users != len(slots):
            raise RuntimeError('Unexpected image user during Reader transfer')
        proxy.user_remap(image)
        if not all(n.image == image for n in slots):
            raise RuntimeError('Incomplete Reader transfer')
    except Exception:
        for node, previous in zip(slots, old):
            if node.image != previous:
                node.image = previous
        raise
    finally:
        if not proxy.users:
            bpy.data.images.remove(proxy, do_unlink=False)


def publish_native(job, scene, film):
    """Validate the old view, bind the decoded Reader, then sign the actual graph."""
    global _swap
    from . import film_preview, jobs, native_effects
    pending = job.deferred
    if (pending.invalidated() or preview_guard.busy() or jobs.export_running() or _modal()
            or len(bpy.context.window_manager.windows) != 1 or scene.session_uid != job.owner_scene):
        return None
    photo = _visible()
    if (not photo or photo.scene != scene or photo.uid != pending.uid or photo.packed
            or photo.decode_key != pending.proxy_key or photo.image.session_uid != pending.token[0]):
        return None
    views = preview_view.capture_views(scene)
    if (len(views) != 1 or views[0].key != pending.view_key or not views[0].detail_visible
            or viewport_tile._controls(scene) != pending.controls
            or (pending.painted and (views[0].size != catalog.preview_size(photo.image)
                                     or views[0].zoom * max(views[0].size) < .95 * max(pending.size)))):
        return None
    stack = viewport_tile._stack(scene)
    previous = film_preview._result_image(film)
    if (not stack or stack[:3] != (film, photo.image, pending.exposure)
            or not previous or previous.session_uid != pending.previous or previous.is_dirty or previous.packed_file
            or film_preview._signature(film, scene) != (job.signature, False)
            or tuple(dict(film_node.recipe(film), frame=scene.frame_current_final).items()) != pending.recipe):
        return None
    developer = native_effects.effect_node(scene.compositor_effects[1])
    reader = catalog.request(photo, 'preview', preview_limit=0)
    developed = catalog.request(photo, 'preview', developer, preview_limit=0)
    previous_path = Path(bpy.path.abspath(previous.filepath, library=previous.library))
    if (viewport_tile.full_source(photo, views, [(None, reader), (developer, developed)])
            != (str(pending.path), pending.size, pending.token)
            or viewport_tile._file_id(previous_path) != pending.files[1]):
        return None
    # Changing the Reader invalidates focus. Capture the latest framing,
    # then transfer only the region belonging to this exact native result.
    slots = ()
    # An unzoomed deferred scan has the same verified EXR and single
    # Reader binding as a painted zoom. Don't synchronously open it just
    # to replace it with the full Film result in this same timer tick.
    if not bpy.app.background and (sys.platform == 'darwin' or
                                   (sys.platform == 'win32' and reader['settings'].get('camera_input') == 'IMAGE')):
        slots = _reader_slots(photo, developer)
    if slots:
        # The worker consumed this exact EXR and returned a full-size
        # verified Film frame. Only this publication can opt into lazy I/O.
        header = (pending.path, pending.files[0], pending.size)
        reader = dict(reader, _film_reader=header)
        developed = dict(developed, _film_reader=header)
    image = catalog.load_developer_image(photo, developer, developed)
    if (catalog.preview_size(image) != pending.size or image.is_dirty or image.packed_file
            or pending.invalidated() or not pending.files_current()):
        return None
    if slots and not image.has_data:
        original = photo.image
        try:
            _bind_unloaded(slots, image)
            if not pending.files_current():
                raise RuntimeError('Reader changed during transfer')
            catalog.apply_image(photo, reader, developments={developer: image})
        except Exception:
            if photo.image == original:
                for slot in slots:
                    if slot.image != original:
                        slot.image = original
            else:
                jobs.preview_later(photo, immediate=True)
            raise
    else:
        catalog.apply_image(photo, reader, developments={developer: image})
    _swap = (scene.session_uid, photo.decode_key, views)
    film_preview.resolution_changed(scene)
    if not pending.files_current():
        jobs.preview_later(photo, immediate=True)
        return None
    stack = viewport_tile._stack(scene)
    if (not stack or stack[:3] != (film, photo.image, pending.exposure) or photo.image != image
            or Path(bpy.path.abspath(image.filepath, library=image.library)).resolve() != pending.path
            or photo.decode_key != pending.path.stem or catalog.preview_size(image) != pending.size
            or (scene.render.resolution_x, scene.render.resolution_y) != pending.size
            or tuple(dict(film_node.recipe(film), frame=scene.frame_current_final).items()) != pending.recipe):
        return None
    signature, missing = film_preview._signature(film, scene)
    if missing or not signature[1] or signature == job.signature:
        return None
    viewport_tile.commit_deferred(job, scene, signature)
    return signature


def _refine(photo, limit, views, now, *, prepare_only=False):
    """Stage every calibration on disk before rebinding any visible node."""
    global _worker, _swap, _fresh, _draw_wait
    from . import film_preview, jobs
    scene = photo.scene
    # A paused Film with a held result cuts off its upstream Reader. Respect
    # that boundary, including when the user pauses during a decode.
    branch = {node for _, node, _ in scene_pipeline.upstream(scene)}
    if not any(n.bl_idname == compositor.READER_TYPE and n.photo_uid == photo.uid for n in branch):
        return False
    requests = [(None, catalog.request(photo, 'preview', preview_limit=limit))]
    if not limit and _unclaimed:
        _unclaimed.pop(Path(requests[0][1]['output']), None)
    if prepare_only:
        # The first Film pass can overlap a native read. Never replace the
        # visible canvas or start a second calibration behind that pass.
        _idle_canvas.prepared = photo.uid, photo.decode_key
        _idle_canvas.prepared_view = views
        req = requests[0][1]
        if not Path(req['output']).is_file() and not catalog.packed_decode(photo, req):
            _worker = _start_decode(photo.uid, req, now)
            jobs.redraw()
        return True
    for node in branch:
        if (node.bl_idname == compositor.DEVELOPER_TYPE and compositor.uses_camera_adjustments(node)
                and compositor.developer_source(node) == photo):
            requests.append((node, catalog.request(photo, 'preview', node, preview_limit=limit)))
    for node, req in requests:
        if not Path(req['output']).is_file() and not catalog.packed_decode(photo, req, node):
            _worker = _start_decode(photo.uid, req, now)
            _worker.developer = node is not None
            if not limit and node is None and views:
                viewport_tile.prepare(scene, views, source_edge(photo))
            jobs.redraw()
            return True
    # If the first 1:1 click overlapped the initial Film scan, let that
    # matching scan publish the base for the overlay. Only defer the bind,
    # not decoding. A slow or stuck renderer must not strand the Reader.
    if (not limit and views and film_preview.busy()
            and viewport_tile.waiting_for_fit(scene, views, source_edge(photo), now - _due)):
        return True
    # A warm decode can be ready before the first 1:1 redraw. Publishing
    # Fit's center here would occupy the serial renderer with a stale tile.
    # Keep the fresh decode eligible until the scheduler sees the live pan.
    detail_views = views
    if not limit and views and not viewport_tile.staged():
        target = max((v for v in views if v.detail_visible), key=lambda v: v.zoom * max(v.size), default=None)
        if (target and not target.zoom_drawn and max(target.size) < source_edge(photo)
                and target.zoom * max(target.size) >= .96 * source_edge(photo)
                and any(n.bl_idname in film_node.FILM_TYPES for n in branch)):
            # Start the deadline on the first stale observation. A decode
            # or a long UI frame may already have outlasted the click.
            token = (_intent, _due)
            if not _draw_wait or token != _draw_wait[0]:
                _draw_wait = token, now + .064
            if now < _draw_wait[1]:
                return _WAIT_FOR_DRAW
            # A hidden or suspended Viewer must never strand the Reader.
            # Keep its snapshot for framing, but omit the speculative tile.
            detail_views = ()
    _draw_wait = None
    # Do this once per new decode. Cached zooms can already have a complete
    # Film scan and must never wait for a speculative detail.
    fresh, _fresh = _fresh, None
    if (not limit and detail_views and fresh == (_intent, Path(requests[0][1]['output']))
            and viewport_tile.stage(photo, detail_views, requests)):
        return True
    # On the next tick the visible tile can cover a direct native scan.
    # Consume the staged state only after the warm worker accepts it.
    if not limit and viewport_tile.staged() and viewport_tile.defer_painted(photo, detail_views, requests):
        return True
    # Never retain RNA objects while a worker is running. Reconstruct requests
    # from the current source file, WB, profiles and LUT at commit time.
    developments = {node: catalog.load_developer_image(photo, node, req)
                    for node, req in requests[1:]}
    catalog.apply_image(photo, requests[0][1], developments=developments)
    film_preview.resolution_changed(scene)
    _swap = (scene.session_uid, photo.decode_key, views)
    if not limit and detail_views:
        staged = viewport_tile.staged()
        viewport_tile.request(scene, detail_views)
        if staged and viewport_tile.active() and not film_preview.busy():
            # Submit through the normal scheduler now, before the Reader
            # composite prevents it from seeing the new resolution.
            film_preview._tick()
        elif not staged and fresh == (_intent, Path(requests[0][1]['output'])):
            film_preview.start_native_fit(scene, detail_views)
    jobs.redraw()
    return True


def _poll(now):
    global _worker, _fresh
    from . import jobs
    work = _worker
    if work.process.poll() is None:
        if now - work.started >= 120:
            try:
                work.process.kill()
            except ProcessLookupError:
                pass
        return False
    _worker = None
    try:
        if not work.cancelled:
            if work.process.returncode:
                # Z may now want the same original. Let normal demand make
                # one foreground attempt before applying its error cooldown.
                if not work.speculative and work.intent == _intent:
                    raise RuntimeError(jobs._worker_error(work.folder))
            elif not work.destination.is_file():
                # The native key is also used for exports. Never publish a
                # decoder result from an original replaced during the read.
                if work.original and catalog.file_stamp(work.original[0]) != work.original[1]:
                    return True
                staged = Path(work.staging.name) / 'preview.exr'
                if work.speculative and work.intent != _intent:
                    charge = staged.stat().st_size
                    if charge + sum(_unclaimed.values()) > _UNCLAIMED_LIMIT:
                        return True
                else:
                    charge = 0
                staged.replace(work.destination)
                if charge:
                    _unclaimed[work.destination] = charge
                if work.reader_budget:
                    from . import reader_exchange
                    reader_exchange.published(work)
                _fresh = work.intent, work.destination
    except OSError:
        # A disappearing staged file or a failed move is also a miss.
        if not work.speculative:
            raise
    finally:
        work.cleanup()
    return True


@dataclass(frozen=True)
class _OriginalHint:
    # Only identifiers, file metadata and a plain worker request survive a tick.
    selection: int
    revision: int
    focus: int
    expires: float
    intent: tuple
    source_stamp: str
    size: tuple
    native: int
    request: dict


def _shared_original(scene, photo):
    from . import native_effects
    developer = native_effects.effect_node(scene.compositor_effects[1])
    if (not developer or developer.photo_uid != photo.uid or developer.auto_exposure != 'AS_SHOT'
            or developer.error or developer.get('recipe_dirty')):
        return
    source = catalog.source_file(photo)
    stamp = catalog.file_stamp(source)
    req = catalog.request(photo, 'preview', preview_limit=0)
    if (req['settings'].get('camera_input') not in {'AUTO', 'IMAGE'}
            or req['source'] != str(source) or Path(req['output']).exists()
            or req['key'] != catalog.request(photo, 'preview', developer, preview_limit=0)['key']
            or photo.decode_key != catalog.request(photo, 'preview')['key']
            or catalog.packed_decode(photo, req)):
        return
    return req, stamp


def offer_original(job, scene, node, photo):
    """At direct Fit submission, identify a shared Reader without touching the Viewer."""
    from . import film_preview, jobs
    try:
        if (_worker or _swap or _intent or not _has_room_for_original()
                or photo.packed or photo.status != 'Ready'
                or _idle_canvas.released == photo.uid or jobs.developing(photo.uid)
                or len(scene.compositor_effects) != 6 or film_preview._result_image(node)
                or not bound_limit(photo) or not (edge := source_edge(photo))):
            return
        size = catalog.preview_size(photo.image)
        if min(size) <= 0 or max(size) >= edge:
            return
        pixels = edge * round(edge * min(size) / max(size))
        if not 2_000_000 <= pixels <= film_preview._PARALLEL_PIXELS:
            return
        stack = viewport_tile._stack(scene)
        if not stack or stack[:2] != (node, photo.image):
            return
        shared = _shared_original(scene, photo)
        if not shared:
            return
        req, stamp = shared
        job.original_hint = _OriginalHint(
            _selection, preview_guard.detail_revision, preview_guard.focus_revision, time.monotonic() + 2.,
            (scene.session_uid, photo.uid, photo.decode_key, 0), stamp, size, edge, req)
        jobs._wake_scheduler()
    except (AttributeError, KeyError, IndexError, RuntimeError, OSError, ValueError, ReferenceError, TypeError):
        job.original_hint = None  # The normal scheduler may still refine this image.


def _read_original(job, now):
    """Use a free Reader slot for disk only. Leave the existing Fit dwell and publication intact."""
    global _worker
    from . import film_preview, jobs
    hint, job.original_hint = job.original_hint, None
    try:
        scene_id, uid, key, _ = hint.intent
        wm = bpy.context.window_manager
        if (now > hint.expires or hint.selection != _selection or hint.revision != preview_guard.detail_revision
                or hint.focus != preview_guard.focus_revision or len(wm.windows) != 1 or wm.blender_raw_keep_focus
                or _worker or _swap or _intent or viewport_tile.staged() or viewport_tile.active()
                or job.cancelled or job.switch_requested or job.waiting_mask or film_preview._mask_job
                or job.done.exists() or jobs.export_running() or jobs.developing(uid)
                or bpy.app.is_job_running('RENDER') or _modal() or film_preview.interacting()):
            return
        window = wm.windows[0]
        library = catalog.library(bpy.context)
        if (window.scene.session_uid != scene_id or not window.workspace.get('blender_raw_workspace')
                or not 0 <= library.active_index < len(library.photos)):
            return
        photo = library.photos[library.active_index]
        if (photo.uid != uid or photo.decode_key != key or photo.status != 'Ready'
                or photo.packed or photo.scene != window.scene or _idle_canvas.released == uid
                or not viewer_resolution._enough_space(hint.size, hint.native)
                or Path(hint.request['output']).exists()
                or catalog.file_stamp(Path(hint.request['source'])) != hint.source_stamp):
            return
        work = _start_decode(uid, dict(hint.request, idle_original=True), now)
        work.intent = hint.intent
        _worker = work
        if work.original[1] != hint.source_stamp:
            work.cancel()
    except (AttributeError, KeyError, IndexError, RuntimeError, OSError, ValueError, ReferenceError, TypeError):
        return  # A miss must not suppress a later explicit zoom or export.


def _recover_fit(photo, views, edge, now):
    """Try once per settled large Fit without promoting or binding a canvas."""
    global _worker
    from . import film_preview, jobs, raster
    canvas = _idle_canvas
    try:
        wm = bpy.context.window_manager
        scene, size = photo.scene, catalog.preview_size(photo.image)
        if (sys.platform != 'darwin' or not canvas.space_blocked or canvas.disk_attempted
                or len(wm.windows) != 1 or wm.blender_raw_keep_focus or wm.windows[0].scene != scene
                or len(views) != 1 or not views[0].detail_visible or views[0].size != size
                or not edge or min(size) <= 0 or max(size) >= edge or views[0].zoom * max(size) >= .96 * edge
                or _worker or _intent or _swap or _failure or canvas.released == photo.uid
                or jobs._active or jobs._pending or jobs._retiring or jobs.export_running()
                or jobs.gallery_prefetch.running()
                or film_preview.busy() or film_preview.interacting() or viewport_tile.active()
                or preview_guard.busy() or _modal() or not canvas.frame
                or canvas.frame[0] is not edited_preview._settled or canvas.frame[1] != views):
            return
        limit = viewer_resolution.idle_jpeg_limit(size, edge)
        if (not limit or edited_preview._signature(scene) != canvas.frame[0]
                or catalog.request(photo, 'preview')['key'] != photo.decode_key):
            return
        # Recover at most one clean inactive buffer per scheduler turn.
        # Only the ordinary gate, on a later tick, can promote the canvas.
        if canvas.reclaims < 3 and catalog.release_inactive_buffer():
            canvas.reclaims += 1
            canvas.after = now + .35
            return
        canvas.disk_attempted = True
        if (photo.packed or len(scene.compositor_effects) != 6 or not bound_limit(photo)
                or not _has_room_for_original() or sum(_unclaimed.values()) + 12 * limit + (1 << 20) > _UNCLAIMED_LIMIT
                or catalog.source_file(photo).suffix.lower() not in raster.JPEG_EXTENSIONS):
            return
        stack = viewport_tile._stack(scene)
        if not stack or stack[1] != photo.image or not film_preview._result_image(stack[0]):
            return
        shared = _shared_original(scene, photo)
        if not shared:
            return
        req, stamp = shared
        if req['settings'].get('camera_input') != 'IMAGE':
            return
        work = _start_decode(photo.uid, dict(req, idle_original=True, idle_jpeg_pixels=limit), now)
        work.intent = (scene.session_uid, photo.uid, photo.decode_key, 0)
        _worker = work
        if work.original[1] != stamp:
            work.cancel()
    except (AttributeError, KeyError, IndexError, RuntimeError, OSError, ValueError, ReferenceError, TypeError):
        return  # Explicit requests must remain eligible after a miss.


def _update(now, can_start):
    global _intent, _due, _swap, _failure
    from . import film_preview, jobs
    if can_start and not _worker and getattr(film_preview._job, 'original_hint', None):
        _read_original(film_preview._job, now)
    if _worker:
        if jobs.export_running():
            _worker.cancel()
        if not _poll(now):
            return .05
        jobs.redraw()
    if preview_guard.busy():
        if _swap or viewport_tile.staged():
            viewport_tile.during_composite()
            return viewport_tile.next_poll(.05)
        return .12
    photo = _visible(recover=True)
    if not photo:
        viewport_tile.clear()
        _intent = None
        return .3
    scene = photo.scene
    views = preview_view.capture_views(scene)
    job = film_preview._job
    if job and job.deferred and job.owner_scene == scene.session_uid:
        # Retain the verified Fit at its original dimensions. A late 1:1
        # request should inspect this scan, not dispatch a duplicate Reader.
        if job.cancelled or job.deferred.invalidated() or jobs.export_running():
            viewport_tile.clear()
        else:
            viewport_tile.poll(scene, views)
        return viewport_tile.next_poll(.05)
    if viewport_tile.staged():
        if jobs.export_running() or _intent != (scene.session_uid, photo.uid, photo.decode_key, 0):
            viewport_tile.clear()
        else:
            viewport_tile.poll(scene, views)
            if viewport_tile.staged() and (_modal() or viewport_tile.wait_for_paint(now)):
                return viewport_tile.next_poll(.024)
    if _swap:
        scene_id, key, previous = _swap
        if (scene_id == scene.session_uid and key == photo.decode_key
                and not edited_preview.fitting(scene)):
            modal = _modal()
            if not modal or viewport_tile.active():
                viewport_tile.poll(scene, views)
            if modal:
                return viewport_tile.next_poll(.06)
            if preview_view.restore_views(scene, previous):
                viewport_tile.clear()
                focus_cache.await_redraw(views)
                _swap = None
                return .09
            # A retained Film result may keep the old Viewer dimensions until
            # the next scan. Do not infer new zoom demand from that frame.
            if views and any(v.size == old.size for v in views for old in previous if v.key == old.key):
                failed = not film_preview.busy() and any(
                    film_preview.preview_status(node)[0] == 'ERROR'
                    for _, node, _ in scene_pipeline.node_instances(scene, film_node.FILM_TYPE))
                if not failed:
                    return viewport_tile.next_poll(.06 if viewport_tile.active() else .2)
        _swap = None
        viewport_tile.clear()
    if not views or _modal() or jobs.export_running():
        _idle_canvas.frame = None
        _intent = None
        return .15
    zoom = max(view.zoom for view in views)
    image_edge = max(catalog.preview_size(photo.image))
    native = source_edge(photo)
    # A completed speculative decode can precede both the first Fit draw
    # and the ordinary prepare_only tick. Join it only for this selection.
    prepared = bool(_fresh and _fresh[0] == (scene.session_uid, photo.uid, photo.decode_key, 0))
    limit, automatic = _idle_canvas.choose(photo, views, native, target_limit(image_edge, native, zoom),
                                          now, film_preview.busy(), film_preview.interacting(),
                                          decoded=prepared)
    if limit is None or limit == bound_limit(photo):
        if can_start and not _worker and not film_preview.busy():
            if _idle_canvas.space_blocked:
                _recover_fit(photo, views, native, now)
                if _worker:
                    return .05
            focus_cache.follow(photo, views, now, edited_preview._settled)
        _intent = _failure = None
        return .12
    intent = (scene.session_uid, photo.uid, photo.decode_key, limit)
    if _intent != intent:
        _intent = intent
        _due = now if automatic else now + (.14 if zoom >= .96 else 1.8)
    if _failure and _failure[0] == intent and now < _failure[1]:
        return .25
    if now >= _due and can_start and not film_preview.interacting():
        if automatic and film_preview.busy():
            _refine(photo, 0, views, now, prepare_only=True)
            return .05
        result = _refine(photo, limit, views, now)
        if result is _WAIT_FOR_DRAW:
            return .012
        if result is False:
            _due = now + .5
            return .2
        if viewport_tile.staged():
            return viewport_tile.next_poll(.05)
    return .05


def tick(can_start):
    global _failure
    if bpy.app.background:
        return .5
    if not bpy.context.window_manager.blender_raw_keep_focus:
        focus_cache.clear_pinned()
    try:
        return _update(time.monotonic(), can_start)
    except (OSError, RuntimeError, ValueError, ReferenceError, KeyError) as exc:
        # A failed refinement must not turn a working photo into a failed import
        # or cause an unbounded loop of decoder processes.
        print('Photo preview refinement:', exc)
        _failure = (_intent, time.monotonic() + 30.)
        return .3


@persistent
def reset(*_args):
    global _swap, _intent, _failure, _fresh, _draw_wait, _selection
    _selection += 1
    _idle_canvas.reset()
    if _worker:
        _worker.cancel()
    viewport_tile.clear()
    _swap = _intent = _failure = _fresh = _draw_wait = None


def stop(uids=None):
    global _worker
    from . import jobs
    if _worker and (uids is None or _worker.uid in uids):
        work, _worker = _worker, None
        jobs.release_worker(work.process, work.cleanup, signalled=work.cancelled)
    if uids is None:
        reset()
        _initial.clear()
    else:
        if _intent and _intent[1] in uids:
            reset()
        for uid in uids:
            _initial.pop(uid, None)


def wants_decode(uid):
    """Reserve a foreground slot when a native or zoom request is due."""
    return bool(_intent and _intent[1] == uid and time.monotonic() >= _due
                and not (_failure and _failure[0] == _intent and time.monotonic() < _failure[1]))


def running():
    return _worker is not None or viewport_tile.staged()


def _toggle_actual_pixels(context, *, focus=None):
    photo = _visible()
    if not photo or photo.scene != context.scene or _modal():
        return False
    output_edge = max(context.scene.render.resolution_x, context.scene.render.resolution_y)
    actual = round(output_edge * source_edge(photo) / max(catalog.preview_size(photo.image)))
    if not preview_view.toggle_actual_pixels(context, actual, focus=focus):
        return False
    request_actual_pixels(photo)
    return True


def request_actual_pixels(photo):
    global _intent, _due
    from . import jobs
    # A deliberate 1:1 command needs no wheel debounce. The next tick
    # rechecks the actual zoom, scene, source and normal scheduling guards.
    # A second click back to Fit therefore cannot force a full decode.
    if bound_limit(photo):
        _intent = (photo.scene.session_uid, photo.uid, photo.decode_key, 0)
        # A wheel zoom may have started decoding an intermediate tier.
        # Never queue the explicit 1:1 request behind that obsolete read.
        # _poll still owns cleanup, and a full decode can finish normally.
        if (_worker and _worker.intent and _worker.intent[:3] == _intent[:3]
                and _worker.intent[3]):
            _worker.cancel()
        _due = time.monotonic()
        jobs._wake_scheduler()
    elif _swap and _swap[:2] == (photo.scene.session_uid, photo.decode_key):
        # The Reader is native but the Viewer can still be showing Fit.
        jobs._wake_scheduler()


def _focus_z_bound(context):
    # Industry Compatible uses Z for Zoom Border. Check the merged keymap
    # at use time so changing presets or assigning a shortcut takes effect live.
    km = context.window_manager.keyconfigs.user.keymaps.get('Image')
    if not km:
        return False
    bound = False
    for key in km.keymap_items:
        if not key.active or key.type != 'Z' or key.key_modifier != 'NONE':
            continue
        if 1 in (key.ctrl, key.shift, key.alt, key.oskey):  # -1 accepts either state
            continue
        if key.idname != BR_OT_focus_at_cursor.bl_idname:
            return False
        bound = True
    return bound


class BR_OT_actual_pixels(bpy.types.Operator):
    bl_idname = 'blender_raw.actual_pixels'
    bl_label = 'Fit / Actual Pixels'

    @classmethod
    def description(cls, context, properties):
        gesture = 'double-click or press Z' if _focus_z_bound(context) else 'double-click'
        return (f'Toggle between Fit and actual pixels. In the photo workspace, {gesture} '
                'over a detail to center it at 1:1. Repeat to fit')

    def execute(self, context):
        return {'FINISHED'} if _toggle_actual_pixels(context) else {'CANCELLED'}


class BR_OT_focus_at_cursor(bpy.types.Operator):
    bl_idname = 'blender_raw.focus_at_cursor'
    bl_label = 'Inspect Photo at Cursor'
    bl_description = 'Center this detail at actual pixels or return to the whole photo'
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        from . import viewer_background
        if (not viewer_background.is_viewer(context) or not context.region
                or context.region.type != 'WINDOW' or context.space_data.show_repeat
                or context.screen.is_animation_playing or context.window.modal_operators
                or getattr(context, 'region_popup', None)):
            return False
        image = context.space_data.image
        tool = context.workspace.tools.from_space_image_mode('VIEW')
        return bool(image and image.type == 'COMPOSITING' and image.has_data
                    and (not tool or tool.idname == 'builtin.sample'))

    def invoke(self, context, event):
        if (event.type == 'Z' and not (event.ctrl or event.shift or event.alt or event.oskey)
                and not _focus_z_bound(context)):
            return {'PASS_THROUGH'}
        focus = context.region.view2d.region_to_view(event.mouse_region_x, event.mouse_region_y)
        return {'FINISHED'} if _toggle_actual_pixels(context, focus=focus) else {'PASS_THROUGH'}


def _draw_header(self, context):
    scene = context.scene
    space = context.space_data
    if (scene and scene.get(compositor.PHOTO_TAG) and space.mode == 'VIEW'
            and space.image and space.image.type == 'COMPOSITING'):
        row = self.layout.row(align=True)
        inspecting = False
        row.enabled = False
        lib = catalog.library(context)
        if 0 <= lib.active_index < len(lib.photos):
            photo = lib.photos[lib.active_index]
            if photo.scene == scene and space.image.has_data and (native := source_edge(photo)):
                row.enabled = True
                output = max(scene.render.resolution_x, scene.render.resolution_y)
                actual = round(output * native / max(1, *photo.image.size)) if bound_limit(photo) else output
                size = preview_view.viewer_size(scene, context.area)
                inspecting = preview_view.at_actual_pixels(space.zoom_percentage * max(size) / 100., actual)
        row.operator(BR_OT_actual_pixels.bl_idname, text='Fit' if inspecting else '1:1',
                     icon='FULLSCREEN_ENTER' if inspecting else 'ZOOM_SELECTED')
        if context.workspace and context.workspace.get('blender_raw_workspace'):
            wm = context.window_manager
            row.prop(wm, 'blender_raw_keep_focus', text='', toggle=True,
                     icon='PINNED' if wm.blender_raw_keep_focus else 'UNPINNED')
            return  # The photo workspace has its own in-canvas progress indicator.
        from . import film_preview
        status = film_preview.viewer_status(scene)
        if status or (viewport_tile.staged() or (_worker and _worker.uid == scene.get(compositor.PHOTO_TAG))
                      or (_swap and _swap[0] == scene.session_uid)):
            row.label(text=status or 'Refining', icon='TIME')


_focus_keys = []


def register():
    viewport_tile.register()
    bpy.utils.register_class(BR_OT_actual_pixels)
    bpy.utils.register_class(BR_OT_focus_at_cursor)
    config = bpy.context.window_manager.keyconfigs.addon
    if config and not bpy.app.background:
        km = config.keymaps.new(name='Image', space_type='IMAGE_EDITOR', region_type='WINDOW')
        for key, action in (('LEFTMOUSE', 'DOUBLE_CLICK'), ('Z', 'PRESS')):
            item = km.keymap_items.new(BR_OT_focus_at_cursor.bl_idname, key, action, repeat=False)
            _focus_keys.append((km, item))
    bpy.types.IMAGE_HT_header.append(_draw_header)
    for handlers in (bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre, bpy.app.handlers.load_pre):
        handlers.append(reset)


def unregister():
    for km, item in _focus_keys:
        km.keymap_items.remove(item)
    _focus_keys.clear()
    viewport_tile.unregister()
    for handlers in (bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre, bpy.app.handlers.load_pre):
        handlers.remove(reset)
    bpy.types.IMAGE_HT_header.remove(_draw_header)
    bpy.utils.unregister_class(BR_OT_focus_at_cursor)
    bpy.utils.unregister_class(BR_OT_actual_pixels)
