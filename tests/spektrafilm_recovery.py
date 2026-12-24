# SPDX-License-Identifier: GPL-3.0-or-later
"""Recover consecutive Lite nodes with missing private groups and preserve their wiring."""
from contextlib import nullcontext
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy

installed = '--installed' in sys.argv
if installed:
    from bl_ext.user_default.raw_photo_editor import catalog, compositor, film_node, node_recovery, spektrafilm_engine
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from blender_raw import catalog, compositor, film_node, node_recovery, spektrafilm_engine


def links(tree):
    return {(edge.from_node.name, edge.from_socket.identifier, edge.to_node.name,
             edge.to_socket.identifier, edge.is_muted) for edge in tree.links}


if not installed:
    catalog.register()
    compositor.register()
    node_recovery.register()
try:
    tree = bpy.data.node_groups.new('Lite recovery', 'CompositorNodeTree')
    tree.use_fake_user = True
    tree.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    source = tree.nodes.new('CompositorNodeImage')
    with (
        patch.object(spektrafilm_engine, 'backend_error', return_value=''),
        # Linux has no native parameter table. Exercise Blender's group recovery with stock JSON.
        patch.multiple(spektrafilm_engine, default_film=lambda: 'kodak_portra_400',
                       validate_parameter=lambda *args: None)
        if sys.platform == 'linux' else nullcontext(),
    ):
        first = tree.nodes.new(film_node.FILM_TYPE)
        second = tree.nodes.new(film_node.FILM_TYPE)
    sink = tree.nodes.new('NodeGroupOutput')
    first.film = 'kodak_portra_400'
    second.film = 'kodak_portra_800'
    tree.links.new(source.outputs['Image'], first.inputs['Image'])
    tree.links.new(first.outputs['Image'], second.inputs['Image'])
    tree.links.new(second.outputs['Image'], sink.inputs['Image'])
    expected = links(tree)
    name, first_name, second_name = tree.name, first.name, second.name
    with tempfile.TemporaryDirectory(prefix='lite-recovery-') as folder:
        path = str(Path(folder) / 'missing-groups.blend')
        for node in (first, second):
            node.node_tree.user_clear()
        bpy.app.handlers.save_pre.remove(compositor._retain_legacy_groups)
        try:
            bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        finally:
            bpy.app.handlers.save_pre.append(compositor._retain_legacy_groups)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        restored = bpy.data.node_groups[name]
        assert links(restored) == expected
        for node_name in (first_name, second_name):
            assert restored.nodes[node_name].node_tree.nodes.get('Film Result')
        assert restored.nodes[first_name].node_tree != restored.nodes[second_name].node_tree
        assert restored.nodes[first_name].film == 'kodak_portra_400'
        assert restored.nodes[second_name].film == 'kodak_portra_800'
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(folder) / 'repaired.blend'))
    print('PASS missing Lite private groups, saved wire recovery and independent recipes')
finally:
    if not installed:
        node_recovery.unregister()
        compositor.unregister()
        catalog.unregister()
