# SPDX-License-Identifier: GPL-3.0-or-later
"""Real Viewer control for Blender 5.3's Python context warning, without RPE.

blender --factory-startup --offline-mode --enable-event-simulate \
    --python-exit-code 1 --python tests/context_control.py -- /tmp/custom.ok
Repeat with a fresh marker and --native after it. The only graph difference is
the type of each pass-through group. Capture stderr separately from the marker.
A pass means the Viewer completed, not that no context warnings were logged.
"""
from _thread import get_ident
from collections import Counter
import json
from pathlib import Path
import sys
from time import monotonic
import traceback

import bpy

args = sys.argv[sys.argv.index('--') + 1:]
assert args[1:] in ([], ['--native'])
marker = Path(args[0])
assert not marker.exists() and not bpy.app.background
assert '--factory-startup' in sys.argv
assert not any('raw_photo_editor' in name for name in sys.modules)
assert not bpy.app.handlers.composite_pre
main = get_ident()
counts = Counter()
node_type = 'CompositorNodeGroup' if '--native' in args else 'ContextProbeGroup'


class ContextProbeGroup(bpy.types.CompositorNodeCustomGroup):
    bl_idname = 'ContextProbeGroup'
    bl_label = 'Context Probe'

    @classmethod
    def poll(cls, tree):
        counts['main_polls' if get_ident() == main else 'worker_polls'] += 1
        return tree.bl_idname == 'CompositorNodeTree'


def group(name):
    tree = bpy.data.node_groups.new(name, 'CompositorNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        tree.interface.new_socket(name='Image', in_out=direction, socket_type='NodeSocketColor')
    source = tree.nodes.new('NodeGroupInput')
    target = tree.nodes.new('NodeGroupOutput')
    return tree, source.outputs[0], target.inputs[0]


def draw(self, context):
    # Model repeated RNA callbacks while the native panel is being drawn.
    for _ in range(128):
        assert context.scene.context_probe == 42
    counts['header_draws'] += 1


def completed(*_):
    counts['completed'] += 1


def test():
    window = bpy.context.window_manager.windows[0]
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='ESC', value=value)
    yield
    scene = window.scene
    scene.render.compositor_device = 'CPU'
    scene.render.resolution_x, scene.render.resolution_y = 640, 384
    scene.render.resolution_percentage = 100
    scene.render.use_compositing = True
    bpy.utils.register_class(ContextProbeGroup)
    inner, source, target = group('Pass-through')
    inner.links.new(source, target)
    tree, _, output = group('Control')
    image = tree.nodes.new('CompositorNodeImage')
    image.image = bpy.data.images.new('Chart', 640, 384)
    image.image.generated_type = 'COLOR_GRID'
    source = image.outputs['Image']
    for _ in range(128):
        node = tree.nodes.new(node_type)
        node.node_tree = inner
        tree.links.new(source, node.inputs[0])
        source = node.outputs[0]
    tree.links.new(source, output)
    scratch = bpy.data.node_groups.new('Viewer initialization', 'CompositorNodeTree')
    scratch.nodes.new('CompositorNodeViewer')
    viewer = scene.viewer_image
    area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
    area.type = 'IMAGE_EDITOR'
    area.ui_type = 'RENDER_VIEWER'
    bpy.types.Scene.context_probe = bpy.props.IntProperty(get=lambda self: 42)
    bpy.types.IMAGE_HT_header.append(draw)
    bpy.app.handlers.composite_post.append(completed)
    effect = scene.compositor_effects.new('Control')
    effect.node_group = tree
    area.spaces.active.render_stage = 'COMPOSITOR'
    area.spaces.active.render_display_compositor = 'ACTIVE_VIEWER'
    print('CONTEXT_PROBE 5.4 scene viewer', viewer, area.ui_type, flush=True)
    deadline = monotonic() + 60
    for turn in range(36):
        before = counts['completed']
        scene.compositor_effects.active = effect
        area.tag_redraw()
        while counts['completed'] <= before or bpy.app.is_job_running('COMPOSITE'):
            assert monotonic() < deadline, (turn, counts)
            yield
        assert viewer.has_data and tuple(viewer.size) == (640, 384)
        if turn == 0:
            print('CONTEXT_CONTROL first', node_type, dict(counts), flush=True)
    assert bool(counts['worker_polls']) == (node_type == 'ContextProbeGroup'), counts
    assert counts['header_draws'] > 0, counts
    bpy.app.handlers.composite_post.remove(completed)
    bpy.types.IMAGE_HT_header.remove(draw)
    del bpy.types.Scene.context_probe
    result = dict(counts, worker_polls=counts['worker_polls'], node_type=node_type,
                  blender=bpy.app.version_string, build=bpy.app.build_hash.decode())
    print('PASS CONTEXT_CONTROL', json.dumps(result), flush=True)
    marker.write_text(json.dumps(result), encoding='utf8')


steps = test()


def tick():
    try:
        next(steps)
        return .01
    except StopIteration:
        bpy.ops.wm.quit_blender()
    except Exception:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=.6)
