# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify Retouch bars in a Blender 5.3 node editor with the installed extension.

blender --offline-mode --python-exit-code 1 -P tests/retouch_status_ui.py
Append -- --screenshots DIRECTORY to capture each phase.
"""
import os
from pathlib import Path
import sys
import time
import traceback
from unittest.mock import patch

import bpy
import gpu
import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import (
    compositor, film_preview as preview, gallery, native_effects, node_status, retouch_node)


def run():
    # Step the actual scheduler between redraws so even a short job can be inspected.
    bpy.app.timers.unregister(preview._tick)
    window = bpy.context.window_manager.windows[0]
    area = max(window.screen.areas, key=lambda a: a.width * a.height)
    area.ui_type = 'CompositorNodeTree'
    yield
    space = area.spaces.active
    region = next(r for r in area.regions if r.type == 'WINDOW')
    scene = bpy.data.scenes.new('Portrait preview')
    window.scene = scene
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.resolution_percentage = 100
    tree = native_effects.create_effect(scene, native_effects.CUSTOM_TYPE).node_group
    source = tree.nodes.new('CompositorNodeImage')
    source.image = bpy.data.images.load(str(Path(__file__).with_name('fixtures') / 'astronaut.png'))
    tree.links.new(source.outputs['Image'], tree.nodes['Effect Output'].inputs['Image'])
    effect = native_effects.create_effect(scene, retouch_node.TYPE)
    node = native_effects.effect_node(effect)
    space.pin = True
    space.path.start(effect.node_group)
    space.overlay.show_overlays = True
    yield
    with bpy.context.temp_override(window=window, area=area, region=region, retouch_node=node):
        assert bpy.ops.blender_raw.natural_retouch() == {'FINISHED'}
        bpy.ops.node.view_all()
    yield

    def check(phase):
        actual, text = compositor._preview_status(node)
        assert actual == phase and node_status.icon_id(phase), (actual, text)
        label = gallery._label
        captured = None

        def draw_label(message, *args, **kwargs):
            nonlocal captured
            label(message, *args, **kwargs)
            if message == text and '--screenshots' in sys.argv:
                # Read the editor's live framebuffer before the window swaps.
                w, h = region.width, region.height
                buffer = gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 3, 0, 'FLOAT')
                captured = np.array(buffer, dtype=np.float32).reshape(h, w, 3)

        with patch.object(gallery, '_label', wraps=draw_label) as labels, patch.object(
                gallery, '_rectangle', wraps=gallery._rectangle) as rects:
            for _ in range(30):
                area.tag_redraw()
                yield
                if any(c.args[0] == text for c in labels.call_args_list):
                    break
            else:
                raise AssertionError(f'No node overlay for {phase}: {text}')
            x, _, _, top = node_status._node_rect(node, region.view2d, bpy.context.preferences.system.ui_scale)
            assert any(c.args[2] == node_status._COLORS[phase] and c.args[1][0] == x
                       and c.args[1][1] > top for c in rects.call_args_list), phase
        if '--screenshots' in sys.argv:
            folder = Path(sys.argv[sys.argv.index('--screenshots') + 1])
            folder.mkdir(parents=True, exist_ok=True)
            assert captured is not None and captured.max() > .5
            frame = oiio.ImageBuf(np.ascontiguousarray(captured[::-1]))
            assert frame.write(str(folder / f'{phase}.png'), oiio.UINT8), frame.geterror()
        print('PASS Retouch overlay', phase, text, flush=True)

    preview._tick()
    yield from check('QUEUED')
    key = preview._key(node)
    preview._pending[key] = 0.
    preview._tick()
    yield from check('PROCESSING')
    deadline = time.monotonic() + 90
    while preview._job:
        assert time.monotonic() < deadline, 'Detection timed out'
        yield
        preview._tick()
    yield from check('READY')
    assert '1 face' in compositor._preview_status(node)[1]
    scene.frame_set(scene.frame_current + 1)
    preview._tick()
    preview._pending[key] = 0.
    with patch.object(preview, '_start', side_effect=RuntimeError('Portrait model unavailable')):
        preview._tick()
    yield from check('ERROR')
    node.selection = 'COLOR'
    yield from check('IDLE')


steps = run()


def tick():
    try:
        next(steps)
        return .1
    except StopIteration:
        print('RETOUCH_STATUS_UI_PASS', flush=True)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    bpy.context.preferences.use_preferences_save = False
    bpy.context.preferences.view.use_save_prompt = False
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
bpy.app.timers.register(tick, first_interval=.5)
