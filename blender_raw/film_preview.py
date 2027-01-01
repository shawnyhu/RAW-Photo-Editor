# SPDX-License-Identifier: GPL-3.0-or-later
"""Debounced film and portrait previews from an isolated copy of the user's graph."""
from collections import defaultdict, OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time

import bpy
from bpy.app.handlers import persistent

from . import catalog, film_bake, film_reuse, film_scope, film_session, film_timing, jobs, film_node, preview_guard, retouch_node, scene_pipeline, spektrafilm_engine


@dataclass
class PreviewJob:
    key: tuple
    process: object
    worker_dir: TemporaryDirectory
    snapshot_dir: TemporaryDirectory
    signature: tuple = ()
    cancelled: bool = False
    interactive: bool = False
    draft: bool = False
    input_token: str = ''
    waiting_mask: tuple = ()
    timeout: float = 300.
    mask_source: list | None = None
    owner_scene: int = 0
    retire_at: float = 0.
    scan: film_timing.Scan | None = None
    switch_requested: bool = False
    early_fit: bool = False
    deferred: object = None
    original_hint: object = None
    # The HUD needs the scene, outer effect and actual node type even for
    # nested masks. owner_scene is reserved for cancellable direct scans.
    activity: tuple = ()

    @property
    def done(self):
        return Path(self.snapshot_dir.name) / "done.json"

    def cleanup(self):
        if self.scan:
            from . import viewport_tile
            if self.deferred:
                viewport_tile.discard_deferred(self.deferred)
            viewport_tile.finish_region(self)
        if not self.interactive:
            self.worker_dir.cleanup()
        self.snapshot_dir.cleanup()

    def cancel(self):
        if self.cancelled:
            return
        self.cancelled = True
        if self.process.poll() is None:
            self.process.kill()


_pending = OrderedDict()
_seen = {}
# Retain file identities only. The ordinary cache and buffer policy own the EXRs.
_recent_results = OrderedDict()
_mask_hints = OrderedDict()
_resized = set()
_job = None
_mask_job = None
# A second decoder holds full-size portrait buffers next to the Film renderer.
# Keep large images and custom graphs on the single-worker path.
_PARALLEL_PIXELS = 12_000_000
# The child has its own 60 s orphan timeout. Keep a margin for scheduling,
# never send keepalives, and retain only the existing serial renderer.
# Only the host knows how many uncompressed results survived cancellation
# and deduplication. Bound new cache files across scene and worker changes.
_EXCHANGE_LIMIT = 2 << 30
_exchange_bytes = 0
_WARM_SECONDS = 45.
_SWITCH_GRACE = 3.
_WARM_HEADROOM = 1 << 30
_session = None
_direct_failed = False
_edits = {}
_changes = {}
_dragging = set()
# At most one small pass for a changed look. It never satisfies the pending
# full pass, even if a slow compositor has used up the debounce interval.
_quick = set()
_DRAFT = "photo_editor_film_draft"

_WAITING_RAW = "Waiting for RAW preview"
_QUEUED = "Queued"
_DETECTING = "Detecting skin"
_DEFERRED = "Skin detection on demand"
_CACHE_SIGNATURE = 'photo_editor_film_preview_v3'
_RETOUCH_SIGNATURE = 'photo_editor_retouch_preview_v2'


def _key(node):
    identity = node.as_pointer() if node.bl_idname == retouch_node.TYPE else node.instance_uid
    return node.id_data.session_uid, identity


def _stamp_key(node):
    return _RETOUCH_SIGNATURE if node.bl_idname == retouch_node.TYPE else _CACHE_SIGNATURE


def _result_image(node):
    name = retouch_node.CACHE_NODE if node.bl_idname == retouch_node.TYPE else "Film Result"
    cached = node.node_tree.nodes.get(name) if node.node_tree else None
    return cached.image if cached else None


def _detached_scan(node):
    """An unlinked Image datablock can leave the group routed to the empty scan."""
    tree = node.node_tree
    if not tree or not tree.is_editable:
        return False
    source = tree.nodes.get("Film Input")
    output = tree.nodes.get("Film Output")
    target = output.inputs.get("Image") if output else None
    return bool(source and source.outputs.get("Image") and tree.nodes.get("Film Result") and
                target and target.links and target.links[0].from_node.name in {"Film Position", "Film Result"})


def _worker_phase(node):
    """A replacement may already be queued while the previous job is cancelling."""
    key = _key(node)
    if key in _pending:
        return 'QUEUED'
    if any(job and job.key == key and not job.cancelled for job in (_job, _mask_job)):
        return 'PROCESSING'
    return None


def _retouch_status(node):
    if node.mute:
        return 'IDLE', 'Muted'
    if not node.inputs or not film_bake.active_input_links(node.inputs[0]):
        return 'IDLE', 'Waiting for input'
    if node.selection == 'COLOR':
        return 'IDLE', 'Color Range'
    phase = _worker_phase(node)
    if phase == 'QUEUED':
        return phase, 'Queued · Skin detection'
    if phase == 'PROCESSING':
        return phase, _DETECTING
    if node.status in {_WAITING_RAW, _DEFERRED}:
        return 'IDLE', node.status
    if node.status and node.status not in {_QUEUED, _DETECTING, 'Ready'}:
        return 'ERROR', 'Error · ' + node.status
    image = _result_image(node)
    if image and node.status == 'Ready':
        return 'READY', 'Ready · ' + retouch_node.detection_summary(node, image)
    return 'IDLE', 'Waiting for skin detection'


def can_request_mask(node):
    """The brush may wait for an on-demand or already running detector."""
    return node.status == _DEFERRED or _worker_phase(node) is not None


def preview_status(node):
    """Read the current worker state without scheduling work or loading pixels."""
    if node.bl_idname == retouch_node.TYPE:
        return _retouch_status(node)
    if not node.live_preview:
        if node.mute:
            return "IDLE", "Muted"
        scan = node.node_tree.nodes.get("Film Result") if node.node_tree else None
        if scan and scan.image:
            return "IDLE", "Paused · Holding last scan"
        return "IDLE", "Preview paused"
    error = spektrafilm_engine.backend_error()
    if error:
        return "ERROR", error
    if node.mute:
        return "IDLE", "Live preview · Muted"
    if not node.inputs or not film_bake.active_input_links(node.inputs[0]):
        return "IDLE", "Live preview · Waiting for input"
    phase = _worker_phase(node)
    if phase == 'QUEUED':
        image = _result_image(node)
        if image and _DRAFT in image:
            return "QUEUED", "Live preview · Draft"
        return "QUEUED", "Live preview · Queued"
    if phase == 'PROCESSING':
        return "PROCESSING", "Live preview · Rendering"
    if node.status == "Ready":
        return ("READY", "Live preview · Ready") if _result_image(node) else ("IDLE", "Live preview · Waiting")
    if node.status == _WAITING_RAW:
        return "IDLE", "Live preview · " + _WAITING_RAW
    if node.status and node.status != "Rendering film preview":
        return "ERROR", "Live preview · Error · " + node.status
    return "IDLE", "Live preview · Waiting"


def request(node):
    """Called by node buttons/properties. Defer file and RNA writes to the timer."""
    preview_guard.invalidate_detail()
    if not bpy.app.background and node.instance_uid and node.live_preview and not spektrafilm_engine.backend_error():
        key = _key(node)
        now = time.monotonic()
        if now - _edits.get(key, -1) < .3:
            _dragging.add(key)
        _edits[key] = now
        _pending[key] = now + .35


def live_preview_changed(node):
    preview_guard.invalidate_detail()
    if not node.instance_uid:
        return
    key = _key(node)
    _dragging.discard(key)
    _quick.discard(key)
    _edits.pop(key, None)
    _changes.pop(key, None)
    _seen.pop(key, None)
    if node.live_preview and not spektrafilm_engine.backend_error():
        _pending[key] = time.monotonic()
    else:
        _pending.pop(key, None)
        _restore_draft(node)
        if _job and _job.key == key:
            _job.cancel()


def _value_fields(owner, skip):
    for prop in owner.bl_rna.properties:
        name = prop.identifier
        if prop.is_readonly or name in skip or prop.type not in {"BOOLEAN", "INT", "FLOAT", "STRING", "ENUM"}:
            continue
        yield name, getattr(prop, "is_array", False)


def _values(owner, skip=(), *, field_cache=None):
    """Capture editable settings. Only share field names and shapes within one snapshot."""
    if field_cache is None:
        fields = _value_fields(owner, skip)
    else:
        key = type(owner), frozenset(skip)
        fields = field_cache.get(key)
        if fields is None:
            fields = field_cache[key] = tuple(_value_fields(owner, skip))
    values = []
    for name, is_array in fields:
        value = getattr(owner, name)
        if is_array:
            value = tuple(value)
        elif isinstance(value, set):
            value = tuple(sorted(value))
        values.append(value)
    return tuple(values)


_DECORATION = {"name", "label", "location", "location_absolute", "width", "height", "color", "select",
               "show_options", "show_preview", "show_texture", "hide", "use_custom_color",
               "show_expanded", "warning_propagation", "photo_editor_expanded"}
_TRACKED_NODE_DATA = {p.identifier for p in bpy.types.Node.bl_rna.properties} | {
    'node_tree', 'image', 'image_user', 'color_ramp', 'mapping'}


def _signature(node, scene, parents=(), *, inputs_only=False):
    """Track the connected branch without signing a node's own cached result."""
    from . import compositor, film_node, native_preview
    node = native_preview.control(node)
    visited = set()
    missing_raw = False
    reusable = True
    owner_effect, owner_parents = scene_pipeline.instance_for_node(scene, node, 'PREVIEW')
    parents = parents or owner_parents
    state = [(sys.platform, bpy.app.version, scene.frame_current_final, scene.render.resolution_x,
              scene.render.resolution_y, scene.render.resolution_percentage, bpy.data.colorspace.working_space,
              scene.get('blenderraw_photo_id', scene.name))]

    def visit(n, path, output=None, effect=None):
        nonlocal missing_raw, reusable
        token = (effect.as_pointer() if effect else 0, n.as_pointer(), tuple(group.as_pointer() for group in path),
                 output.identifier if output else None)
        if token in visited:
            return
        visited.add(token)
        state.append((tuple(group.name for group in path), n.name, n.bl_idname, n.mute,
                      output.identifier if output else None))
        if n.id_data.animation_data:
            reusable = False
        if n.type == 'GROUP_INPUT' and path and output:
            outer = next((s for s in path[-1].inputs if s.identifier == output.identifier), None)
            if outer:
                visit_socket(outer, path[:-1], effect)
            return
        if n.type == 'GROUP_INPUT':
            if effect and output:
                if output.identifier == scene_pipeline.first_input(effect.node_group):
                    previous, socket = scene_pipeline.previous_output(scene, effect)
                    if socket:
                        state.append(('effect_input', effect.name, previous.name))
                        visit_socket(socket, (), previous)
                    else:
                        reusable = False  # The first effect can read the rendered scene.
                else:
                    value = scene_pipeline.effect_input(effect, output.identifier)
                    state.append(('effect_parameter', effect.name, output.identifier, scene_pipeline._freeze(value)))
                    if value is None or isinstance(value, bpy.types.ID):
                        reusable = False
            else:
                reusable = False
            return
        if n.mute and output:
            for link in n.internal_links:
                if link.to_socket == output:
                    visit_socket(link.from_socket, path, effect)
            return
        if n.bl_idname in film_node.FILM_TYPES:
            if n != node and not n.live_preview:
                cached = n.node_tree.nodes["Film Result"].image
                state.append(("paused", cached.get('photo_editor_decode_cache') if cached else None))
                if cached and not cached.get('photo_editor_decode_cache'):
                    reusable = False
                if not cached:
                    visit_inputs(n, path, effect)
                return
            state.append(tuple(film_node.recipe(n).items()))
        elif n.bl_idname == retouch_node.TYPE:
            # Consumers see the adjusted pixels, including the user Mask input.
            # Ignore the asynchronous status and the internal detection map.
            state.append((n.selection, n.mask_edits if n.selection != 'COLOR' else '',
                          *(getattr(n, key) for key in retouch_node.CONTROLS)))
        else:
            skip = _DECORATION
            # Assets such as masks, movie clips, textures and render layers have external
            # inputs beyond the socket graph. Only reuse scans whose dependencies we track.
            if n.bl_idname not in {compositor.READER_TYPE, compositor.DEVELOPER_TYPE} and any(
                    p.identifier not in _TRACKED_NODE_DATA and p.type in {'POINTER', 'COLLECTION'}
                    for p in n.bl_rna.properties):
                reusable = False
            if n.bl_idname == "CompositorNodeImage":
                # Blender warns when querying a dynamic enum which has no items.
                if n.image is None or n.image.type != "MULTILAYER":
                    skip = skip | {"layer"}
                if n.image is None or not n.image.is_multiview:
                    skip = skip | {"view"}
            state.append(_values(n, skip))
            # Value and RGB nodes keep their user-editable value on the output.
            for socket in n.outputs:
                if n.type in {"VALUE", "RGB"} and hasattr(socket, "default_value"):
                    state.append(_values(socket))
            image = getattr(n, "image", None)
            raw_node = n.bl_idname == 'CompositorNodeImage' and path and (
                (path[-1].bl_idname == compositor.READER_TYPE and n.name == 'Decoded Image') or
                (path[-1].bl_idname == compositor.DEVELOPER_TYPE and n.name in {'Developed RAW', 'As Shot RAW'}))
            if raw_node and image is None:
                missing_raw = True
            if image is not None:
                cache_key = image.get('photo_editor_decode_cache')
                state.append((cache_key, image.source, image.colorspace_settings.name, image.alpha_mode))
                if image.source != 'FILE' or image.is_dirty or image.use_multiview or image.type != 'IMAGE':
                    state.append(image.session_uid)
                    reusable = False
                elif image.packed_file:
                    if not cache_key:
                        # Repacking an arbitrary asset can replace its contents without changing its name.
                        reusable = False
                    state.append((image.packed_file.size, cache_key or image.packed_file.as_pointer()))
                else:
                    source = Path(os.path.normpath(bpy.path.abspath(image.filepath, library=image.library)))
                    state.append(str(source))
                    try:
                        stat = source.stat()
                        state.append((stat.st_mtime_ns, stat.st_size))
                        if raw_node and not stat.st_size:
                            missing_raw = True
                    except OSError:
                        reusable = False
                        if raw_node:
                            missing_raw = True
                if hasattr(n, "image_user"):
                    state.append(_values(n.image_user))
            ramp = getattr(n, "color_ramp", None)
            if ramp:
                state.append((_values(ramp), tuple((e.position, tuple(e.color)) for e in ramp.elements)))
            mapping = getattr(n, "mapping", None)
            if mapping:
                state.append(_values(mapping))
                if hasattr(mapping, "curves"):
                    state.append(tuple((_values(curve), tuple((tuple(p.location), p.handle_type) for p in curve.points))
                                       for curve in mapping.curves))
            child = getattr(n, "node_tree", None)
            if child:
                for end in child.nodes:
                    if end.type == "GROUP_OUTPUT" and end.is_active_output:
                        for socket in end.inputs:
                            if output is None or socket.identifier == output.identifier:
                                visit_socket(socket, (*path, n), effect)
                return
        visit_inputs(n, path, effect)

    def visit_socket(socket, path, effect):
        links = film_bake.active_input_links(socket)
        for link in links:
            output = native_preview.control_socket(link.from_socket)
            state.append((socket.identifier, output.node.name, output.identifier))
            visit(output.node, path, output, effect)
        if not links and hasattr(socket, "default_value"):
            state.append(_values(socket))

    def visit_inputs(n, path, effect):
        if n.bl_idname == 'CompositorNodeSwitch' and not film_bake.active_input_links(n.inputs['Switch']):
            visit_socket(n.inputs['On' if n.inputs['Switch'].default_value else 'Off'], path, effect)
            return
        for socket in n.inputs:
            if socket.enabled:
                visit_socket(socket, path, effect)

    if node.bl_idname == retouch_node.TYPE:
        # A single inference supplies both automatic areas. Sliders and Mask
        # operate on the result in Blender and never require new inference.
        visit_socket(node.inputs['Image'], parents, owner_effect)
    elif inputs_only:
        visit_inputs(node, parents, owner_effect)
    else:
        visit(node, parents, effect=owner_effect)
    return (sha256(repr(state).encode('utf-8')).hexdigest(), reusable), missing_raw


def busy():
    return bool(_job or _mask_job or _pending)


def interacting():
    """Delay changes of source scale while the user adjusts a live film recipe."""
    return bool(_dragging or (_job and _job.draft))


def resolution_changed(scene):
    """A settled view needs one final scan, without the slider debounce."""
    if bpy.app.background:
        return
    _resized.add(scene.session_uid)
    # Reader bindings happen on the UI timer. A live Film shouldn't wait
    # for the idle poll after the first preview or a resolution change.
    if not _job and bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
        bpy.app.timers.register(_tick, first_interval=0., persistent=True)


def _warm_fit(scene, views, size, *, painted=False, deferred_jpeg=False):
    """Check the renderer, full-frame budget and viewport before early submission."""
    from . import viewport_tile
    if (bpy.app.background or busy() or interacting() or jobs.export_running() or preview_guard.busy()
            or not _session or not _session.rendered or len(views) != 1
            or not views[0].detail_visible):
        return False
    pixels = size[0] * size[1]
    if painted:
        # A deliberate zoom already owns this warm renderer. These photos
        # cannot launch a second pan worker. Never widen the passive Fit gate.
        if (sys.platform != 'darwin' or not 24_000_000 < pixels <= 33_000_000
                or not viewport_tile.staged() or views[0].zoom * max(views[0].size) < .96 * max(size)):
            return False
    elif (not 2_000_000 <= pixels <= _PARALLEL_PIXELS or views[0].zoom >= .96
          or viewport_tile.active() or viewport_tile.staged()):
        return False
    # A first-interval timer can run after Blender has started evaluating the
    # new Reader. Only move submission forward for the bounded direct path.
    # Keep other windows, custom graphs, masks and cold starts on the timer.
    try:
        windows = bpy.context.window_manager.windows
        if (len(windows) != 1 or windows[0].scene != scene or len(scene.compositor_effects) != 6
                or _session.process.poll() is not None or time.monotonic() - _session.last > _idle_limit(_session)
                or not _session_headroom(scene, size)):
            return False
        if sys.platform == 'win32':
            # A verified JPEG can go directly from disk to the warm
            # worker. The Reader stays at Fit until the scan is ready,
            # so there is no full-size composite competing for CPU here.
            device = spektrafilm_engine.backend_info().vulkan_device
            if not device or (film_node._software_vulkan(device) and not deferred_jpeg):
                return False
    except (AttributeError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return False
    return True


def defer_native_fit(scene, film, detail, token, *, painted=False):
    """Scan an immutable full decode without dirtying the visible Fit graph."""
    global _job
    from . import adaptive_preview, raster
    jpeg = sys.platform == 'win32' and token[1].suffix.lower() in raster.JPEG_EXTENSIONS
    if not _warm_fit(scene, (detail.view,), detail.size, painted=painted, deferred_jpeg=jpeg):
        return False
    key = detail.key
    if _seen.get(key) != detail.signature[0]:
        return False
    pending = adaptive_preview.native_snapshot(scene, detail, token)
    if not pending:
        return False
    _job = _start(key, scene, film, deferred=pending)
    _job.activity = (scene.session_uid, key[0], film_node.FILM_TYPE)
    return True


def start_native_fit(scene, views):
    from . import viewport_tile
    size = (scene.render.resolution_x, scene.render.resolution_y)
    if not _warm_fit(scene, views, size):
        return
    try:
        if not viewport_tile.fit_ready(views[0]):
            return
    except (AttributeError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return
    # Reuse the only scheduler that verifies signatures, recalls prior scans
    # and owns cancellation. An already queued timer will observe this job.
    _tick()
    if _job and _job.scan and _job.owner_scene == scene.session_uid:
        _job.early_fit = True


def _session_headroom(scene, size=None):
    from . import focus_memory
    width, height = size or (scene.render.resolution_x, scene.render.resolution_y)
    pixels = width * height
    return focus_memory.available() >= max(_WARM_HEADROOM, (768 << 20) + pixels * 72)


def _likely_direct(scene):
    """A startup hint only. The actual scan still resolves every input."""
    from . import crop_node, native_effects
    cards = scene_pipeline.effects(scene)
    if len(cards) != 6 or not scene.get('blenderraw_photo_id'):
        return False
    retouch, transform, film = (native_effects.effect_node(card) for card in cards[2:5])
    return bool(retouch and retouch.bl_idname == retouch_node.TYPE and transform
                and transform.bl_idname == crop_node.TYPE and film and film.bl_idname == film_node.FILM_TYPE
                and film_bake.identity_card(retouch) and film_bake.identity_card(transform))


def _prewarm(scene):
    """Hint device setup only. Do not submit a frame or bind an image."""
    if bpy.app.background or _session or _job or jobs.export_running() or preview_guard.busy():
        return
    try:
        if (not scene or scene.animation_data or bpy.app.is_job_running('RENDER')
                or not any(w.scene == scene and w.workspace.get('blender_raw_workspace')
                           for w in bpy.context.window_manager.windows)
                or not _session_headroom(scene) or spektrafilm_engine.backend_error()):
            return
        (warm_session(direct=_likely_direct(scene)).folder / 'prepare-detail').touch()
    except (AttributeError, KeyError, RuntimeError, OSError, ValueError, ReferenceError):
        pass  # The ordinary scan can initialize its own session on demand.


def prepare_reader(photo):
    """Overlap renderer startup with the selected photo's first decode."""
    if bpy.app.background or _session or _job or jobs.export_running() or preview_guard.busy():
        return
    try:
        scene = photo.scene
        if not scene or photo.image:
            return
        from . import native_effects
        for effect in scene_pipeline.effects(scene):
            node = native_effects.effect_node(effect)
            if node and node.bl_idname == film_node.FILM_TYPE and not node.mute and node.live_preview:
                _prewarm(scene)
                return
    except (AttributeError, RuntimeError, OSError, ValueError, ReferenceError):
        # The ordinary scan will initialize its own session on demand.
        return


def _large_look(scene, node):
    """Only insert a quick look on a large, unzoomed direct photo input."""
    pixels = scene.render.resolution_x * scene.render.resolution_y
    if bpy.app.background or pixels < 2_000_000 or jobs.export_running():
        return False
    # Recreating a warm hardware renderer can cost more than finishing the
    # original scan. On Metal and hardware Vulkan keep it for the next recipe.
    # Continuous slider movement still gets drafts via the normal debounce.
    software = film_node._software_vulkan(spektrafilm_engine.backend_info().vulkan_device)
    if not software and (_job is not None or pixels <= _PARALLEL_PIXELS):
        return False
    from . import focus_memory, preview_view, viewport_tile
    # The disposable draft has the original canvas in Blender. On large
    # pictures don't compete with a full scan for the last available RAM.
    if pixels > _PARALLEL_PIXELS and focus_memory.available() < (768 << 20) + pixels * 72:
        return False
    views = preview_view.capture_views(scene)
    return (len(views) == 1 and views[0].detail_visible and views[0].zoom < .96
            and bool(viewport_tile.direct_input(scene, node)))


def viewer_status(scene):
    """Describe the currently visible pass without probing a device in draw."""
    if not (_pending or _job):
        return ''
    from . import native_effects
    for effect in scene.compositor_effects:
        node = native_effects.effect_node(effect)
        if (node and node.bl_idname == film_node.FILM_TYPE and node.live_preview
                and not node.mute and _worker_phase(node)):
            scan = _result_image(node)
            if scan and _DRAFT in scan:
                return 'Film draft · Refining'
            return 'Updating Film' if scan else 'Applying Film'
    return ''


def _active_nodes():
    from . import film_node
    found = {}
    for window in bpy.context.window_manager.windows:
        scene = window.scene
        for _effect, node, parents in scene_pipeline.node_instances(scene):
            automatic = node.bl_idname == retouch_node.TYPE and node.selection != 'COLOR'
            if (automatic or node.bl_idname in film_node.FILM_TYPES) and not node.id_data.library:
                found.setdefault(_key(node), (scene, node, parents))
    return found


def _clear_result(node):
    cached = _settled_image(_result_image(node))
    if node.bl_idname == retouch_node.TYPE:
        retouch_node.bind_preview(node, None, None)
    else:
        _replace_film(node, None)
    if cached is not None and cached.get("photo_editor_decode_cache") and not cached.users and not cached.library:
        preview_guard.discard(cached)


def discard_scan(node):
    key = _key(node)
    _mask_hints.pop(key, None)
    for entry in list(_recent_results):
        if entry[0] == key:
            del _recent_results[entry]
    for job in (_job, _mask_job):
        if job and job.key == key:
            job.cancel()
    _seen.pop(key, None)
    _pending.pop(key, None)
    _quick.discard(key)
    if _result_image(node) or node.bl_idname == retouch_node.TYPE:
        _clear_result(node)
    stamp_key = _stamp_key(node)
    if stamp_key in node:
        del node[stamp_key]
    if node.status:
        node.status = ''


def _animated_exposures(tree, films):
    animation = tree.animation_data
    if not animation:
        return set()
    targets = {node.path_from_id(prop): node for node in films for prop in ('exposure', 'print_exposure')}
    affected = {targets[c.data_path] for c in animation.drivers if c.data_path in targets}
    actions = {(animation.action, animation.action_slot_handle)}
    if animation.action_tweak_storage:
        actions.add((animation.action_tweak_storage, animation.action_slot_handle_tweak_storage))
    strips = [strip for track in animation.nla_tracks for strip in track.strips]
    while strips:
        strip = strips.pop()
        if strip.action:
            actions.add((strip.action, strip.action_slot_handle))
        strips.extend(strip.strips)
    for action, slot in actions:
        if not action:
            continue
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    if bag.slot_handle != slot:
                        continue
                    for curve in bag.fcurves:
                        if curve.data_path not in targets:
                            continue
                        if (curve.modifiers or any(p.co.y for p in curve.sampled_points)
                                or any(p.co.y or p.handle_left.y or p.handle_right.y for p in curve.keyframe_points)):
                            affected.add(targets[curve.data_path])
    return affected


@persistent
def migrate_exposure_caches(*_args):
    """Discard scans baked with the old Film/Print Exposure controls, including their consumers."""
    from . import film_bake, film_node, native_preview
    trees = [tree for tree in bpy.data.node_groups if tree.bl_idname == 'CompositorNodeTree']
    film_by_tree = {tree: [n for n in tree.nodes if n.bl_idname in film_node.FILM_TYPES] for tree in trees}
    film_nodes = [node for group in film_by_tree.values() for node in group]
    legacy = {node for node in film_nodes
              if node.bl_idname == film_node.FILM_TYPE and film_node.has_legacy_exposure(node)}
    for tree, films in film_by_tree.items():
        lite = [node for node in films if node.bl_idname == film_node.FILM_TYPE]
        if lite:
            legacy.update(_animated_exposures(tree, lite))
    if not legacy:
        return

    parents = defaultdict(list)
    for tree in trees:
        for group in tree.nodes:
            if group.bl_idname == 'CompositorNodeGroup' and group.node_tree and not native_preview.is_proxy(group):
                parents[group.node_tree].append(group)

    def instance_paths(tree):
        if tree not in parents:
            yield ()
        for group in parents.get(tree, ()):
            for path in instance_paths(group.id_data):
                yield (*path, group)

    # A group can have several instances but only one cached image on its film node.
    consumers = defaultdict(set)
    for node in film_nodes:
        for path in instance_paths(node.id_data):
            for source, _ in film_bake.upstream(node.inputs, path):
                if source.bl_idname in film_node.FILM_TYPES:
                    consumers[source].add(node)
    affected = set(legacy)
    pending = list(legacy)
    while pending:
        downstream = consumers[pending.pop()] - affected
        affected.update(downstream)
        pending.extend(downstream)

    for node in affected:
        if node in legacy:
            film_node.reset_legacy_exposure(node)
        cached = node.node_tree.nodes.get('Film Result') if node.node_tree else None
        if cached and cached.image and cached.image.get('spektrafilm_neutral_exposure'):
            # Old actions/linked originals may remain in the project after a new scan.
            continue
        discard_scan(node)


def _settled_image(image):
    """Resolve a draft's saved scan without binding it or reading its pixels."""
    if not image or _DRAFT not in image:
        return image
    previous = bpy.data.images.get(image[_DRAFT]) if image[_DRAFT] else None
    if previous and str(previous.session_uid) == image.get(_DRAFT + "_uid"):
        return previous


def _replace_film(node, image):
    # Assigning an unloaded Image to the compositor synchronously reads it.
    # Never route a replacement through the previous full-resolution scan.
    current = _result_image(node)
    film_node.apply_result(node, image)
    if current and current != image and _DRAFT in current and not current.users:
        preview_guard.discard(current)


def _restore_draft(node):
    draft = _result_image(node)
    if draft and _DRAFT in draft:
        _replace_film(node, _settled_image(draft))


@persistent
def _restore_drafts(*_args):
    # Save the last settled scan, including when another worker takes a copy
    # while the user is dragging. A draft never acquires a cache key or stamp.
    if not any(_DRAFT in image for image in bpy.data.images):
        return
    for tree in bpy.data.node_groups:
        if tree.is_editable and tree.bl_idname == 'CompositorNodeTree':
            for node in tree.nodes:
                if node.bl_idname in film_node.FILM_TYPES:
                    _restore_draft(node)
    # Deleting the owning node can leave its unsaved draft unreferenced.
    for image in tuple(bpy.data.images):
        if not image.users and not image.library and _DRAFT in image:
            preview_guard.discard(image)


def _show_draft(node, job, size):
    previous = _settled_image(_result_image(node))
    image = bpy.data.images.load(str(Path(job.snapshot_dir.name) / 'result.exr'), check_existing=False)
    try:
        if image.colorspace_settings.name != 'Linear Rec.709':
            image.colorspace_settings.name = 'Linear Rec.709'
        if image.alpha_mode != 'PREMUL':
            image.alpha_mode = 'PREMUL'
        image[_DRAFT] = previous.name if previous else ''
        image[_DRAFT + "_uid"] = str(previous.session_uid) if previous else ''
        # Restore the input domain for crop, translation and downstream masks.
        if tuple(image.size) != tuple(size):
            image.scale(*size)
        _replace_film(node, image)
    except Exception:
        preview_guard.discard(image)
        raise


class _LiveWorker:
    def __init__(self, *, direct_only=False):
        self.direct_only = direct_only
        request = dict(mode='film_session')
        if direct_only:
            request['direct_only'] = True
        self.process, self.scratch = jobs._start(request, blender=not direct_only)
        self.folder = Path(self.scratch.name)
        self.captured = None
        self.rendered = False
        self.heavy = False
        self.last = time.monotonic()

    def close(self):
        jobs.release_worker(self.process, self.scratch.cleanup)


def _input_key(scene, node):
    if scene.animation_data or node.id_data.animation_data:
        return ''
    direct = film_bake.direct_raw_image(scene, node)
    if direct:
        # The source is reread with the current Developer EV on every scan.
        # While the slider moves, allow the latest draft from this same image.
        image, _ = direct
        return f"raw:{image.session_uid}:{image.get('photo_editor_decode_cache')}:{scene.frame_current_final}"
    (token, reusable), missing = _signature(node, scene, inputs_only=True)
    return token if reusable and not missing else ''


def _snapshot(scene, node, folder):
    # Write only the preview scene and its dependencies. A timer must not
    # invoke Save As, its save handlers or the project's Zstd compression.
    snapshot = str(folder.resolve() / "preview.blend")
    bpy.data.libraries.write(snapshot, {scene}, path_remap="ABSOLUTE", compress=False)
    return dict(package=__package__, snapshot=snapshot, scene=scene.name, tree=node.id_data.name, node=node.name)


def _idle_limit(session):
    # A snapshot can own an entire upstream scene. Don't prolong that lifetime.
    return 25. if session.heavy else _WARM_SECONDS


def warm_session(*, direct=None):
    """Prefer standalone Python for EXRs. Only an actual snapshot requires Blender.

    A display tile (direct=None) can share either existing worker. Never evict
    an initialized Blender renderer just because an input became direct.
    """
    global _session, _direct_failed
    if _session and (_session.process.poll() is not None or time.monotonic() - _session.last > _idle_limit(_session)
                     or (direct is False and _session.direct_only is True)):
        _session.close()
        _session = None
    if _session is None and direct and not _direct_failed:
        try:
            _session = _LiveWorker(direct_only=True)
        except (OSError, RuntimeError):
            _direct_failed = True
    if _session is None:
        _session = _LiveWorker()
    return _session


def _release_idle(active, now):
    """An idle renderer can bridge brief gaps in the active photo stack."""
    if _session.process.poll() is not None or (jobs.export_running() and not _pending):
        return True
    from . import focus_memory, viewport_tile
    elapsed = now - _session.last
    if elapsed > _idle_limit(_session):
        return True
    if viewport_tile.awaiting_first():
        return False
    if not _pending and focus_memory.available() < _WARM_HEADROOM:
        return True
    if not any(node.bl_idname == film_node.FILM_TYPE and node.live_preview and not node.mute
               for _, node, _ in active.values()):
        return elapsed > _SWITCH_GRACE or _session.heavy
    return False


def _render_timeout(scene, draft, size=None):
    # On software Vulkan a 24 MP settled frame can outlive the old fixed
    # five-minute watchdog. Keep drafts bounded and cancellation immediate.
    width, height = size or (scene.render.resolution_x, scene.render.resolution_y)
    pixels = width * height
    return 300. if draft else min(1200., max(300., pixels / 24_000))


def _exchange_budget():
    if catalog.library(bpy.context).pack_cache_images:
        return 0
    from . import adaptive_preview
    reserved = getattr(adaptive_preview._worker, 'reader_budget', 0)
    return max(0, _EXCHANGE_LIMIT - _exchange_bytes - reserved)


def _interactive(key, scene, node, scratch, direct, token, draft, *, deferred=None):
    folder = Path(scratch.name)
    warm_session(direct=bool(direct))
    recipe = {**film_node.recipe(node), 'frame': scene.frame_current + scene.frame_subframe}
    request = dict(folder=str(folder), recipe=recipe, draft=draft, input_token=token)
    if direct:
        request.update(source=str(direct[0]), exposure=direct[1])
    elif token != _session.captured or not (_session.folder / 'input.exr').is_file():
        request.update(_snapshot(scene, node, folder))
        if _mask_hints:
            request['mask_hints'] = {digest: (source, path) for digest, source, path in _mask_hints.values()}
    if not draft:
        from . import levels_node
        request['verify_cache'] = str(catalog.cache_dir())
        request['levels_scope'] = any(scene_pipeline.node_instances(scene, levels_node.TYPE))
        photo = catalog.lookup_photo(scene, scene.get('blenderraw_photo_id'))
        if deferred or (photo and photo.image and photo.image.get('photo_editor_preview_limit') == 0):
            request['native_scan'] = deferred.uid if deferred else photo.uid
            request['exchange_budget'] = _exchange_budget()
    scan = None
    if direct and 'native_scan' in request:
        device = 'metal' if sys.platform == 'darwin' else 'vulkan'
        if sys.platform == 'win32' and film_node._software_vulkan(spektrafilm_engine.backend_info().vulkan_device):
            device = 'software'
        size = deferred.size if deferred else (scene.render.resolution_x, scene.render.resolution_y)
        scan = film_timing.Scan.begin(device, recipe, size, time.monotonic())
    film_session.publish(_session.folder / 'next.json', request)
    if (not direct or scene.render.resolution_x * scene.render.resolution_y > _PARALLEL_PIXELS
            or (deferred and deferred.size[0] * deferred.size[1] > _PARALLEL_PIXELS)):
        _session.heavy = True
    _session.last = time.monotonic()
    job = PreviewJob(key, _session.process, _session.scratch, scratch, _seen[key],
                     interactive=True, draft=draft, input_token=token,
                     timeout=_render_timeout(scene, draft, deferred.size if deferred else None),
                     owner_scene=scene.session_uid if scan else 0, scan=scan, deferred=deferred)
    if (sys.platform in {'darwin', 'win32'} and direct and not draft and not deferred
            and not scan and photo and not bpy.app.background):
        # The Film job is already published. An optional disk read must
        # never unwind its scratch folder or affect the current scan.
        from . import adaptive_preview
        adaptive_preview.offer_original(job, scene, node, photo)
    return job


def _start(key, scene, node, *, draft=False, deferred=None):
    from . import film_bake, film_node
    scratch = TemporaryDirectory(prefix="BlenderPhotoEditor-film-")
    folder = Path(scratch.name)
    try:
        result = str(folder / "result.exr")
        if deferred:
            direct = (deferred.path, deferred.exposure)
            return _interactive(key, scene, node, scratch, direct, 'native:' + deferred.path.stem, False,
                                deferred=deferred)
        direct = film_bake.direct_raw_input(scene, node, folder)
        if node.bl_idname in film_node.FILM_TYPES and not bpy.app.background:
            if not direct:
                from . import viewport_tile
                direct = viewport_tile.direct_input(scene, node)
            token = _input_key(scene, node)
            if token:
                return _interactive(key, scene, node, scratch, direct, token, draft)
        if draft:
            scratch.cleanup()
            return None
        if direct:
            source, exposure = direct
            if node.bl_idname == retouch_node.TYPE:
                req = dict(mode="retouch_raw_preview", source=str(source), exposure=exposure, output=result)
            else:
                recipe = {**film_node.recipe(node), 'frame': scene.frame_current + scene.frame_subframe}
                req = dict(mode="film_raw_preview", source=str(source), exposure=exposure, recipe=recipe, output=result)
        else:
            req = dict(mode="film_preview", output=result, **_snapshot(scene, node, folder))
        req['verify_cache'] = str(catalog.cache_dir())
        source_id = film_bake.mask_source(scene, node) if req['mode'] == 'retouch_raw_preview' else None
        process, worker_dir = jobs._start(req, blender=direct is None)
        return PreviewJob(key, process, worker_dir, scratch, _seen[key], mask_source=source_id)
    except Exception:
        scratch.cleanup()
        raise


def _verified_result(job):
    if job.process.returncode:
        raise RuntimeError(jobs._worker_error(job.worker_dir))
    result = Path(job.snapshot_dir.name) / "result.exr"
    proof = json.loads(result.with_suffix('.verified').read_text(encoding='utf-8'))
    key = proof['key']
    if (not isinstance(key, str) or len(key) != 64 or any(c not in '0123456789abcdef' for c in key)
            or film_session.file_stamp(result) != proof['stamp']):
        raise ValueError('Film or mask result changed after verification')
    return result, proof, key


def _finish(job, node):
    global _exchange_bytes
    result, proof, key = _verified_result(job)
    dest = catalog.cache_dir() / (key + ".exr")
    try:
        intact = proof['existing'] is not None and film_session.file_stamp(dest) == proof['existing']
    except FileNotFoundError:
        intact = False
    if not intact:
        result.replace(dest)
        if (proof.get('receipt') or {}).get('uncompressed_rgb'):
            _exchange_bytes += proof['stamp'][2]
    image = _bind_result(node, key, dest)
    if proof.get('receipt') and job.interactive and not job.draft:
        film_reuse.remember(proof['receipt'], dest)
    if proof.get('scope'):
        film_scope.receive(image, dest, result.with_suffix('.rgb'), proof['scope'])
    return image


def _bind_result(node, key, dest):
    mask = node.bl_idname == retouch_node.TYPE
    previous = _settled_image(_result_image(node))
    image = catalog._cached_image(dict(key=key, output=str(dest)), bound=previous,
                                  role='mask' if mask else 'film')
    if mask:
        retouch_node.configure_image(image, dest)
        from . import retouch_maps
        retouch_node.bind_preview(node, image, retouch_maps.preview(image, node.mask_edits))
    else:
        if not image.get('spektrafilm_neutral_exposure'):
            image['spektrafilm_neutral_exposure'] = True
        _replace_film(node, image)
    if previous and previous != image and previous.get("photo_editor_decode_cache") and not previous.users and not previous.library:
        preview_guard.discard(previous)
    node.status = "Ready"
    return image


def _remember(key, signature, image):
    digest = image['photo_editor_decode_cache']
    try:
        stat = (catalog.cache_dir() / (digest + '.exr')).stat()
    except OSError:
        return
    entry = (key, signature)
    _recent_results[entry] = (digest, stat.st_size, stat.st_mtime_ns)
    _recent_results.move_to_end(entry)
    while len(_recent_results) > 32:
        _recent_results.popitem(last=False)


def _recall(node, key, signature):
    # Only results with dependencies tracked by _signature are eligible. Never
    # substitute a slider draft, a similar recipe, or an externally changed file.
    entry = (key, signature[0])
    if not signature[1] or entry not in _recent_results:
        return False
    digest, size, modified = _recent_results.pop(entry)
    try:
        dest = catalog.cache_dir() / (digest + '.exr')
        stat = dest.stat()
        if (stat.st_size, stat.st_mtime_ns) != (size, modified):
            return False
        image = _bind_result(node, digest, dest)
    except (OSError, RuntimeError, ValueError):
        return False
    node[_stamp_key(node)] = signature[0] + ':' + digest
    _remember(key, signature[0], image)
    return True


def _complete(job, active):
    if job.cancelled:
        return
    record = {}
    scan_reader = None
    if job.interactive:
        _session.last = time.monotonic()
        if job.done.is_file():
            record = json.loads(job.done.read_text(encoding='utf-8'))
        else:
            record = dict(error=jobs._worker_error(job.worker_dir))
        _session.captured = record.get('captured')
    if job.key not in active or job.key not in _seen:
        return
    scene, node, _ = active[job.key]
    if job.draft:
        # An older film stock is visibly wrong after a rapid selection.
        # Leave the latest request queued, even when its draft is late.
        if ('error' not in record and job.key in _pending and job.signature == _seen[job.key]
                and _input_key(scene, node) == job.input_token):
            _show_draft(node, job, record['size'])
    elif job.signature == _seen.get(job.key):
        # A duplicate notification, or editing A -> B -> A while the device
        # is still processing A, can queue the identical full scan again.
        # Keep the retry queued until the worker and file both pass verification.
        pending = job.key in _pending
        if pending and (not job.interactive or 'error' in record or not job.signature[1]
                        or scene.animation_data or not job.input_token
                        or _input_key(scene, node) != job.input_token):
            return
        if job.deferred:
            from . import adaptive_preview
            # This scan belongs to the next Reader. Never promote an error
            # or a stale scan to the visible Fit, or retry it at Fit size.
            if pending or 'error' in record or tuple(record.get('size', ())) != job.deferred.size:
                return
            _verified_result(job)
            signature = adaptive_preview.publish_native(job, scene, node)
            if not signature:
                return
            if sys.platform in {'darwin', 'win32'}:
                photo = adaptive_preview._visible()
                if photo and photo.scene == scene:
                    scan_reader = photo.image
            job.signature = signature
            job.deferred = None
            # If publication fails, the next tick must see an unrendered
            # full-size input. Recheck the proof after the Reader swap.
            _seen.pop(job.key, None)
            image = _finish(job, node)
            _seen[job.key] = signature
        else:
            if 'error' in record:
                raise RuntimeError(record['error'])
            image = _finish(job, node)
        if job.interactive:
            _session.rendered = True
            if job.scan and job.signature[1]:
                from . import viewport_tile
                viewport_tile.finish_region(job, scene, image)
                job.scan.finished(record.get('size', ()), record.get('scan_seconds'))
        if pending:
            _pending.pop(job.key, None)
            _quick.discard(job.key)
            _dragging.discard(job.key)
        stamp_key = _stamp_key(node)
        if job.signature[1]:
            node[stamp_key] = job.signature[0] + ':' + image['photo_editor_decode_cache']
            if not scene.animation_data:
                _remember(job.key, job.signature[0], image)
                if job.mask_source and job.mask_source == film_bake.mask_source(scene, node):
                    digest = image['photo_editor_decode_cache']
                    _mask_hints[job.key] = (digest, job.mask_source, image.filepath)
                    _mask_hints.move_to_end(job.key)
                    while len(_mask_hints) > 4:
                        _mask_hints.popitem(last=False)
        elif stamp_key in node:
            del node[stamp_key]
        if scan_reader and not scan_reader.has_data and job.signature[1]:
            from . import scan_preview
            scan_preview.begin(scene, node, scan_reader, image)


def _optional_mask(node):
    """A zero-strength automatic node may still supply another node's mask."""
    return (node.bl_idname == retouch_node.TYPE and not retouch_node.enabled(node)
            and not node.mask_edits and 'Skin Mask' in node.outputs and not node.outputs['Skin Mask'].is_linked)


def _defer_mask(scene, node, parents):
    """A pristine, inactive photo card has no need for a detector until first use."""
    from . import native_effects, native_preview, retouch_editor
    if (bpy.app.background or parents or not scene.get('blenderraw_photo_id') or scene.animation_data
            or node.selection != 'AUTO' or not _optional_mask(node) or retouch_editor.editing(node)):
        return False
    root = node.id_data
    active = scene.compositor_effects.active
    if ((active and active.node_group == root) or root.get(native_effects.KIND_TAG) != retouch_node.TYPE
            or not node.get(native_effects.PRIMARY_NODE_TAG) or not native_preview.simple(node)
            or root.animation_data or not node.node_tree or node.node_tree.animation_data
            or any(area.type == 'NODE_EDITOR' and area.spaces.active.edit_tree == root
                   for window in bpy.context.window_manager.windows if window.screen for area in window.screen.areas)):
        return False
    try:
        return film_bake.identity_card(node)
    except (AttributeError, KeyError, RuntimeError, ValueError):
        return False  # A modified group keeps the ordinary preview path.


def _parallel_pair(active, now):
    """Only overlap independent reads of the same immutable Developer EXR."""
    if (bpy.app.background or len(_pending) != 2 or _dragging or jobs.export_running()
            or any(due > now for due in _pending.values())):
        return
    film_key, mask_key = _pending
    if active[film_key][1].bl_idname == retouch_node.TYPE:
        film_key, mask_key = mask_key, film_key
    scene, film, parents = active[film_key]
    owner, mask, nested = active[mask_key]
    if (scene != owner or parents or nested or film.bl_idname != film_node.FILM_TYPE
            or not _optional_mask(mask) or scene.render.resolution_x * scene.render.resolution_y > _PARALLEL_PIXELS):
        return
    # The same checks as the direct preview also verify the actual bypass
    # links inside Retouch and Transform, animation and the Image socket.
    from . import viewport_tile
    direct = viewport_tile.direct_input(scene, film)
    if direct and all(_seen[key][1] for key in (film_key, mask_key)):
        return film_key, mask_key


def _launch(key, active, draft=False):
    scene, node, parents = active[key]
    _dragging.discard(key)
    _quick.discard(key)
    if not draft:
        del _pending[key]
    try:
        node.status = _DETECTING if node.bl_idname == retouch_node.TYPE else "Rendering film preview"
        tree_uid = parents[0].id_data.session_uid if parents else key[0]
        activity = scene.session_uid, tree_uid, node.bl_idname
        job = _start(key, scene, node, draft=True) if draft else _start(key, scene, node)
        if job:
            job.activity = activity
        return job
    except Exception as exc:
        _restore_draft(node)
        node.status = str(exc) or "Preview failed"


def _launch_mask(scan, active, now):
    """Leave the request on the serial queue until the first detail arrives."""
    from . import viewport_tile
    key, signature, deferred = scan.waiting_mask
    if (scan.cancelled or jobs.export_running() or _dragging or len(_pending) != 1
            or key not in _pending or _pending[key] > now or _seen.get(key) != signature
            or _seen.get(scan.key) != scan.signature):
        scan.waiting_mask = ()
        return
    if viewport_tile.awaiting_first():
        scan.waiting_mask = (key, signature, True)
        return
    scan.waiting_mask = ()
    if deferred and not viewport_tile.active():
        return  # A failed or abandoned tile falls back to the serial queue.
    scene, mask, _ = active[key]
    uid = scene.get('blenderraw_photo_id')
    if _optional_mask(mask) and not (uid and jobs.developing(uid)):
        return _launch(key, active)


def switching_to(scene):
    """Let an obsolete direct scan yield before or after the native call."""
    job = _job
    if (not job or not job.owner_scene or job.owner_scene == scene.session_uid or job.retire_at
            or not job.interactive or job.draft or job.cancelled or bpy.app.background
            or jobs.export_running() or not _session or job.process is not _session.process):
        return
    windows = bpy.context.window_manager.windows
    if len(windows) != 1 or windows[0].scene.session_uid != job.owner_scene:
        return
    try:
        if job.done.is_file():
            return
        work = job.done.parent
        if not film_session.claim_native(work) and not film_session.discard_output(work):
            # The device may finish between the key event and the next tick.
            # Do not delay cancellation if it is still rendering then.
            job.switch_requested = True
            return
    except OSError:
        return
    # The worker may be reading a large strip, writing an EXR or hashing it.
    # Give it a short acknowledgement window without blocking the UI.
    job.retire_at = time.monotonic() + .65


def _poll_job(job, active, now):
    global _direct_failed
    if not job:
        return
    if job.switch_requested:
        job.switch_requested = False
        if (not job.retire_at and not job.cancelled and job.key not in _seen
                and not jobs.export_running() and not job.done.is_file()):
            try:
                if film_session.discard_output(job.done.parent):
                    job.retire_at = now + .65
            except OSError:
                pass  # Fall through to immediate cancellation.
    if job.retire_at:
        if job.process.poll() is None:
            if job.cancelled:
                return job
            if not job.done.is_file():
                if now >= job.retire_at or jobs.export_running():
                    job.cancel()
                return job
            _session.captured = None
            _session.last = now
        # A -> B -> A can restore the same key before the worker replies.
        # Never bind this result, even if the recipe looks identical again.
        if not job.deferred and job.key in active and _seen.get(job.key) == job.signature:
            _pending.setdefault(job.key, now)
        job.cleanup()
        return
    if not job.cancelled:
        # Coalesce edits while retaining a warm worker. A deleted, muted or
        # paused node still stops its child immediately.
        if job.key not in _seen and job.interactive and job.done.is_file():
            # Publication won the race with a switch. The worker is idle.
            # Forget its unconsumed snapshot, never bind the old image.
            _session.captured = None
            _session.last = now
            job.cleanup()
            return
        if job.deferred and (jobs.export_running() or job.deferred.deselected()):
            if not job.done.is_file():
                job.cancel()
            else:
                _session.captured = None
                _session.last = now
                job.cleanup()
                return
        elif job.key not in _seen or (not job.interactive and (
                job.signature != _seen.get(job.key) or job.key in _pending)):
            job.cancel()
        elif (job.deferred and (job.signature != _seen.get(job.key) or job.deferred.invalidated())
              and now - _session.last <= job.timeout and not job.done.is_file()):
            # Same photo, different edit. Skip the obsolete scan or its
            # output when possible, retaining the warm hardware renderer.
            try:
                skipped = (film_session.claim_native(job.done.parent)
                           or film_session.discard_output(job.done.parent))
            except OSError:
                skipped = False
            if job.scan and job.scan.key[0] == 'software':
                # A software device call can take tens of seconds.
                # Keep the warm session only if the worker can skip
                # the obsolete frame before or after the device call.
                if skipped:
                    job.retire_at = now + .65
                elif not job.done.is_file():
                    job.cancel()
        elif (job.interactive and not job.draft and job.key in _quick
              and job.signature != _seen[job.key] and not job.done.is_file()):
            # The isolated renderer cannot accept another recipe until the
            # native call finishes. Retire only the superseded preview.
            from . import viewport_tile
            viewport_tile.clear()
            job.cancel()
        elif (job.interactive and now - _session.last > job.timeout
              and job.process.poll() is None and not job.done.is_file()):
            job.process.kill()
    # A done file can race with cancellation. Do not hand a new request
    # to a worker that has been killed but has not finished exiting.
    if job.process.poll() is None and (job.cancelled or not (job.interactive and job.done.is_file())):
        return job
    if job.deferred and not job.cancelled and job.done.is_file():
        # Retain a completed frame across a pan/zoom gesture. Revalidate
        # it on the first idle tick, without interrupting navigation.
        from . import adaptive_preview
        if adaptive_preview._modal():
            return job
        # A completed large scan can wait through the same brief Fit
        # interval as an in-flight one. Never hold up a competing request.
        if (job.key in active and not _pending and not _mask_job and not jobs.export_running()
                and job.signature == _seen.get(job.key) and job.process.poll() is None):
            from . import viewport_tile
            if viewport_tile.hold_completed_fit(job, active[job.key][0]):
                return job
    try:
        # Python may start but fail to import its native dependencies. Fall
        # back to Blender for this and future scans, including a first launch.
        # Never retry an explicit render error, timeout or cancelled recipe.
        failed_direct = (job.interactive and not job.cancelled and not job.done.is_file()
                         and getattr(_session, 'direct_only', False) is True and now - _session.last <= job.timeout)
        if failed_direct:
            _direct_failed = True
        if (not job.deferred and job.interactive and not job.cancelled and not job.draft and not job.done.is_file()
                and (failed_direct or getattr(_session, 'rendered', False) is True) and now - _session.last <= job.timeout
                and job.key in active and job.key not in _pending and job.signature == _seen.get(job.key)
                and job.signature[1] and not jobs.export_running()):
            if _session_headroom(active[job.key][0]):
                _pending[job.key] = now
                return
        _complete(job, active)
    except Exception as exc:
        if job.deferred:
            # Keep the existing Fit status. The ordinary bind can retry
            # from the decode on disk without speculative submission.
            print('Photo deferred Film unavailable:', exc)
        elif job.key in active:
            node = active[job.key][1]
            _restore_draft(node)
            node.status = str(exc) or "Preview failed"
    finally:
        job.cleanup()


def _tick():
    global _job, _mask_job, _session
    if preview_guard.busy():
        return .09
    active = _active_nodes()
    resized = _resized.copy()
    _resized.clear()
    now = time.monotonic()
    redraw = False
    if _seen.keys() - active.keys():
        _restore_drafts()
    for key in _seen.keys() - active.keys():
        del _seen[key]
    for key in (_edits.keys() | _changes.keys()) - active.keys():
        _edits.pop(key, None)
        _changes.pop(key, None)
        _dragging.discard(key)
    for key in _pending.keys() - active.keys():
        del _pending[key]
    for key, (scene, node, parents) in active.items():
        portrait = node.bl_idname == retouch_node.TYPE
        cached = _result_image(node)
        if not portrait and not cached and _detached_scan(node):
            film_node.invalidate(node)
            redraw = True
        if not cached and node.status == "Ready":
            # Undo or deleting an image can detach a result without changing its inputs.
            node.status = ""
            _seen.pop(key, None)
            redraw = True
        if not portrait and (error := spektrafilm_engine.backend_error()):
            _pending.pop(key, None)
            _seen.pop(key, None)
            if node.status != error:
                node.status = error
                redraw = True
            continue
        images = [cached]
        if portrait and cached and node.mask_edits:
            images.append(retouch_node.edited_image(node))
        if cached and any(not item or (not item.has_data and not item.packed_file and
                           not Path(bpy.path.abspath(item.filepath, library=item.library)).is_file())
                          for item in images):
            _clear_result(node)
            cached = None
            _seen.pop(key, None)
            node.status = ''
            redraw = True
        if not portrait and not node.live_preview:
            _restore_draft(node)
            _seen.pop(key, None)
            _pending.pop(key, None)
            continue
        if node.mute or not node.inputs or not film_bake.active_input_links(node.inputs[0]):
            _seen.pop(key, None)
            if cached:
                _clear_result(node)
            if node.status:
                node.status = ""
                redraw = True
            _pending.pop(key, None)
            continue
        try:
            signature, missing_raw = _signature(node, scene, parents)
        except ValueError as exc:
            _restore_draft(node)
            if portrait and cached:
                _clear_result(node)
            error = str(exc) or 'Preview failed'
            if node.status != error:
                node.status = error
                redraw = True
            _pending.pop(key, None)
            _seen.pop(key, None)
            continue
        if missing_raw:
            _restore_draft(node)
            if portrait and cached:
                _clear_result(node)
            _seen.pop(key, None)
            _pending.pop(key, None)
            if node.status != _WAITING_RAW:
                # The Reader can start while Blender is still compositing the
                # previous scene. Retry the startup hint once on its idle tick.
                if (not portrait and not parents and not _session and not _job
                        and node.bl_idname == film_node.FILM_TYPE and not bpy.app.background
                        and jobs.developing(scene.get('blenderraw_photo_id'))):
                    _prewarm(scene)
                node.status = _WAITING_RAW
                redraw = True
            continue
        if portrait and not cached and node.status in {'', _DEFERRED}:
            _seen.pop(key, None)
            if node.status == _DEFERRED:
                # A restored card can still have a queued notification for an
                # older input. First use always starts with the current signature.
                _pending.pop(key, None)
        changed = signature != _seen.get(key)
        if changed or key in _pending:
            # Loading a graph can queue the same request as an edit. Check the actual inputs
            # and bound result before launching a worker for either kind of notification.
            stamp = signature[0] + ':' + str(cached.get('photo_editor_decode_cache')) if cached else None
            if ((signature[1] and stamp and node.get(_stamp_key(node)) == stamp and catalog.ensure_cache_pixels(cached))
                    or (changed and not scene.animation_data and _recall(node, key, signature))):
                _pending.pop(key, None)
                node.status = 'Ready'
                redraw = True
            else:
                # Holding the last scan is fine for film, but a stale portrait
                # mask would retouch unrelated pixels after a crop or photo swap.
                if portrait and cached:
                    _clear_result(node)
                if portrait and _defer_mask(scene, node, parents):
                    _pending.pop(key, None)
                    _seen.pop(key, None)
                    if node.status != _DEFERRED:
                        node.status = _DEFERRED
                        redraw = True
                    continue
                scaled = scene.session_uid in resized
                if changed:
                    _quick.discard(key)
                    if (not portrait and not scaled and not parents and signature[1]
                            and (key in _seen or not cached) and _large_look(scene, node)):
                        _quick.add(key)
                if changed and (key in _seen or key not in _pending):
                    _pending[key] = now if scaled or node.status == _DEFERRED else now + 0.35
                    if portrait:
                        node.status = _QUEUED
                    elif key in _seen and not scaled:
                        # Native controls (notably the upstream Developer EV)
                        # do not notify Film directly. Observe successive edits.
                        if now - _changes.get(key, -1) < .35:
                            _dragging.add(key)
                        _changes[key] = now
                # Already-decoded images and newly inserted Film cards skip the
                # Reader warm-up. Use the existing debounce interval, only on
                # a real cache miss in the selected static photo.
                if (changed and not portrait and not parents and signature[1]
                        and key not in _quick and _pending.get(key, now) > now
                        and scene.get('blenderraw_photo_id')):
                    _prewarm(scene)
            _seen[key] = signature
            redraw |= changed

    _dragging.intersection_update(_pending)
    _quick.intersection_update(_pending)
    previous_job, previous_mask = _job, _mask_job
    if (_mask_job and jobs.export_running() and not _mask_job.cancelled
            and _mask_job.process.poll() is None):
        _mask_job.cancel()
        _seen.pop(_mask_job.key, None)
    _job = _poll_job(_job, active, now)
    _mask_job = _poll_job(_mask_job, active, now)
    if not _job and _mask_job:
        # Film may finish or pause first. Preserve the valid mask in flight
        # for the brush, without admitting any other concurrent work.
        _job, _mask_job = _mask_job, None
    if _session and not (_job and _job.interactive) and _release_idle(active, now):
        _session.close()
        _session = None
    if _job is None and not bpy.app.is_job_running("RENDER"):
        for key, due in list(_pending.items()):
            scene, node, _ = active[key]
            quick = key in _quick
            draft = quick or due > now
            if draft and not quick and (key not in _dragging or due - now < .08):
                continue
            uid = scene.get("blenderraw_photo_id")
            if uid and jobs.developing(uid):
                continue
            if jobs.export_running() and _optional_mask(node):
                continue
            redraw = True
            pair = None if draft else _parallel_pair(active, now)
            if pair:
                _job = _launch(pair[0], active)
                if _job and _job.interactive:
                    _job.waiting_mask = (pair[1], _seen[pair[1]], False)
            else:
                _job = _launch(key, active, draft)
            break
    if _job and _job.waiting_mask:
        _mask_job = _launch_mask(_job, active, now)
    if redraw or _job is not previous_job or _mask_job is not previous_mask:
        jobs.redraw()
    if _job or _pending:
        return .07 if _session else .15
    return .22 if _session else (.45 if active else 1.0)


@persistent
def _stop(*_args):
    global _job, _mask_job, _session
    _edits.clear()
    _changes.clear()
    _dragging.clear()
    _quick.clear()
    _pending.clear()
    _seen.clear()
    _recent_results.clear()
    _mask_hints.clear()
    film_scope.clear()
    film_reuse.clear()
    _resized.clear()
    for job in (_job, _mask_job):
        if job:
            jobs.release_worker(job.process, job.cleanup, signalled=job.cancelled)
            job.cancelled = True
    _job = _mask_job = None
    if _session:
        _session.close()
        _session = None
    if hasattr(bpy.data, 'images'):
        _restore_drafts()


@persistent
def _before_history_change(*_args):
    film_scope.clear()
    film_reuse.clear()
    _mask_hints.clear()
    # Never attach an in-flight mask or scan to a restored graph. Ordinary
    # undo while idle can retain the warm renderer and file-only cache index.
    if _job or _mask_job:
        _stop()
    else:
        _restore_drafts()


def register():
    bpy.app.handlers.load_post.append(migrate_exposure_caches)
    bpy.app.handlers.blend_import_post.append(migrate_exposure_caches)
    if hasattr(bpy.data, 'node_groups'):
        migrate_exposure_caches()
    else:
        # An add-on enabled inside an open file receives restricted bpy.data during registration.
        bpy.app.timers.register(migrate_exposure_caches, first_interval=0.0)
    if not bpy.app.background:
        bpy.app.handlers.save_pre.insert(0, _restore_drafts)
        bpy.app.handlers.load_pre.append(_stop)
        for handlers in (bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
            handlers.append(_before_history_change)
        bpy.app.timers.register(_tick, first_interval=0.5, persistent=True)


def unregister():
    for handlers in (bpy.app.handlers.load_post, bpy.app.handlers.blend_import_post):
        if migrate_exposure_caches in handlers:
            handlers.remove(migrate_exposure_caches)
    if bpy.app.timers.is_registered(migrate_exposure_caches):
        bpy.app.timers.unregister(migrate_exposure_caches)
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _stop in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_stop)
    for handlers in (bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        if _before_history_change in handlers:
            handlers.remove(_before_history_change)
    if _restore_drafts in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(_restore_drafts)
    _stop()
