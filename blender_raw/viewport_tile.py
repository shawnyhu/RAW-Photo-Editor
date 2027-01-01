# SPDX-License-Identifier: GPL-3.0-or-later
"""Show a transient Film detail in one Image Editor, never in an image datablock."""

from dataclasses import dataclass, field
from pathlib import Path
import sys
import time
from uuid import uuid4

import bpy
import gpu
from gpu_extras.presets import draw_texture_2d as _draw_texture
import numpy as np

from . import (catalog, compositor, crop_node, film_bake, film_display, film_node, film_session,
               film_timing, film_tile, levels_node, native_effects, native_preview, preview_guard, preview_view,
               retouch_node, scene_pipeline, viewer_background, viewport_coverage, viewport_texture)


def _linked(socket, source):
    links = film_bake.active_input_links(socket) if socket else ()
    return len(links) == 1 and links[0].from_socket == source


_LEVELS_NODES = frozenset({
    'NodeGroupInput', 'NodeGroupOutput', 'ShaderNodeMath', 'ShaderNodeValue', 'ShaderNodeMix',
    'CompositorNodeLevels', 'CompositorNodeSeparateColor', 'CompositorNodeCombineColor',
    'ShaderNodeCombineXYZ', 'ShaderNodeMapRange', 'ShaderNodeVectorMath', 'CompositorNodeSetAlpha',
})


def _stack(scene):
    if (scene.animation_data or scene.render.resolution_percentage != 100
            or not film_display._standard_srgb(scene)):
        return
    nodes = []
    for effect in scene_pipeline.effects(scene):
        root = effect.node_group
        node = native_effects.effect_node(effect)
        if (not node or node.mute or not getattr(node, 'node_tree', None)
                or root.animation_data or node.node_tree.animation_data or not native_preview.simple(node)
                or not _linked(scene_pipeline.output_socket(root), native_preview.output(node).outputs.get('Image'))):
            return
        if nodes:
            source = next((n for n in root.nodes if n.type == 'GROUP_INPUT'), None)
            if not source or not _linked(node.inputs.get('Image'), source.outputs.get('Image')):
                return
        nodes.append(node)
    levels = None
    if nodes and nodes[-1].bl_idname == levels_node.TYPE:
        levels = nodes.pop()
        # The version tag survives manual rewiring. Neither a detail tile
        # nor a reusable crop tracks custom mask, movie or group resources.
        if (levels.node_tree.get(levels_node.VERSION_TAG) != levels_node.GRAPH_VERSION
                or any(n.bl_idname not in _LEVELS_NODES for n in levels.node_tree.nodes)):
            return
    if (len(nodes) < 3 or nodes[0].bl_idname != compositor.READER_TYPE
            or nodes[1].bl_idname != compositor.DEVELOPER_TYPE or nodes[-1].bl_idname != film_node.FILM_TYPE
            or not nodes[-1].live_preview or [n.bl_idname for n in nodes[2:-1]] not in (
                [], [retouch_node.TYPE], [crop_node.TYPE], [retouch_node.TYPE, crop_node.TYPE])
            or not all(film_bake.identity_card(n) for n in nodes[2:-1])):
        return
    direct = film_bake.direct_raw_image(scene, nodes[2])
    if direct:
        image, exposure = direct
        if not image.packed_file:
            points = None if not levels else ('auto' if levels.auto_level else levels_node.handles(levels))
            return nodes[-1], image, exposure, points


def direct_input(scene, node):
    """Avoid capturing an unchanged Retouch/Transform stack in a second Blender."""
    try:
        stack = _stack(scene)
        if stack and stack[0] == node:
            _, image, exposure, _ = stack
            path = Path(bpy.path.abspath(image.filepath, library=image.library))
            if path.is_file() and catalog.preview_size(image) == (scene.render.resolution_x, scene.render.resolution_y):
                return path, exposure
    except (KeyError, ValueError, RuntimeError, OSError, AttributeError):
        pass  # A hand-edited graph still belongs to the native compositor.


# Keep only a handful of textures for the lifetime of the current zoom.
# The size bound counts pixels even before a texture has replaced its array.
_MAX_TILES = 4
_MAX_PIXELS = 8_000_000


@dataclass
class _Tile:
    box: tuple
    path: Path
    pixels: object = None
    texture: object = None
    process: object = None
    parts: tuple = ()

    @property
    def area(self):
        x, y, r, t = self.box
        return (r - x) * (t - y)


@dataclass
class _Detail:
    key: tuple
    view: object
    signature: tuple
    size: tuple
    recipe: dict
    inputs: dict
    started: float
    revision: int
    pending: object = None
    tiles: list = field(default_factory=list)
    worker: object = None
    geometry: tuple = ()
    demand: tuple = ()
    due: float = 0.
    burst_started: float = 0.
    cold_due: float = 0.
    responsive_until: float = 0.
    drawn: bool = False
    slot: object = None
    span: tuple = ()
    warm_pan: bool = False
    awaiting_draw: object = None
    staged: tuple = ()
    prebind: tuple = ()
    first_paint: float = 0.
    pan_paint: float = 0.
    late_files: tuple = ()
    cold_scan: film_timing.Scan | None = None
    cold_area: int = 0
    region_folder: Path | None = None
    region_request: Path | None = None
    replacement: _Tile | None = None
    region_bound: bool = False
    unconfirmed: bool = False
    fit_until: float = 0.
    controls: tuple = ()
    # Coordinates only. A new view or grade never inherits another GPU object.
    expand: tuple = ()
    pilot: tuple = ()
    part_count: int = 0
    uploading: bool = False
    check_at: float = 0.
    worker_check_at: float = 0.
    focus_revision: int = field(default_factory=lambda: preview_guard.focus_revision)

    def invalidated(self):
        return (self.revision != preview_guard.detail_revision
                or self.focus_revision != preview_guard.focus_revision)


_detail = None
_at_fit = None
_handle = None
_retired = []


def _redraw(detail):
    for window in bpy.context.window_manager.windows:
        if window.as_pointer() == detail.view.key[1]:
            for area in window.screen.areas:
                if area.as_pointer() == detail.view.key[3]:
                    for region in area.regions:
                        if region.as_pointer() == detail.view.key[4]:
                            region.tag_redraw()
                            return


def active():
    return _detail is not None


def progress(scene, region):
    """Count visible work in the matching editor, without touching the GPU or disk."""
    detail = _detail
    if (not detail or detail.invalidated() or detail.fit_until or detail.unconfirmed
            or detail.view.key[0] != scene.session_uid or detail.view.key[4] != region.as_pointer()):
        return
    if detail.expand:
        return int(detail.drawn), detail.part_count
    tile = detail.pending or detail.replacement or (detail.tiles[-1] if detail.tiles else None)
    if tile:
        if tile.texture is None:
            # The pilot already covers the first piece of a steady expansion.
            # A real pan starts its own count at the new focus.
            covered = detail.drawn and tile.parts and tile.parts[0] == detail.pilot
            return int(bool(covered)), max(1, len(tile.parts))
        if isinstance(tile.texture, viewport_texture.Mosaic) and not tile.texture.complete:
            return tile.texture.ready, tile.texture.total


def fit_ready(view):
    """The immediately preceding request validated a direct native Film input."""
    return bool(_at_fit and _at_fit.view is view and not _at_fit.invalidated())


def next_poll(normal):
    """Use the normal scheduler, briefly waking sooner for interactive pans."""
    detail = _detail
    if not detail:
        if _at_fit and _at_fit.due:
            return min(normal, .024)
        return normal
    if detail.uploading:
        return min(normal, .016)
    now = time.monotonic()
    if detail.pending:
        # Only accelerate the initial pair. A slow full scan or secondary
        # renderer must not leave a high frequency timer running.
        if now - detail.started < 3. and (not detail.tiles or detail.warm_pan):
            return min(normal, .016)
        return normal
    if detail.demand and detail.due > now:
        return min(normal, max(.008, detail.due - now))
    if detail.slot and now < detail.responsive_until:
        return min(normal, .024)
    return normal


def _move(detail, demand, now):
    # Coalesce nearby draw events, but never keep deferring a continuous
    # drag on an available renderer. Don't launch a cold child mid-drag.
    if not detail.demand:
        detail.burst_started = now
    detail.geometry = detail.demand = demand
    detail.cold_due = now + .065
    if detail.region_folder or detail.slot or detail.worker:
        detail.due = min(now + .018, detail.burst_started + .12)
    else:
        detail.due = detail.cold_due


def awaiting_first():
    detail = _detail
    return detail is not None and (not detail.tiles or
                                   (detail.slot is not None and detail.slot.is_dir()) or
                                   (detail.warm_pan and detail.pending is not None))


def _cleanup_worker(scratch):
    # A locked temporary file must not strand an exited process in the
    # concurrency guard or stop Blender's timer from reaping other children.
    try:
        scratch.cleanup()
    except OSError as exc:
        print('Could not clear retired detail worker files:', exc)


def _reap_detail_worker(detail):
    if detail.worker and detail.worker[0].poll() is not None:
        _cleanup_worker(detail.worker[1])
        detail.worker = None


def _reap():
    for worker in tuple(_retired):
        process, scratch = worker
        if process.poll() is not None:
            _retired.remove(worker)
            _cleanup_worker(scratch)
    return .1 if _retired else None


def _retire(worker):
    # Avoid waiting for the child to release graphics resources inside
    # a mouse event or draw callback.
    process, _ = worker
    if process.poll() is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    _retired.append(worker)
    if not bpy.app.timers.is_registered(_reap):
        bpy.app.timers.register(_reap, first_interval=.1, persistent=True)


def clear():
    global _detail, _at_fit
    _at_fit = None
    detail, _detail = _detail, None
    if not detail:
        return
    if detail.cold_scan and detail.first_paint:
        detail.cold_scan.painted(detail.cold_area, detail.first_paint - detail.started)
    if detail.worker:
        _retire(detail.worker)
    if detail.slot:
        try:
            detail.slot.rmdir()
        except OSError:
            pass  # Already closed, or accepted by the renderer.
    # Withdraw the hint first. The scan owns its private directory and can
    # finish normally even if it already opened the request on Windows.
    hint = detail.region_folder / 'region.json' if detail.region_folder and detail.pending else None
    for path in (hint, detail.awaiting_draw, detail.pending.path if detail.pending else None):
        if not path:
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # The shared worker reaps abandoned first tiles too.
    if detail.drawn:
        _redraw(detail)


def _can_pan(plan, *, shared=False):
    # A live first-tile session reads one more bounded EXR window in series,
    # before its full scan starts. Only a second process can overlap that scan.
    x, y, right, top = plan['padded']
    w, h = plan['size']
    return (right - x) * (top - y) <= 3_000_000 and (shared or w * h <= 24_000_000)


def _pan_headroom(plan):
    # Check at launch, including after an idle worker timed out. Reusing a
    # live worker or the serial slot does not require a system memory probe.
    from . import focus_memory
    left, bottom, right, top = plan['padded']
    return focus_memory.available() >= (768 << 20) + (right - left) * (top - bottom) * 256


def _cold_window(job, plan, now):
    """Only race a live GPU pass. Never open or bind an unfinished EXR."""
    if (job.cancelled or job.draft or job.retire_at or job.done.is_file()
            or job.done.with_name('result.exr').exists()):
        return False
    scan = job.scan
    if not scan:
        return True
    left, bottom, right, top = plan['padded']
    remaining, budget = scan.window(now, (right-left) * (top-bottom))
    return remaining > budget


def _start_cold(detail, plan, job, now, *, initial=False):
    """Cold tile and cold pan use the same admission and memory checks."""
    from . import jobs
    if job and not _cold_window(job, plan, now):
        return False
    if not _pan_headroom(plan):
        return False
    detail.worker = jobs._start(dict(mode='film_session'))
    if job and job.scan:
        job.scan.overlapped = True
        if initial:
            left, bottom, right, top = plan['padded']
            detail.cold_scan = job.scan
            detail.cold_area = (right-left) * (top-bottom)
    return True


def _priority_plan(detail, plan, center):
    """Shrink the first physical render only when a bounded follow-up is possible."""
    if not _can_pan(plan, shared=True):
        return plan
    parts = viewport_coverage.plan(plan['box'], center, detail.size)
    if len(parts) < 2:
        return plan
    x, y, r, t = parts[0]
    # Preserve filter support, original grain coordinates, and physical pitch.
    # visible_box includes two feather margins and a rounding pixel.
    margin = 2 * film_tile.FEATHER + 1
    span = r-x-margin, t-y-margin
    if min(span) <= 0:
        return plan
    focus = (x+r) / (2*detail.size[0]), (y+t) / (2*detail.size[1])
    first = film_tile.plan(detail.recipe, detail.size, focus, span)
    if not first or first['box'] != parts[0]:
        return plan

    def cost(p):
        l, b, u, v = p['padded']
        return (u-l) * (v-b)

    # Reconfiguring a renderer for a near-identical padded input loses time.
    if cost(first) > .65 * cost(plan):
        return plan
    detail.expand, detail.pilot = tuple(plan['box']), tuple(first['box'])
    detail.part_count = len(parts)
    detail.geometry = ()  # The next draw supplies the live expansion request.
    return first


def _new_tile(detail, box, path, process):
    # A late zoom can still carry the Fit snapshot. The exact location of
    # the requested rectangle takes precedence over that old center.
    center = detail.geometry[0] if detail.geometry else (
        (box[0]+box[2]) / (2*detail.size[0]), (box[1]+box[3]) / (2*detail.size[1]))
    return _Tile(tuple(box), path, process=process, parts=viewport_coverage.plan(box, center, detail.size))


def _send(detail, plan, folder, process, *, first=False):
    name = "detail-" + uuid4().hex
    if first and _can_pan(plan, shared=True):
        detail.slot = folder / (name + '.slot')
        detail.slot.mkdir()
    film_session.publish(folder / 'detail.json', dict(detail.inputs, plan=plan, name=name))
    detail.pending = _new_tile(detail, plan['box'], folder / (name + '.npy'), process)


def _covers(box, target):
    # Let a small pan use the feathered margin. At the actual image edge
    # the entire footprint is usable and plan() will clamp both rectangles.
    x, y, right, top = box
    l, b, r, t = target
    margin = film_tile.FEATHER
    return x <= l + margin and y <= b + margin and right >= r - margin and top >= t - margin


def _lookup_pan(detail, *, cache_only=False):
    """Promote a covering tile or return the missing plan, without consuming demand."""
    center, span = detail.demand
    # The native renderer rebuilds on size changes. At the same zoom the
    # measured span can drift by fractions of a pixel between draw calls.
    if detail.span and all(abs(a - b) < 1 for a, b in zip(detail.span, span)):
        span = detail.span
    # A cache hit only needs the output box. Avoid rebuilding the padded
    # Film recipe (including a deep copy) for an already rendered pan.
    if detail.tiles:
        box = film_tile.visible_box(detail.size, center, span)
        if not box:
            return None, span
        for index in range(len(detail.tiles) - 1, -1, -1):
            if _covers(detail.tiles[index].box, box):
                if index != len(detail.tiles) - 1:
                    detail.tiles.append(detail.tiles.pop(index))
                return None, span
    return (None if cache_only else film_tile.plan(detail.recipe, detail.size, center, span)), span


def _pan(detail, now, *, warm_only=False):
    """Coalesce motion to the most recent visible rectangle, one request at a time."""
    if not detail.demand or detail.pending or now < detail.due or _retired:
        return
    from . import jobs
    if jobs.export_running():
        return
    # A steady view expands after its central crop actually paints. A pan
    # supersedes the planned surround and uses the latest visible rectangle.
    expand = detail.expand
    if expand:
        target = film_tile.visible_box(detail.size, *detail.demand)
        if target and _covers(expand, target):
            if not detail.drawn or (detail.staged and sys.platform == 'darwin'):
                return  # Keep the Mac deferred Reader handoff eligible.
        else:
            expand = ()
        detail.expand = ()
    plan, detail.span = _lookup_pan(detail)
    demand, detail.demand = detail.demand, ()
    if not plan or not _can_pan(plan, shared=True):
        return
    slot, detail.slot = detail.slot, None
    if slot and slot.is_dir():
        name = 'detail-' + uuid4().hex
        request = dict(detail.inputs, plan=plan, name=name)
        if film_session.offer_pan(slot, request):
            # The one-shot slot belongs to the child that wrote the first tile.
            detail.pending = _new_tile(detail, plan['box'], slot.parent / (name + '.npy'),
                                       detail.tiles[0].process)
            detail.warm_pan = True
            return
    if expand:
        # A stationary view may reuse a running worker, never launch another
        # renderer for the surround or race the last part of a full scan.
        if not detail.worker or detail.worker[0].poll() is not None:
            return
        from . import film_preview
        job = film_preview._job
        if not job or job.key != detail.key or not _cold_window(job, plan, now):
            return
    if not _can_pan(plan):
        return  # Never start a concurrent renderer for a large photo.
    if warm_only:
        # The worker closed its slot between paint and submit. Preserve
        # the request until it is safe to revalidate the complete graph.
        detail.demand = demand
        return
    # A later movement can arrive during a long native full-frame scan.
    # Only then start a second worker, subject to the same memory bounds.
    _reap_detail_worker(detail)
    if not detail.worker:
        if now < detail.cold_due:
            # A slot can have expired or a worker exited since the draw.
            # Restore the longer debounce before spawning a new process.
            detail.demand, detail.due = demand, detail.cold_due
            return
        from . import film_preview
        job = film_preview._job
        if job and (job.key != detail.key or not job.interactive or job.signature != detail.signature[0]):
            return
        if not _start_cold(detail, plan, job, now):
            return
    _send(detail, plan, Path(detail.worker[1].name), detail.worker[0])


def _candidate(scene, views, edge):
    # Only warm an existing session for a genuine 1:1 view. The final
    # plan and signature still use the actual dimensions after decoding.
    if not edge or not any(v.detail_visible and max(v.size) < edge and v.zoom * max(v.size) >= .96 * edge
                           for v in views):
        return
    stack = _stack(scene)
    if stack:
        return stack[0]


def prepare(scene, views, edge):
    """Overlap device setup with native decoding. No render or new worker."""
    from . import film_preview
    session = film_preview._session
    if not session or film_preview.busy() or session.process.poll() is not None:
        return
    try:
        film = _candidate(scene, views, edge)
        if film and film.status == 'Ready' and film_preview._result_image(film):
            (session.folder / 'prepare-detail').touch()
            session.last = time.monotonic()
    except (AttributeError, KeyError, OSError, ValueError, RuntimeError):
        pass  # Session closed or graph changed. Normal setup remains available.


def waiting_for_fit(scene, views, edge, elapsed):
    """An in-flight Fit must leave the serial renderer before the full scan."""
    from . import film_preview
    if elapsed >= 25.:
        return False
    try:
        film = _candidate(scene, views, edge)
        if film and not film_preview._result_image(film):
            phase = film_preview._worker_phase(film)
            # A queued recipe can be held by unrelated work. Only extend
            # the wait for this exact, live and non-cancellable native pass.
            if elapsed < 5.:
                return phase in {'QUEUED', 'PROCESSING'}
            job = film_preview._job
            return bool(phase == 'PROCESSING' and job and job.interactive and not job.draft
                        and job.key == film_preview._key(film) and job.process.poll() is None)
    except (AttributeError, KeyError, OSError, ValueError, RuntimeError):
        pass
    return False


def _file_id(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def stage(photo, views, requests):
    """Give the first detail the GPU before changing the Reader.

    Only use a newly completed linear EXR shared by Reader and Developer.
    A different calibration, automatic exposure or unknown graph needs the
    normal bind so that Blender computes the actual upstream result first.
    """
    if (_detail or len(views) != 1 or not views[0].detail_visible or len(requests) != 2 or photo.packed):
        return False
    try:
        early = full_source(photo, views, requests)
        if not early:
            return False
        # Windows JPEG staging is for a passive Fit only. If the first
        # zoom is already visible, preserve the normal priority-tile path.
        if (sys.platform == 'win32' and requests[0][1]['settings'].get('camera_input') == 'IMAGE'
                and views[0].zoom * max(views[0].size) >= .96 * max(early[1])):
            return False
        return bool(_request(photo.scene, views, early) or _detail)
    except Exception as exc:
        clear()
        print('Photo detail staging unavailable:', exc)
        return False


def full_source(photo, views, requests):
    """Verify a single camera calibration and source/EXR file identities."""
    (_, reader), (developer, developed) = requests
    # Use the exact full decode. The LibRaw Reader and default Developer
    # share its WB and calibration. Apple RAW, custom profiles, LUTs and
    # split developments continue to bind before evaluating any detail.
    settings = reader['settings']
    if settings.get('camera_input') == 'AUTO':
        if (sys.platform not in {'darwin', 'win32'} or settings.get('white_balance') != 'CAMERA'
                or settings.get('look') != 'NONE'):
            return None
    elif settings.get('camera_input') != 'IMAGE':
        return None
    elif sys.platform != 'darwin':
        from . import raster
        if sys.platform != 'win32' or Path(reader['source']).suffix.lower() not in raster.JPEG_EXTENSIONS:
            return None
    if (not developer or developer.auto_exposure != 'AS_SHOT' or developer.photo_uid != photo.uid
            or developer.error or developer.get('recipe_dirty')
            or settings != developed['settings'] or reader['key'] != developed['key']
            or settings.get('preview') or settings.get('preview_limit') or settings.get('preview_percent')
            or photo.decode_key != catalog.request(photo, 'preview')['key']
            or photo.decode_key != catalog.request(photo, 'preview', developer)['key']):
        return None
    from contextlib import closing
    import OpenImageIO as oiio
    path = Path(reader['output']).resolve()
    if path.stem != reader['key'] or path != Path(developed['output']).resolve():
        return None
    source = Path(reader['source'])
    token = (photo.image.session_uid, source, _file_id(source), _file_id(path))
    with closing(oiio.ImageInput.open(str(path))) as header:
        spec = header.spec()
        size = spec.width, spec.height
    from . import adaptive_preview
    if max(size) != adaptive_preview.source_edge(photo) or not preview_view._same_aspect(views[0].size, size):
        return None
    return str(path), size, token


def staged():
    return bool(_detail and _detail.staged)


def holds_painted(token):
    return bool(_detail and _detail.prebind is token and _detail.first_paint and _detail.tiles)


def defer_painted(photo, views, requests):
    '''Keep the zoomed Fit and its painted tile while Film scans the same EXR.'''
    from . import film_preview, raster
    detail = _detail
    if (sys.platform != 'darwin' or not detail or not detail.staged or not detail.first_paint
            or not detail.drawn or not detail.tiles or detail.pending or detail.worker or detail.region_folder
            or detail.invalidated() or photo.packed or len(views) != 1 or not views[0].detail_visible
            or views[0].key != detail.view.key or views[0].size != detail.view.size
            or views[0].zoom * max(views[0].size) < .96 * max(detail.size)
            or len(requests) != 2 or detail.staged[1].suffix.lower() not in raster.JPEG_EXTENSIONS):
        return False
    scene = photo.scene
    token = detail.staged
    try:
        if (requests[0][1]['settings'].get('camera_input') != 'IMAGE'
                or not _matches_controls(scene, detail) or not _current(scene, detail)
                or full_source(photo, views, requests) != (detail.inputs['source'], detail.size, token)):
            return False
        film = _stack(scene)[0]
        previous = film_preview._result_image(film)
        if (previous.is_dirty or previous.packed_file or film.status != 'Ready'
                or dict(film_node.recipe(film), frame=scene.frame_current_final) != detail.recipe):
            return False
        detail.late_files = (token[3], _file_id(Path(detail.inputs['previous'])))
        if not film_preview.defer_native_fit(scene, film, detail, token, painted=True):
            detail.late_files = ()
            return False
    except (AttributeError, IndexError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        # A vanished source, stale graph, or closed worker leaves the ordinary
        # bind and scheduler in charge. The fresh decode was already consumed.
        detail.late_files = ()
        return False
    detail.prebind, detail.staged = token, ()
    return True


def _finishing_mac_tile(detail):
    """The shared renderer cannot start the full scan until this crop finishes."""
    from . import film_preview, raster
    if (detail.first_paint or detail.invalidated() or detail.worker or not detail.controls
            or len(detail.controls[0]) != 6 or not 24_000_000 < detail.size[0] * detail.size[1] <= 33_000_000
            or detail.staged[1].suffix.lower() not in raster.JPEG_EXTENSIONS):
        return False
    session = film_preview._session
    if not session or not session.rendered or session.process.poll() is not None:
        return False
    # A published tile can still be awaiting its first draw. Never grant
    # extra time to an unclaimed request or one from a retired worker.
    tile = detail.pending or (detail.tiles[0] if detail.tiles else None)
    return bool(tile and tile.process is session.process and not (session.folder / 'detail.json').exists())


def wait_for_paint(now):
    """Bound the delay even when the Viewer is hidden or the child stops."""
    detail = _detail
    if not staged():
        return False
    # Software Vulkan can still be computing the first crop at 2.5 s.
    # Starting the Reader composite in the middle of that crop or its
    # first pan makes both compete for the same CPU. Keep a hard deadline.
    # Only extend while work is in flight or the result can actually paint.
    elapsed = now - detail.started
    if sys.platform == 'darwin' and elapsed >= 2.5:
        # Let an accepted large JPEG crop reach the screen before the
        # synchronous Reader fallback. No additional worker or memory budget.
        return now < detail.started + 4. and _finishing_mac_tile(detail)
    if elapsed >= 2.5 and (sys.platform != 'win32' or elapsed >= 10.
                           or not (detail.pending or detail.first_paint or now < detail.responsive_until)):
        return False
    if not detail.first_paint:
        return True
    if detail.warm_pan or (len(detail.tiles) > 1 and detail.tiles[-1].texture is None):
        return True
    if len(detail.tiles) == 1:
        return now - detail.first_paint < .12
    return now - detail.pan_paint < .075


def _controls(scene):
    """A small draw-time guard for native edits without a node callback."""
    effects = scene_pipeline.effects(scene)
    if not 3 <= len(effects) <= 6:
        return None
    cards = []
    for effect in effects:
        node = native_effects.effect_node(effect)
        if not node or node.mute:
            return None
        cards.append((effect.node_group.session_uid, node.as_pointer()))
    render = scene.render
    return (tuple(cards), native_effects.get_input_value(effects[1], 'Exposure'),
            scene.frame_current_final, render.resolution_x, render.resolution_y,
            render.resolution_percentage, render.pixel_aspect_x, render.pixel_aspect_y,
            render.compositor_device, render.compositor_precision)


def _matches_controls(scene, detail):
    try:
        return bool(detail.controls and detail.controls == _controls(scene))
    except (AttributeError, IndexError, KeyError, ReferenceError, RuntimeError, TypeError, ValueError):
        return False


def _request(scene, views, early=None):
    global _detail, _at_fit
    from . import film_preview
    stack = _stack(scene)
    if not stack:
        return
    film, image, exposure, levels = stack
    last = film_preview._result_image(film)
    if (not last or film.status != 'Ready' or not last.get('photo_editor_decode_cache')
            or last.packed_file or film_preview.busy()):
        return
    path = bpy.path.abspath(image.filepath, library=image.library)
    size = bound_size = catalog.preview_size(image)
    if early:
        if image.session_uid != early[2][0]:
            return
        path, size, token = early
    view = max((v for v in views if v.detail_visible), key=lambda v: v.zoom * max(v.size), default=None)
    if view is None:
        return
    scale = view.zoom * max(view.size) / max(size)
    if (scale <= 0. or max(view.size) >= max(size) or view.size != tuple(last.size)
            or bound_size != (scene.render.resolution_x, scene.render.resolution_y)):
        return
    key = film_preview._key(film)
    recipe = dict(film_node.recipe(film), frame=scene.frame_current_final)
    if scale < .96:
        # Keep just the immutable inputs for a possible zoom *after*
        # automatic full refinement starts. No extra worker at Fit.
        previous = film_preview._seen.get(key)
        if (staged() or len(views) != 1 or size[0] * size[1] > 24_000_000
                or not previous or not previous[1] or last.is_dirty
                or film.get(film_preview._stamp_key(film)) != previous[0] + ':' + last['photo_editor_decode_cache']):
            return
    else:
        span = (view.width / scale, view.height / scale)
        plan = film_tile.plan(recipe, size, view.center, span)
        if not plan:
            return
    signature, missing = film_preview._signature(film, scene)
    if missing or not signature[1] or (not early and (key, signature[0]) in film_preview._recent_results):
        return
    if early and film.get(film_preview._stamp_key(film)) != signature[0] + ':' + last['photo_editor_decode_cache']:
        return
    inputs = dict(source=str(Path(path).resolve()) if staged() else path, exposure=exposure,
                  levels=levels, previous=bpy.path.abspath(last.filepath, library=last.library))
    if levels == 'auto':
        from . import film_scope, levels_math
        measured = film_scope.lookup(last)
        if measured is not None:
            bounds = levels_math.auto_points(measured.low, measured.high)
            inputs['levels'] = levels_math.even_points(*bounds) if bounds else None
    stamp = (signature, levels, last.session_uid)
    controls = _controls(scene)
    if not controls:
        return
    if scale < .96:
        files = tuple(_file_id(Path(inputs[name])) for name in ('source', 'previous'))
        detail = _Detail(key, view, stamp, size, recipe, inputs, time.monotonic(),
                         preview_guard.detail_revision, late_files=files, controls=controls)
        if early:
            if not film_preview.defer_native_fit(scene, film, detail, token):
                return False
            detail.prebind = token
        _at_fit = detail
        return bool(early)
    if staged():
        # Only the Reader identity is expected to change. Recheck the real
        # bound path and all rendering inputs before retaining any textures.
        old = _detail
        if (old.revision == preview_guard.detail_revision and old.key == key
                and old.view.key == view.key and old.view.size == view.size and old.size == size
                and old.recipe == recipe and old.signature[2] == last.session_uid
                and old.inputs == inputs and old.staged[2] == _file_id(old.staged[1])
                and old.staged[3] == _file_id(Path(path))):
            old.staged = ()
            old.signature = stamp
            old.controls = controls
            old.focus_revision = preview_guard.focus_revision
            return
        clear()
    session = film_preview.warm_session()
    session.last = time.monotonic()
    detail = _Detail(key, view, stamp, size, recipe,
                     inputs, session.last, preview_guard.detail_revision, controls=controls)
    if early:
        detail.staged = token
    detail.span = span
    first = _priority_plan(detail, plan, view.center)
    _send(detail, first, session.folder, session.process, first=True)
    _detail = detail


def request(scene, views):
    if not staged():
        clear()
    try:
        _request(scene, views)
    except Exception as exc:
        # A custom group, a missing file or a failed optional worker must
        # never prevent the normal Reader swap and whole-image evaluation.
        print('Photo detail unavailable:', exc)
    finally:
        if staged():
            clear()  # Unusable or cached full frame. Never keep the old layer.


def _current(scene, detail=None):
    from . import film_preview
    if detail is None:
        detail = _detail
    stack = _stack(scene)
    if not stack:
        return False
    film, image, exposure, levels = stack
    last = film_preview._result_image(film)
    signature, missing = film_preview._signature(film, scene)
    origin = detail.staged or detail.prebind
    if origin:
        uid, source, identity, exr = origin
        if (uid != image.session_uid or _file_id(source) != identity
                or _file_id(Path(detail.inputs['source'])) != exr):
            return False
    if detail.late_files and (not last or last.is_dirty or last.packed_file
            or detail.late_files != tuple(_file_id(Path(detail.inputs[name])) for name in ('source', 'previous'))):
        return False
    return (not missing and last and exposure == detail.inputs['exposure'] and film_preview._key(film) == detail.key
            and (signature, levels, last.session_uid) == detail.signature
            and catalog.preview_size(image) == (detail.view.size if origin else detail.size))


def _offer_region(detail, job, box):
    """Ask this direct scan for one crop. Never retain the full array here."""
    from . import focus_memory
    if (not box or not job or not job.scan or job.key != detail.key
            or job.scan.size != detail.size or job.signature != detail.signature[0]
            or job.draft or job.cancelled or job.retire_at or job.done.is_file()
            or job.done.with_name('result.exr').exists()):
        return False
    folder = job.done.parent
    if detail.region_folder and detail.region_folder != folder:
        return False
    name = 'region-' + uuid4().hex
    tile = _new_tile(detail, box, folder / (name + '.npy'), job.process)
    # A painted large image already owns the sole scan. Allow only a
    # bounded copy from that scan, never another renderer or a full read.
    large = job.scan.area > 24_000_000
    if (tile.area > 3_000_000 or tile.area >= job.scan.area
            or (large and (job.scan.area > 33_000_000 or tile.area > 1_500_000
                           or not detail.first_paint or not detail.prebind))
            or focus_memory.available() < (512 << 20) + tile.area * 64):
        return False
    # The provisional tile's levels can be derived from the small Fit.
    # Preserve 'auto' here so the worker uses the new full-frame scope.
    film_session.publish(folder / 'region.json',
                         dict(name=name, size=detail.size, box=box, levels=detail.signature[1], painted_large=large))
    detail.region_folder = folder
    detail.region_request = tile.path
    detail.pending = tile
    return True


def _follow_scan(detail, now):
    """Replace a provisional crop using the final scan before EXR publication."""
    if (not detail.first_paint or not detail.tiles or not detail.geometry or detail.staged
            or detail.pending or detail.demand or detail.region_folder or detail.uploading
            or now < detail.cold_due or detail.invalidated()):
        return
    if detail.worker:
        # The last pan may leave an idle worker here until its 60 s
        # timeout. Reap it even without another input, off the draw path.
        if now < detail.worker_check_at:
            return
        detail.worker_check_at = now + .25
        _reap_detail_worker(detail)
    from . import film_preview
    job = film_preview._job
    if (not job or not job.scan or job.key != detail.key or job.signature != detail.signature[0]
            or not job.interactive or job.switch_requested or film_preview._pending
            or (detail.slot and detail.slot.is_dir())):
        return
    if detail.worker and (not detail.prebind or not job.deferred or detail.prebind is not job.deferred.token
                          or detail.expand or job.scan.area > 24_000_000
                          or now - max(detail.first_paint, detail.pan_paint, detail.cold_due) < .25):
        return
    box = film_tile.visible_box(detail.size, *detail.geometry)
    if not box:
        return
    if job.scan.area <= 24_000_000:
        # A cold pan can still win earlier in a scan. Don't take its slot
        # until a new renderer would take longer than completing this one.
        x, y, r, t = box
        remaining, budget = job.scan.window(now, (r-x)*(t-y))
        # Keep the warm pan worker for direct manipulation. Only offer
        # an extra region near the estimated end of this deferred scan.
        if remaining > budget or (detail.worker and remaining > .5):
            return
    # poll() has just validated controls, source and Film identity. Keep
    # those exact file identities for the post-bind check in finish_region.
    files = detail.late_files or tuple(_file_id(Path(detail.inputs[k])) for k in ('source', 'previous'))
    if _offer_region(detail, job, box):
        detail.late_files = files


def _resume_pan(detail, box):
    """Leave the latest demand for the existing pan worker on the next validated tick."""
    if (not box or not detail.worker or not detail.prebind or not detail.region_folder
            or detail.region_bound or _covers(detail.pending.box, box) or detail.worker[0].poll() is not None):
        return False
    # A response may already be on disk. It has a unique filename and is
    # cleaned up with the full scan. Do not upload a now off-screen region.
    try:
        (detail.region_folder / 'region.json').unlink(missing_ok=True)
    except OSError:
        pass
    detail.region_folder = detail.region_request = detail.pending = None
    return True


def _update_region(detail, now):
    # A pan can replace an unread request. A worker that has already begun
    # publishing the old box cannot send more. Never spawn a second renderer.
    if not detail.demand or now < detail.due:
        return
    box = film_tile.visible_box(detail.size, *detail.demand)
    if detail.pending and _resume_pan(detail, box):
        return
    detail.demand = ()
    if box and detail.pending and not detail.region_bound and not _covers(detail.pending.box, box):
        from . import film_preview
        _offer_region(detail, film_preview._job, box)


def discard_deferred(pending):
    """Drop only the overlay belonging to this deferred request."""
    if any(item and item.prebind is pending.token for item in (_detail, _at_fit)):
        clear()


def commit_deferred(job, scene, signature):
    """Transfer a matching crop to the now verified full-size Reader."""
    global _at_fit
    pending = job.deferred
    _at_fit = None
    detail = _detail
    if not detail:
        return
    if (detail.prebind is not pending.token or detail.key != job.key
            or detail.signature[0] != job.signature or detail.size != pending.size
            or detail.revision != preview_guard.detail_revision
            or (not pending.painted and detail.region_folder != job.done.parent)):
        clear()
        return
    if pending.painted:
        # Only now move the already painted crop to the verified-result
        # handoff. Until this point it can still use the serial pan slot.
        detail.region_folder = job.done.parent
    detail.prebind = ()
    # Film can observe the return to 1:1 before the next viewport poll.
    detail.fit_until = 0.
    detail.signature = (signature, *detail.signature[1:])
    detail.controls = _controls(scene)
    detail.focus_revision = preview_guard.focus_revision


def finish_region(job, scene=None, image=None):
    """Consume an atomic crop before job cleanup, or retire it on any miss."""
    detail = _detail
    if (not detail or not detail.region_folder or detail.region_bound
            or detail.region_folder != job.done.parent):
        return
    try:
        if (image is None or job.key != detail.key or job.signature != detail.signature[0]
                or job.owner_scene != scene.session_uid or tuple(image.size) != detail.size):
            clear()
            return
        load()
        if detail is not _detail:
            return
        # An old pilot in the list is not proof that the latest pan's
        # requested crop arrived. A failed worker may even clear pending.
        latest = detail.replacement or (detail.tiles[-1] if detail.tiles else None)
        if not latest or (detail.region_request and latest.path != detail.region_request):
            clear()
            return
        # Only the verified Film image can change at this boundary. Keep
        # the original source identity, recipe, levels and both revisions.
        detail.inputs['previous'] = bpy.path.abspath(image.filepath, library=image.library)
        detail.late_files = (detail.late_files[0], _file_id(Path(detail.inputs['previous'])))
        detail.signature = (*detail.signature[:2], image.session_uid)
        if detail.invalidated() or not _current(scene, detail):
            clear()
            return
        detail.region_bound = True
        if detail.unconfirmed:
            detail.unconfirmed = False
            _redraw(detail)
    except Exception as exc:
        clear()
        print('Photo detail handoff unavailable:', exc)


def _zoom_during_scan(scene, views, now):
    """Prefer a fast tile, else take the region directly from the ongoing scan."""
    global _detail, _at_fit
    from . import film_preview, jobs
    detail = _at_fit
    if (detail.invalidated() or len(views) != 1 or views[0].key != detail.view.key
            or views[0].size != detail.view.size or not views[0].detail_visible
            or jobs.export_running() or now - detail.started > 300):
        _at_fit = None
        return
    view = views[0]
    scale = view.zoom * max(view.size) / max(detail.size)
    if scale < .96 or not view.zoom_drawn:
        detail.due = 0.
        return
    # A quick switch or double click should never launch another renderer.
    if not detail.due:
        detail.due = now + .1
    if now < detail.due or _retired:
        return
    _at_fit = None
    job = film_preview._job
    if (not job or job.key != detail.key or not job.interactive or job.draft or job.cancelled
            or job.signature != detail.signature[0] or job.done.is_file()
            or job.process.poll() is not None or film_preview._mask_job or film_preview._pending):
        return
    span = view.width / scale, view.height / scale
    plan = film_tile.plan(detail.recipe, detail.size, view.center, span)
    if not _current(scene, detail):
        return
    if plan and _can_pan(plan) and _start_cold(detail, plan, job, now, initial=True):
        _detail = detail
        first = _priority_plan(detail, plan, view.center)
        if detail.cold_scan:
            x, y, r, t = first['padded']
            detail.cold_area = (r-x) * (t-y)
        _send(detail, first, Path(detail.worker[1].name), detail.worker[0])
    else:
        # No approximations for diffusion or halation. The completed scan
        # already contains all spatial effects even if a local plan is unsafe.
        box = plan['box'] if plan else film_tile.visible_box(detail.size, view.center, span)
        if not _offer_region(detail, job, box):
            return
        _detail = detail
    detail.started, detail.due, detail.view, detail.span = now, 0., view, span


def _pause_at_fit(scene, detail, job, now):
    """Start one bounded wait for the same painted crop, whichever timer sees Fit first."""
    pending = getattr(job, 'deferred', None)
    if (not detail.prebind or not pending or not pending.painted or pending.token is not detail.prebind
            or job.owner_scene != scene.session_uid or job.key != detail.key or job.signature != detail.signature[0]
            or pending.invalidated() or (detail.fit_until and now >= detail.fit_until)
            or not _matches_controls(scene, detail) or not _current(scene, detail)):
        return False
    if not detail.fit_until:
        # A busy host may deliver the second zoom well after the input.
        # Preserve only the already running, validated scan across that
        # gap. A completed scan retains its shorter publication deadline.
        detail.fit_until = now + (1.5 if job.done.is_file() else 4.)
        detail.unconfirmed = True
        detail.geometry = detail.demand = ()
    return True


def hold_completed_fit(job, scene):
    """Allow a quick return to a completed scan without publishing it at Fit."""
    from . import jobs
    detail = _detail
    try:
        pending = job.deferred
        if (not detail or not pending or not pending.painted or pending.token is not detail.prebind
                or detail.invalidated() or jobs.export_running() or len(bpy.context.window_manager.windows) != 1):
            return False
        now = time.monotonic()
        if now - detail.started > 300:
            clear()
            return False
        views = preview_view.capture_views(scene)
        if len(views) != 1:
            return False
        view = views[0]
        if (view.key != detail.view.key or not view.detail_visible or view.size != detail.view.size
                or not 0. < view.zoom * max(view.size) < .95 * max(detail.size)
                or view.zoom * view.image_width > view.width * 1.01
                or view.zoom * view.image_height > view.height * 1.01):
            return False
        # Check the deadline only after confirming the user is still
        # at Fit. The Film timer can beat the viewport poll on return.
        if detail.fit_until:
            if now >= detail.fit_until:
                clear()
                return False
            detail.fit_until = min(detail.fit_until, now + 1.5)
        return _pause_at_fit(scene, detail, job, now)
    except (AttributeError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return False  # The normal publication checks will reject a closed or edited view.


def poll(scene, views):
    detail = _detail
    try:
        if not detail:
            if _at_fit:
                _zoom_during_scan(scene, views, time.monotonic())
            return
        now = time.monotonic()
        view = next((v for v in views if v.key == detail.view.key), None)
        from . import jobs
        if (detail.invalidated() or jobs.export_running()
                or not view or not view.detail_visible or view.size != detail.view.size
                or now - detail.started > 300):
            clear()
            return
        if view.zoom * max(view.size) < .95 * max(detail.size):
            # A quick Z round trip can still use the exact scan in flight.
            # Hide the crop and forget the pan. Never promote it while at Fit.
            from . import film_preview
            if len(views) != 1 or not _pause_at_fit(scene, detail, film_preview._job, now):
                clear()
            return
        if detail.fit_until:
            # The deadline bounds time spent *at Fit*. The window can be
            # blocked presenting the first zoom frame past that deadline.
            # Once back at 1:1 keep a still-valid scan. The lifetime limit
            # above, controls and the complete identity below still apply.
            if not _matches_controls(scene, detail):
                clear()
                return
            detail.fit_until = 0.
        # Check the mailbox more often than the upstream graph. A new
        # publication always takes the full validation path before loading.
        if (detail.region_folder and detail.pending and now < detail.check_at
                and not detail.pending.path.is_file()):
            if _matches_controls(scene, detail):
                _update_region(detail, now)
            else:
                clear()
            return
        if not _current(scene):
            clear()
            return
        if detail.unconfirmed:
            detail.unconfirmed = False
            if detail.tiles:
                _redraw(detail)
        detail.check_at = now + .15
        load()
        if _detail is detail:
            if detail.region_folder:
                _update_region(detail, time.monotonic())
            else:
                _pan(detail, time.monotonic())
                _follow_scan(detail, time.monotonic())
    except Exception as exc:
        clear()
        print('Photo detail expired:', exc)


def _offer_fit_region(now):
    """Offer a rectangle before the Reader composite releases the main scheduler."""
    global _detail, _at_fit
    detail = _at_fit
    if (_detail or not detail or not detail.demand or now < detail.due or detail.invalidated()
            or now - detail.started > 300 or bpy.app.is_job_running('RENDER')):
        return
    from . import film_preview, jobs
    job = film_preview._job
    if (not job or not job.early_fit or not job.interactive or not job.scan or job.key != detail.key
            or job.signature != detail.signature[0] or job.owner_scene != detail.view.key[0]
            or job.cancelled or job.draft or job.retire_at or job.switch_requested or film_preview._pending
            or film_preview._mask_job or jobs.export_running() or job.process.poll() is not None):
        return
    box = film_tile.visible_box(detail.size, *detail.demand)
    if not box:
        return
    x, y, right, top = box
    remaining, budget = job.scan.window(now, (right - x) * (top - y))
    if remaining >= budget:
        # Preserve the normal chance of a faster independent tile.
        return
    if _offer_region(detail, job, box):
        # Do not traverse the graph during a composite. The idle poll or
        # verified result handoff must check the entire stack before drawing.
        detail.unconfirmed = True
        detail.started, detail.due, detail.demand = now, 0., ()
        _detail, _at_fit = detail, None


def during_composite():
    """Send only the visible rectangle to an already running worker."""
    if not _detail and _at_fit and _at_fit.demand:
        try:
            _offer_fit_region(time.monotonic())
        except (OSError, RuntimeError, TypeError, ValueError, ReferenceError):
            clear()
            return
    load()
    detail = _detail
    if (not detail or not detail.slot or not detail.demand or detail.pending
            or bpy.app.is_job_running('RENDER')):
        return
    # load() checked the revision and export guard. Use only the captured
    # recipe, immutable paths and geometry from the last matching draw.
    # Never traverse the stack or launch a process during compositing.
    try:
        _pan(detail, time.monotonic(), warm_only=True)
    except (ValueError, TypeError, OSError, RuntimeError) as exc:
        clear()
        print('Photo detail offer failed:', exc)


def load():
    # Poll the atomic worker result even during a slow full-frame composite.
    # No Blender image data or node trees are read or modified here.
    detail = _detail
    try:
        from . import jobs
        if detail and (detail.invalidated() or jobs.export_running()):
            clear()
            return
        if detail and detail.uploading:
            _redraw(detail)
        if detail and detail.awaiting_draw and detail.drawn:
            # Acknowledge the first paint on the timer, never from a draw
            # handler. The worker can also reap the file after an early pan.
            detail.awaiting_draw.unlink(missing_ok=True)
            detail.awaiting_draw = None
        if not detail or not detail.pending:
            return
        tile = detail.pending
        # A native crash cannot publish .failed. Poll the original child
        # before checking the file so a final atomic publication still wins.
        exited = tile.process is not None and tile.process.poll() is not None
        if not tile.path.is_file():
            failed = tile.path.with_suffix('.failed')
            if exited or failed.is_file():
                failed.unlink(missing_ok=True)
                detail.pending = None
                detail.warm_pan = False
                if not detail.tiles:
                    clear()
            return
        if (detail.region_folder and detail.worker and detail.demand
                and _resume_pan(detail, film_tile.visible_box(detail.size, *detail.demand))):
            return
        x, y, right, top = tile.box
        if detail.region_folder and not tile.area * 16 < tile.path.stat().st_size <= tile.area * 16 + 4096:
            raise ValueError('Invalid Film region size')
        pixels = np.load(tile.path, allow_pickle=False)
        if not detail.tiles and detail.slot:
            detail.awaiting_draw = tile.path
            detail.responsive_until = time.monotonic() + film_session._PAN_WINDOW
        else:
            tile.path.unlink()
        if pixels.shape != (top-y, right-x, 4) or pixels.dtype != np.float32:
            raise ValueError('Invalid preview texture')
        tile.pixels = pixels.ravel()
        detail.pending = None
        detail.warm_pan = False
        if detail.tiles and detail.region_request == tile.path:
            # Auto Levels on the pilot used Fit's whole field of view. Keep
            # it visible until the exact region is fully uploaded. Never
            # blend these two sets of black and white points together.
            while detail.tiles and (len(detail.tiles) >= _MAX_TILES or
                                    sum(t.area for t in detail.tiles) + tile.area > _MAX_PIXELS):
                detail.tiles.pop(0)
            if detail.tiles:
                detail.replacement = tile
                detail.uploading = True
                _redraw(detail)
                return
        detail.tiles.append(tile)
        excess = sum(t.area for t in detail.tiles) - _MAX_PIXELS
        if detail.demand and len(detail.tiles) > 1:
            # A reverse pan may have exposed a cached tile while this one
            # was in flight. Restore draw priority before the next upload
            # even if the cache has room and the pan timer is not due yet.
            _lookup_pan(detail, cache_only=True)
        while len(detail.tiles) > _MAX_TILES or excess > 0:
            excess -= detail.tiles.pop(0).area
        _redraw(detail)
    except Exception as exc:
        clear()
        print('Photo detail load failed:', exc)


def draw_texture_2d(texture, position, width, height, **kwargs):
    if isinstance(texture, viewport_texture.Mosaic):
        texture.draw(position, width, height, focus=kwargs.pop('focus', None))
    else:
        kwargs.pop('focus', None)
        _draw_texture(texture, position, width, height, **kwargs)


def _advance_replacement(detail, focus):
    """Upload privately, then change the displayed set in a single draw."""
    tile = detail.replacement
    if not tile:
        return
    if len(tile.parts) > 1:
        if tile.texture is None:
            tile.texture = viewport_texture.Mosaic(tile.box, tile.pixels, tile.parts)
            tile.pixels = None
        tile.texture.advance(focus)
        if not tile.texture.complete:
            detail.uploading = True
            return
    detail.tiles[:] = [tile]
    detail.replacement = None
    detail.pilot = detail.expand = ()


def _draw_tiles(tiles, size, visible):
    """Skip hidden uploads and draws only behind a fully opaque foreground."""
    tile = tiles[-1]
    if len(tiles) > 1 and tile.texture is not None and getattr(tile.texture, 'complete', True):
        # film_session._display_pixels rejects transparency and feathers
        # only internal edges. Keep the whole ramp out of the sample area,
        # including the interpolation footprint at fractional zoom. The
        # looser _covers test for reusing a nearby pan would be unsafe here.
        x, y, r, t = tile.box
        left, bottom, right, top = visible
        margin = film_tile.FEATHER
        if ((not x or left >= x + margin) and (not y or bottom >= y + margin)
                and (r == size[0] or right <= r - margin)
                and (t == size[1] or top <= t - margin)):
            return (tile,)
    return tiles


def _draw():
    detail = _detail
    if not detail and _at_fit and bpy.app.is_job_running('COMPOSITE'):
        from . import film_preview
        job = film_preview._job
        if job and job.early_fit and job.key == _at_fit.key:
            detail = _at_fit
    if not detail or detail.unconfirmed or detail.invalidated():
        return
    if detail.region_folder:
        from . import jobs
        if jobs.export_running() or bpy.app.is_job_running('RENDER'):
            return
    ctx = bpy.context
    space = ctx.space_data
    image = space.image
    if (not film_display._standard_srgb(ctx.scene) or bpy.data.colorspace.working_space != 'Linear Rec.709'
            or not preview_view.detail_visible(space)
            or preview_view.viewer_size(ctx.scene, ctx.area, ctx.region) != detail.view.size
            or (ctx.scene.session_uid, ctx.window.as_pointer(), ctx.screen.session_uid,
                ctx.area.as_pointer(), ctx.region.as_pointer(), image.session_uid) != detail.view.key):
        return
    # Native card toggles, reordering and input sockets can change while
    # COMPOSITE suppresses the ordinary signature poll. Do not show an old
    # grade until the next idle tick. This guard never reads pixels.
    if detail is not _at_fit and not _matches_controls(ctx.scene, detail):
        return
    bounds = viewer_background.image_bounds(ctx.region)
    if not bounds:
        return
    u, v, right, top = bounds
    sx, sy = (right-u)/detail.size[0], (top-v)/detail.size[1]
    if min(sx, sy) < .94:
        if detail is _at_fit:
            detail.geometry = detail.demand = ()
            detail.due = 0.
        return
    # Read the actual post-draw geometry. Only the timer may enqueue work.
    center = ((ctx.region.width * .5 - u) / (right - u),
              (ctx.region.height * .5 - v) / (top - v))
    demand = (center, (ctx.region.width / sx, ctx.region.height / sy))
    if detail.geometry != demand:
        _move(detail, demand, time.monotonic())
    if detail is _at_fit or not detail.tiles:
        return
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        detail.uploading = False
        _advance_replacement(detail, (center[0]*detail.size[0], center[1]*detail.size[1]))
        visible = (-u/sx, -v/sy, (ctx.region.width-u)/sx, (ctx.region.height-v)/sy)
        tiles = _draw_tiles(detail.tiles, detail.size, visible)
        for index, tile in enumerate(tiles):
            x, y, x1, y1 = tile.box
            if tile.box == detail.pilot and any(
                    (other.parts and other.parts[0] == tile.box)
                    or (_covers(other.box, tile.box) and other.texture is not None
                        and getattr(other.texture, 'complete', True)) for other in tiles[index+1:]):
                continue  # Never double-blend the two feather margins.
            if (u + x1*sx <= 0 or v + y1*sy <= 0 or
                    u + x*sx >= ctx.region.width or v + y*sy >= ctx.region.height):
                continue
            width, height = x1-x, y1-y
            uploading = tile.texture is None
            if uploading:
                if len(tile.parts) > 1:
                    tile.texture = viewport_texture.Mosaic(tile.box, tile.pixels, tile.parts)
                else:
                    data = gpu.types.Buffer('FLOAT', len(tile.pixels), tile.pixels)
                    tile.texture = gpu.types.GPUTexture((width, height), format='RGBA16F', data=data)
                tile.pixels = None
            draw_texture_2d(tile.texture, (u + x*sx, v + y*sy), width*sx, height*sy,
                            focus=(center[0]*detail.size[0], center[1]*detail.size[1]),
                            is_scene_linear_with_rec709_srgb_target=True)
            if isinstance(tile.texture, viewport_texture.Mosaic) and not tile.texture.complete:
                detail.uploading = True
            if not detail.drawn:
                detail.first_paint = time.monotonic()
            elif uploading:
                detail.pan_paint = time.monotonic()
            detail.drawn = True
    except Exception as exc:
        clear()
        print('Photo detail display failed:', exc)
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def register():
    global _handle
    if not bpy.app.background:
        _handle = bpy.types.SpaceImageEditor.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    clear()
    if bpy.app.timers.is_registered(_reap):
        bpy.app.timers.unregister(_reap)
    for process, scratch in _retired:
        process.wait()
        _cleanup_worker(scratch)
    _retired.clear()
    if _handle is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
