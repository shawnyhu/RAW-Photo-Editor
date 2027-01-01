# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep a verified Film scan independent of redundant upstream Scene Effects.

Blender 5.3 runs each enabled scene effect even when the next card has a
cached result. Only the two temporary, native evaluation groups can be
muted. The editable nodes, their image bindings and both scene flags stay
intact. A new dependency must wake the groups before the next evaluation.
"""
from threading import current_thread, main_thread

import bpy
from bpy.app.handlers import persistent

from . import native_preview


_active = None
_changing = False
_STALE = (AttributeError, IndexError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError)


def _scene():
    windows = bpy.context.window_manager.windows
    return windows[0].scene if len(windows) == 1 else None


def _visible(scene):
    from . import jobs
    if not native_preview.enabled() or jobs.export_running() or _scene() != scene:
        return False
    window = bpy.context.window_manager.windows[0]
    if not window.screen:
        return False
    # The photo workspace itself contains a node editor. Only editing a
    # live effect tree needs the original graph (like native_preview.maintain).
    editing = {a.spaces.active.edit_tree for a in window.screen.areas if a.type == 'NODE_EDITOR'}
    return not any(e.node_group in editing for e in scene.compositor_effects)


def _binding(scene):
    from . import catalog, film_bake, native_effects, preview_guard, scene_pipeline, viewport_tile
    if not scene or not _visible(scene) or scene.library or len(scene.compositor_effects) != 6:
        return
    effects = tuple(scene.compositor_effects)
    if any(not e.enable_for_preview or not e.enable_for_render or not e.node_group
           or e.node_group.users != 1 or not e.node_group.is_editable for e in effects):
        return
    stack = viewport_tile._stack(scene)
    if not stack or not film_bake._native_stack(scene):
        return
    film, reader, exposure, _ = stack
    tree = film.node_tree
    if not film_bake.positioned_result(film):
        return
    nodes = tree.nodes
    scan = nodes['Film Result'].image
    if (not scan or scan == reader or not scan.has_data or scan.is_dirty
            or catalog._preview_header(reader) != tuple(scan.size)
            or not film_bake._linked(scene_pipeline.output_socket(tree), nodes['Film Position'].outputs['Image'])):
        return
    proxies = []
    for effect in effects[:2]:
        card = native_effects.effect_node(effect)
        proxy = native_preview.output(card)
        if proxy == card:
            return
        proxies.append(proxy)
    if (proxies[0].node_tree.nodes['Decoded Image'].image != reader
            or proxies[1].node_tree.nodes['As Shot RAW'].image != reader):
        return
    # No RNA object survives the call. In particular, undo may restore a
    # different copy of a group with the same session identifier.
    stamp = (scene.session_uid, viewport_tile._controls(scene), preview_guard.detail_revision,
             reader.session_uid, scan.session_uid, exposure, tuple(p.as_pointer() for p in proxies))
    return stamp, proxies, film, reader, scan


def begin(scene, film, reader, scan):
    """Called only for a successfully published, centered, full-size scan."""
    global _active, _changing
    if _changing or current_thread() is not main_thread():
        return False
    restore()
    _changing = True
    try:
        binding = _binding(scene)
        if not binding or binding[2:] != (film, reader, scan):
            return False
        stamp, proxies = binding[:2]
        if any(p.mute or native_preview._SKIP in p for p in proxies):
            return False
        try:
            for proxy in proxies:
                proxy[native_preview._SKIP] = True
                proxy.mute = True
            if all(p.mute and native_preview.is_proxy(p) for p in proxies):
                _active = stamp
                return True
        finally:
            if _active is None:
                for proxy in proxies:
                    native_preview.wake(proxy)
    except _STALE:
        pass
    finally:
        _changing = False
    return False


@persistent
def restore(*_args, force=False):
    global _active, _changing
    if (not force and _active is None) or _changing or current_thread() is not main_thread():
        return
    _changing = True
    try:
        from . import native_effects
        for tree in bpy.data.node_groups:
            if tree.is_editable and not tree.library and tree.get(native_effects.UID_TAG):
                for proxy in tree.nodes:
                    native_preview.wake(proxy)
        _active = None
    finally:
        _changing = False


@persistent
def reset(*_args):
    # Undo, redo, recovery and library loads can bring marked copies back
    # even after a different graph has already retired the live session.
    restore(force=True)


@persistent
def validate(*_args):
    if _active is None or _changing or current_thread() is not main_thread():
        return
    try:
        binding = _binding(_scene())
        if (binding and binding[0] == _active
                and all(p.mute and p.get(native_preview._SKIP) for p in binding[1])):
            return
    except _STALE:
        pass
    restore()


_handlers = (('depsgraph_update_pre', validate), ('undo_post', reset), ('redo_post', reset),
             ('load_post', reset), ('render_init', restore), ('save_pre', restore))


def register():
    for name, handler in _handlers:
        getattr(bpy.app.handlers, name).append(handler)


def unregister():
    for name, handler in _handlers:
        getattr(bpy.app.handlers, name).remove(handler)
    restore()
