# SPDX-License-Identifier: GPL-3.0-or-later
"""Show a transient Film detail in one Image Editor, never in an image datablock."""

from dataclasses import dataclass, field
from pathlib import Path
import time
from uuid import uuid4

import bpy
import gpu
from gpu_extras.presets import draw_texture_2d
import numpy as np

from . import (compositor, crop_node, film_bake, film_display, film_node, film_session,
               film_tile, levels_node, native_effects, preview_guard, retouch_node, scene_pipeline,
               viewer_background)


def _linked(socket, source):
    links = film_bake.active_input_links(socket) if socket else ()
    return len(links) == 1 and links[0].from_socket == source


def _identity(node):
    """Verify the actual image path, including the private group's bypass."""
    tree = node.node_tree
    end = scene_pipeline.output_socket(tree)
    source = tree.nodes.get('Source')
    if not end or not source or source.type != 'GROUP_INPUT':
        return False
    if node.bl_idname == retouch_node.TYPE:
        switch = tree.nodes.get('Retouch')
        if (not switch or switch.bl_idname != 'CompositorNodeSwitch' or switch.mute
                or switch.inputs['Switch'].is_linked or switch.inputs['Switch'].default_value
                or not _linked(end, switch.outputs[0])):
            return False
        end = switch.inputs['Off']
    return _linked(end, source.outputs['Image'])


def _stack(scene):
    if (scene.animation_data or scene.render.resolution_percentage != 100
            or not film_display._standard_srgb(scene)):
        return
    nodes = []
    for effect in scene_pipeline.effects(scene):
        root = effect.node_group
        node = native_effects.effect_node(effect)
        if (not node or node.mute or not getattr(node, 'node_tree', None)
                or root.animation_data or node.node_tree.animation_data or len(root.nodes) != 3
                or not _linked(scene_pipeline.output_socket(root), node.outputs.get('Image'))):
            return
        if nodes:
            source = next((n for n in root.nodes if n.type == 'GROUP_INPUT'), None)
            if not source or not _linked(node.inputs.get('Image'), source.outputs.get('Image')):
                return
        nodes.append(node)
    levels = None
    if nodes and nodes[-1].bl_idname == levels_node.TYPE:
        levels = nodes.pop()
        if levels.node_tree.get(levels_node.VERSION_TAG) != levels_node.GRAPH_VERSION:
            return
    if (len(nodes) < 3 or nodes[0].bl_idname != compositor.READER_TYPE
            or nodes[1].bl_idname != compositor.DEVELOPER_TYPE or nodes[-1].bl_idname != film_node.FILM_TYPE
            or not nodes[-1].live_preview or [n.bl_idname for n in nodes[2:-1]] not in (
                [], [retouch_node.TYPE], [crop_node.TYPE], [retouch_node.TYPE, crop_node.TYPE])
            or not all(_identity(n) for n in nodes[2:-1])):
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
            if path.is_file() and tuple(image.size) == (scene.render.resolution_x, scene.render.resolution_y):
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
    drawn: bool = False


_detail = None
_handle = None
_retired = []


def _redraw(detail):
    for window in bpy.context.window_manager.windows:
        if window.as_pointer() == detail.view.key[1]:
            for area in window.screen.areas:
                if area.as_pointer() == detail.view.key[3]:
                    area.tag_redraw()


def active():
    return _detail is not None


def awaiting_first():
    return _detail is not None and not _detail.tiles


def _reap():
    for worker in tuple(_retired):
        process, scratch = worker
        if process.poll() is not None:
            scratch.cleanup()
            _retired.remove(worker)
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
    global _detail
    detail, _detail = _detail, None
    if not detail:
        return
    if detail.worker:
        _retire(detail.worker)
    if detail.pending:
        try:
            detail.pending.path.unlink(missing_ok=True)
        except OSError:
            pass  # The shared worker reaps abandoned first tiles too.
    if detail.drawn:
        _redraw(detail)


def _send(detail, plan, folder):
    name = "detail-" + uuid4().hex
    film_session.publish(folder / 'detail.json', dict(detail.inputs, plan=plan, name=name))
    detail.pending = _Tile(tuple(plan['box']), folder / (name + '.npy'))


def _covers(box, target):
    # Let a small pan use the feathered margin. At the actual image edge
    # the entire footprint is usable and plan() will clamp both rectangles.
    x, y, right, top = box
    l, b, r, t = target
    margin = film_tile.FEATHER
    return x <= l + margin and y <= b + margin and right >= r - margin and top >= t - margin


def _pan(detail, now):
    """Coalesce motion to the most recent visible rectangle, one request at a time."""
    if not detail.demand or detail.pending or now < detail.due or _retired:
        return
    from . import jobs
    if jobs.export_running():
        return
    center, span = detail.demand
    detail.demand = ()
    plan = film_tile.plan(detail.recipe, detail.size, center, span)
    if not plan:
        return
    for index in range(len(detail.tiles) - 1, -1, -1):
        if _covers(detail.tiles[index].box, plan['box']):
            detail.tiles.append(detail.tiles.pop(index))
            return
    # The first detail uses the existing Film worker. Only start a second,
    # Python-only worker after an actual pan, when the first worker may be
    # in a long native full-frame scan. Bound its additional GPU footprint.
    x, y, r, t = plan['padded']
    if (r - x) * (t - y) > 3_000_000 or detail.size[0] * detail.size[1] > 24_000_000:
        return
    if detail.worker and detail.worker[0].poll() is not None:
        detail.worker[1].cleanup()
        detail.worker = None
    if not detail.worker:
        detail.worker = jobs._start(dict(mode='film_session'))
    _send(detail, plan, Path(detail.worker[1].name))


def _request(scene, views):
    global _detail
    from . import film_preview
    stack = _stack(scene)
    if not stack:
        return
    film, image, exposure, levels = stack
    last = film_preview._result_image(film)
    if (not last or film.status != 'Ready' or not last.get('photo_editor_decode_cache')
            or last.packed_file or film_preview.busy()):
        return
    size = tuple(image.size)
    view = max(views, key=lambda v: v.zoom * max(v.size))
    scale = view.zoom * max(view.size) / max(size)
    if (scale < .96 or max(view.size) >= max(size) or view.size != tuple(last.size)
            or size != (scene.render.resolution_x, scene.render.resolution_y)):
        return
    recipe = dict(film_node.recipe(film), frame=scene.frame_current_final)
    plan = film_tile.plan(recipe, size, view.center, (view.width / scale, view.height / scale))
    if not plan:
        return
    signature, missing = film_preview._signature(film, scene)
    key = film_preview._key(film)
    if missing or not signature[1] or (key, signature[0]) in film_preview._recent_results:
        return
    session = film_preview.warm_session()
    inputs = dict(source=bpy.path.abspath(image.filepath, library=image.library), exposure=exposure,
                  levels=levels, previous=bpy.path.abspath(last.filepath, library=last.library))
    session.last = time.monotonic()
    detail = _Detail(key, view, (signature, levels, last.session_uid), size, recipe,
                     inputs, session.last, preview_guard.detail_revision)
    _send(detail, plan, session.folder)
    _detail = detail


def request(scene, views):
    clear()
    try:
        _request(scene, views)
    except Exception as exc:
        # A custom group, a missing file or a failed optional worker must
        # never prevent the normal Reader swap and whole-image evaluation.
        print('Photo detail unavailable:', exc)


def _current(scene):
    from . import film_preview
    stack = _stack(scene)
    if not stack:
        return False
    film, image, _, levels = stack
    last = film_preview._result_image(film)
    signature, missing = film_preview._signature(film, scene)
    return (not missing and last and film_preview._key(film) == _detail.key
            and (signature, levels, last.session_uid) == _detail.signature
            and tuple(image.size) == _detail.size)


def poll(scene, views):
    detail = _detail
    if not detail:
        return
    try:
        view = next((v for v in views if v.key == detail.view.key), None)
        if (detail.revision != preview_guard.detail_revision
                or not view or view.size != detail.view.size or view.zoom * max(view.size) < .95 * max(detail.size)
                or time.monotonic() - detail.started > 300 or not _current(scene)):
            clear()
        else:
            load()
            if _detail is detail:
                _pan(detail, time.monotonic())
    except Exception as exc:
        clear()
        print('Photo detail expired:', exc)


def load():
    # Poll the atomic worker result even during a slow full-frame composite.
    # No Blender image data or node trees are read or modified here.
    detail = _detail
    try:
        from . import jobs
        if detail and (detail.revision != preview_guard.detail_revision or jobs.export_running()):
            clear()
            return
        if not detail or not detail.pending:
            return
        tile = detail.pending
        if not tile.path.is_file():
            return
        x, y, right, top = tile.box
        pixels = np.load(tile.path, allow_pickle=False)
        tile.path.unlink()
        if pixels.shape != (top-y, right-x, 4) or pixels.dtype != np.float32:
            raise ValueError('Invalid preview texture')
        tile.pixels = pixels.ravel()
        detail.tiles.append(tile)
        detail.pending = None
        while len(detail.tiles) > _MAX_TILES or sum(t.area for t in detail.tiles) > _MAX_PIXELS:
            detail.tiles.pop(0)
        _redraw(detail)
    except Exception as exc:
        clear()
        print('Photo detail load failed:', exc)


def _draw():
    detail = _detail
    if not detail or detail.revision != preview_guard.detail_revision:
        return
    ctx = bpy.context
    space = ctx.space_data
    image = space.image
    if (not film_display._standard_srgb(ctx.scene) or not image or image.type != 'COMPOSITING' or space.mode != 'VIEW' or space.show_repeat
            or space.display_channels not in {'COLOR', 'COLOR_ALPHA'} or tuple(image.size) != detail.view.size
            or (ctx.scene.session_uid, ctx.window.as_pointer(), ctx.screen.session_uid,
                ctx.area.as_pointer(), ctx.region.as_pointer(), image.session_uid) != detail.view.key):
        return
    bounds = viewer_background.image_bounds(ctx.region)
    if not bounds:
        return
    u, v, right, top = bounds
    sx, sy = (right-u)/detail.size[0], (top-v)/detail.size[1]
    if min(sx, sy) < .94:
        return
    # Read the actual post-draw geometry. Only the timer may enqueue work.
    center = ((ctx.region.width * .5 - u) / (right - u),
              (ctx.region.height * .5 - v) / (top - v))
    demand = (center, (ctx.region.width / sx, ctx.region.height / sy))
    if detail.geometry != demand:
        detail.geometry = detail.demand = demand
        detail.due = time.monotonic() + .065
    if not detail.tiles:
        return
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        for tile in detail.tiles:
            x, y, x1, y1 = tile.box
            if (u + x1*sx <= 0 or v + y1*sy <= 0 or
                    u + x*sx >= ctx.region.width or v + y*sy >= ctx.region.height):
                continue
            width, height = x1-x, y1-y
            if tile.texture is None:
                data = gpu.types.Buffer('FLOAT', len(tile.pixels), tile.pixels)
                tile.texture = gpu.types.GPUTexture((width, height), format='RGBA16F', data=data)
                tile.pixels = None
            draw_texture_2d(tile.texture, (u + x*sx, v + y*sy), width*sx, height*sy,
                            is_scene_linear_with_rec709_srgb_target=True)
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
        scratch.cleanup()
    _retired.clear()
    if _handle is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
