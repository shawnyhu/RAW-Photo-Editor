# SPDX-License-Identifier: GPL-3.0-or-later
"""Show a transient Film detail in one Image Editor, never in an image datablock."""

from dataclasses import dataclass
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


@dataclass
class _Detail:
    key: tuple
    view: object
    signature: tuple
    size: tuple
    box: tuple
    path: Path
    started: float
    revision: int
    pixels: object = None
    texture: object = None
    drawn: bool = False


_detail = None
_handle = None


def _redraw(detail):
    for window in bpy.context.window_manager.windows:
        if window.as_pointer() == detail.view.key[1]:
            for area in window.screen.areas:
                if area.as_pointer() == detail.view.key[3]:
                    area.tag_redraw()


def clear():
    global _detail
    detail, _detail = _detail, None
    if detail:
        try:
            detail.path.unlink(missing_ok=True)
        except OSError:
            pass  # The worker also reaps stale results before its next tile.
        if detail.drawn:
            _redraw(detail)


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
    name = "detail-" + uuid4().hex
    request = dict(plan=plan, name=name, source=bpy.path.abspath(image.filepath, library=image.library), exposure=exposure,
                   levels=levels, previous=bpy.path.abspath(last.filepath, library=last.library))
    film_session.publish(session.folder / 'detail.json', request)
    session.last = time.monotonic()
    _detail = _Detail(key, view, (signature, levels, last.session_uid), size, plan['box'],
                      session.folder / (name + '.npy'), session.last, preview_guard.detail_revision)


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
    except Exception as exc:
        clear()
        print('Photo detail expired:', exc)


def load():
    # Poll the atomic worker result even during a slow full-frame composite.
    # No Blender image data or node trees are read or modified here.
    detail = _detail
    try:
        if detail and detail.revision != preview_guard.detail_revision:
            clear()
            return
        if detail and detail.pixels is None and detail.texture is None and detail.path.is_file():
            x, y, right, top = detail.box
            pixels = np.load(detail.path, allow_pickle=False)
            detail.path.unlink()
            if pixels.shape != (top-y, right-x, 4) or pixels.dtype != np.float32:
                raise ValueError('Invalid preview texture')
            detail.pixels = pixels.ravel()
            _redraw(detail)
    except Exception as exc:
        clear()
        print('Photo detail load failed:', exc)


def _draw():
    detail = _detail
    if (not detail or detail.revision != preview_guard.detail_revision
            or (detail.pixels is None and detail.texture is None)):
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
    x, y, x1, y1 = detail.box
    width, height = x1-x, y1-y
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        if detail.texture is None:
            data = gpu.types.Buffer('FLOAT', len(detail.pixels), detail.pixels)
            detail.texture = gpu.types.GPUTexture((width, height), format='RGBA16F', data=data)
            detail.pixels = None
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        draw_texture_2d(detail.texture, (u + x*sx, v + y*sy), width*sx, height*sy,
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
    if _handle is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
