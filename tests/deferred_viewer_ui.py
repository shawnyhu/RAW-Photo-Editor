# SPDX-License-Identifier: GPL-3.0-or-later
"""Navigate away during cold Reader startup, then verify the original Viewer.

blender --offline-mode --enable-event-simulate --python-exit-code 1 \
    --python tests/deferred_viewer_ui.py -- /path/to/fresh-marker
"""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import catalog, edited_preview, gallery, jobs


marker = Path(sys.argv[sys.argv.index('--') + 1])
assert not marker.exists() and not bpy.app.background


def canvas(screen):
    return next(area.spaces.active.image for area in screen.areas if area.type == 'IMAGE_EDITOR')


def test(folder):
    window = bpy.context.window_manager.windows[0]
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='ESC', value=value)
    yield
    previous = window.workspace
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        assert bpy.ops.blender_raw.new_workspace() == {'FINISHED'}
    while not window.workspace.get('blender_raw_workspace') or gallery._timers:
        yield
    active, screen = window.workspace, window.screen
    path = folder / 'test.jpg'
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), oiio.ImageSpec(640, 384, 3, oiio.UINT8))
        assert writer.write_image(np.full((384, 640, 3), 128, np.uint8))
    assert bpy.ops.blender_raw.import_photos(filepath=str(path)) == {'FINISHED'}
    photo = catalog.library(bpy.context).photos[0]
    photo.scene.render.compositor_device = 'CPU'
    assert bpy.ops.blender_raw.open_photo(uid=photo.uid) == {'FINISHED'}
    assert edited_preview._deferred and canvas(screen) is None
    window.workspace = previous
    while window.workspace != previous or not photo.image or edited_preview._deferred:
        assert not photo.error, photo.error
        yield
    assert canvas(screen) and canvas(screen).type == 'COMPOSITING'
    window.workspace = active
    while window.workspace != active or bpy.app.is_job_running('COMPOSITE'):
        yield
    while True:
        yield
        viewer = canvas(window.screen)
        assert viewer and viewer.type == 'COMPOSITING'
        if viewer.has_data and tuple(viewer.size) == (640, 384) and not bpy.app.is_job_running('COMPOSITE'):
            assert viewer.pixels[3] > .99 and viewer.pixels[0] > .1
            break
    assert window.scene == photo.scene
    print('PASS cold Viewer restored after switching workspaces during decode', flush=True)


scratch = TemporaryDirectory(prefix='deferred-photo-')
steps = test(Path(scratch.name))
deadline = monotonic() + 70


def tick():
    try:
        assert monotonic() < deadline, (edited_preview._deferred, edited_preview._fit_requests)
        next(steps)
        return .08
    except StopIteration:
        marker.write_text('PASS')
    except Exception:
        traceback.print_exc()
    jobs.stop_previews()
    scratch.cleanup()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=.8)
