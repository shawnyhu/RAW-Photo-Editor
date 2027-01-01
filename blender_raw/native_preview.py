# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep Blender 5.3's compositor worker out of Python Node.poll.

The control card still owns its group and all its RNA. An ordinary Blender
group with the exact same data and inputs evaluates it. Only that output is
connected, so the scheduler prunes the Python node. Never copy the processor
or bake an image. Restore the ordinary graph before saving or editing it.
"""
import sys
from threading import current_thread, main_thread

import bpy


_TAG = 'photo_editor_native_preview'
_NAME = '.Photo Preview'
_SKIP = 'photo_editor_scan_bypass'
_changing = False
_saving = False


def enabled():
    # Both supported builds of 5.3 can enter Python on the compositor
    # worker while the UI is updating Blender's context (upstream 9d682848).
    return (sys.platform in {'darwin', 'win32'} and not bpy.app.background
            and bpy.app.version[:2] == (5, 3))


def _card(proxy):
    if getattr(proxy, 'bl_idname', None) != 'CompositorNodeGroup' or not proxy.get(_TAG):
        return
    tree = proxy.id_data
    from . import native_effects as effects
    if proxy[_TAG] != tree.get(effects.UID_TAG):
        return
    return next((n for n in tree.nodes if n.get(effects.PRIMARY_NODE_TAG)
                 and n.bl_idname == tree.get(effects.KIND_TAG)), None)


def wake(proxy):
    """Clear only an extension-owned bypass, even if a link changed."""
    if proxy.get(_TAG) and proxy.get(_SKIP):
        proxy.mute = False
        del proxy[_SKIP]


def shares_control(node):
    """Keep ownership intact even in the instant a link or mute flag changes."""
    card = _card(node)
    return bool(card and card.node_tree and card.node_tree == node.node_tree)


def _source(socket):
    if socket and len(socket.links) == 1:
        link = socket.links[0]
        if link.is_valid and not link.is_muted:
            return link.from_socket


def _matches(card, proxy=None):
    """Accept exactly the input and output layout created by native_effects."""
    from . import compositor, crop_node, film_node, levels_node, native_effects as effects, retouch_node
    tree, child = card.id_data, getattr(card, 'node_tree', None)
    if (not child or len(tree.nodes) != (4 if proxy else 3)
            or tree.animation_data or child.animation_data or card.mute
            or not card.get(effects.PRIMARY_NODE_TAG) or card.bl_idname != tree.get(effects.KIND_TAG)
            or card.bl_idname not in {compositor.READER_TYPE, compositor.DEVELOPER_TYPE,
                                      retouch_node.TYPE, crop_node.TYPE, film_node.FILM_TYPE, levels_node.TYPE}):
        return False
    source = next((n for n in tree.nodes if n.type == 'GROUP_INPUT'), None)
    end = next((n for n in tree.nodes if n.type == 'GROUP_OUTPUT' and n.is_active_output), None)
    outputs = ['Image', 'Skin Mask'] if card.bl_idname == retouch_node.TYPE else ['Image']
    if (not source or not end or end.mute or source.mute
            or [s.name for s in card.outputs] != outputs
            or _source(end.inputs.get('Image')) != (proxy or card).outputs.get('Image')):
        return False
    if proxy and (proxy.node_tree != child or any(s.is_linked for s in card.outputs)):
        return False
    if proxy and proxy.mute and not (proxy.get(_SKIP) and card.bl_idname in
                                     (compositor.READER_TYPE, compositor.DEVELOPER_TYPE)):
        return False
    inputs = [] if card.bl_idname == compositor.READER_TYPE else ['Image']
    if card.bl_idname == compositor.DEVELOPER_TYPE:
        inputs.append('Exposure')
    if card.bl_idname == retouch_node.TYPE:
        inputs.append('Mask')
    if [s.name for s in card.inputs] != inputs:
        return False
    for socket in card.inputs:
        if socket.name == 'Mask':
            if socket.is_linked or socket.default_value != 1. or (proxy and (
                    proxy.inputs['Mask'].is_linked or proxy.inputs['Mask'].default_value != socket.default_value)):
                return False
        else:
            upstream = source.outputs.get(socket.name)
            if (not upstream or _source(socket) != upstream
                    or (proxy and _source(proxy.inputs.get(socket.name)) != upstream)):
                return False
    return len(tree.links) == 1 + (1 + bool(proxy)) * sum(n != 'Mask' for n in inputs)


def control(node):
    card = _card(node)
    return card if card and _matches(card, node) else node


def control_socket(socket):
    if not socket:
        return socket
    card = control(socket.node)
    return socket if card == socket.node else card.outputs[socket.name]


def is_proxy(node):
    return control(node) != node


def output(node):
    if node and len(node.id_data.nodes) == 4:
        proxy = node.id_data.nodes.get(_NAME)
        if proxy and control(proxy) == node:
            return proxy
    return node


def simple(node):
    return len(node.id_data.nodes) == 3 or output(node) != node


def private(node):
    return node.node_tree.users == 1 or (node.node_tree.users == 2 and output(node) != node)


def attach(node, *, created=False):
    """Install only on an unshared static card. Can also be tested headlessly."""
    from . import native_effects
    tree = node.id_data
    if (_saving or not tree.is_editable or tree.library or not tree.get(native_effects.UID_TAG)
            or tree.nodes.get(_NAME) or not _matches(node)
            or not node.node_tree.is_editable or node.node_tree.library):
        return False
    # Newly initialized custom groups in 5.3 can report two users even
    # though only one ID refers to them. Resolve actual owners once here.
    child = node.node_tree
    if (not created and (tree.user_of_id(child) != 1
                         or (child.users != 1 and bpy.data.user_map(subset={child}).get(child) != {tree}))):
        return False
    target = node.outputs['Image'].links[0].to_socket
    previous = tree.nodes.active
    proxy = tree.nodes.new('CompositorNodeGroup')
    try:
        proxy.name = _NAME
        proxy[_TAG] = tree[native_effects.UID_TAG]
        proxy.node_tree = node.node_tree
        proxy.location = (node.location.x, node.location.y - 350)
        proxy.hide = True
        proxy.select = False
        for socket in node.inputs:
            if socket.is_linked:
                tree.links.new(_source(socket), proxy.inputs[socket.name])
            else:
                proxy.inputs[socket.name].default_value = socket.default_value
        tree.links.new(proxy.outputs['Image'], target)
        if not _matches(node, proxy):
            raise ValueError('Changed compositor interface')
    except (AttributeError, IndexError, KeyError, RuntimeError, TypeError, ValueError):
        tree.nodes.remove(proxy)
        tree.links.new(node.outputs['Image'], target)
        return False
    finally:
        tree.nodes.active = previous
    return True


def restore_tree(tree):
    """Return the output to its control. Do not overwrite hand-edited links."""
    from . import native_effects
    if not tree.is_editable or tree.library or not tree.get(native_effects.UID_TAG):
        return
    for proxy in tuple(tree.nodes):
        wake(proxy)
        card = _card(proxy)
        if not card:
            continue
        links = [link for socket in proxy.outputs for link in socket.links]
        if links and (len(links) != 1 or links[0].to_node.type != 'GROUP_OUTPUT'
                      or links[0].from_socket.name != 'Image' or 'Image' not in card.outputs):
            continue
        if links:
            target, muted = links[0].to_socket, links[0].is_muted
            link = tree.links.new(card.outputs['Image'], target)
            if muted:
                link.is_muted = True
        if tree.nodes.active == proxy:
            tree.nodes.active = card
        tree.nodes.remove(proxy)


def restore_all(*_):
    global _changing
    if _changing:
        return
    from . import native_effects
    _changing = True
    try:
        for tree in bpy.data.node_groups:
            if tree.get(native_effects.KIND_TAG):
                restore_tree(tree)
    finally:
        _changing = False


def before_save():
    global _saving
    if enabled():
        _saving = True
        restore_all()


def after_save():
    global _saving
    _saving = False


def prepare(scene, effect):
    from . import compositor, native_effects
    if (_changing or not enabled() or not scene.get(compositor.STUDIO_TAG)
            or not scene.get(compositor.PHOTO_TAG) or scene.library):
        return
    node = native_effects.effect_node(effect)
    if node and node.id_data.users == 1:
        attach(node, created=True)


def maintain():
    """Inspect visible photo roots only, on the main thread while idle."""
    global _changing
    if _changing or _saving or current_thread() is not main_thread() or not enabled():
        return
    from . import compositor, native_effects
    windows = bpy.context.window_manager.windows
    editing = {a.spaces.active.edit_tree for w in windows if w.screen for a in w.screen.areas
               if a.type == 'NODE_EDITOR'}
    _changing = True
    try:
        for window in windows:
            scene = window.scene
            if not scene.get(compositor.STUDIO_TAG) or not scene.get(compositor.PHOTO_TAG) or scene.library:
                continue
            for effect in scene.compositor_effects:
                node = native_effects.effect_node(effect)
                if not node:
                    continue
                tree = node.id_data
                proxy = tree.nodes.get(_NAME)
                if tree in editing or tree.users != 1 or (proxy and not is_proxy(proxy)):
                    if proxy:
                        restore_tree(tree)
                elif not proxy:
                    attach(node)
    finally:
        _changing = False
