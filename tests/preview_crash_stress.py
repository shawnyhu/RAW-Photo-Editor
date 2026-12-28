# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed 5.3.x extension, real window and working film backend required.

blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 \
    --python-exit-code 1 --python tests/preview_crash_stress.py -- /path/to/pass-marker
Use a fresh profile and require both a zero exit code and the marker.
"""
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import traceback

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, film_preview, gallery, native_effects, preview_guard, retouch_node,
)


assert not bpy.app.background
marker = Path(sys.argv[sys.argv.index('--') + 1])
marker.unlink(missing_ok=True)
temporary = TemporaryDirectory(prefix='preview-crash-stress-')
folder = Path(temporary.name)
counts = Counter()
saved = []
original_file = bpy.data.filepath
write_snapshot = film_preview._snapshot


def checked_snapshot(scene, node, scratch):
    # Inspect the actual file before the real worker reads it. In particular,
    # library writing must not recursively pull in the other photo scene.
    request = write_snapshot(scene, node, scratch)
    with open(request['snapshot'], 'rb') as stream:
        assert stream.read(7) == b'BLENDER', 'Unexpected compressed preview'
    with bpy.data.libraries.load(request['snapshot']) as (source, _):
        assert source.scenes == [scene.name], source.scenes
        assert node.id_data.name in source.node_groups
    counts['retouch_snapshots' if node.bl_idname == retouch_node.TYPE else 'film_snapshots'] += 1
    return request


def make_jpeg(index, width, height):
    y, x = np.indices((height, width))
    rgb = np.stack(((x // 3 + 71 * index) % 200 + 20, y % 204 + 25,
                    (x + y) % 160 + 40), axis=2).astype(np.uint8)
    path = folder / f'photo-{index}.jpg'
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), oiio.ImageSpec(width, height, 3, oiio.UINT8))
        assert writer.write_image(rgb)
    assert bpy.ops.blender_raw.import_photos(filepath=str(path)) == {'FINISHED'}
    return path


def open_photo(photo):
    assert bpy.ops.blender_raw.open_photo(uid=photo.uid) == {'FINISHED'}
    assert bpy.context.window.scene == photo.scene
    # 5.4 diagnostics only. This alpha replaced the shared Viewer ID with a
    # per-scene runtime image and a separate Image Editor subtype.
    for area in bpy.context.window.screen.areas:
        if area.type == 'IMAGE_EDITOR':
            area.ui_type = 'RENDER_VIEWER'
            area.spaces.active.render_stage = 'COMPOSITOR'
            area.spaces.active.render_display_compositor = 'ACTIVE_VIEWER'
    counts['photo_opens'] += 1


def test():
    window = bpy.context.window_manager.windows[0]
    bpy.context.preferences.view.show_splash = False
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='ESC', value=value)
    yield
    dimensions = [(640, 384), (448, 512)]
    paths = [make_jpeg(i, *size) for i, size in enumerate(dimensions)]
    photos = catalog.library(bpy.context).photos
    assert len(photos) == 2
    # Use an unreferenced file-backed image to exercise collection while a
    # real compositor job is running, without unlinking the live Viewer input.
    spare = bpy.data.images.load(str(paths[0]), check_existing=False)
    spare_name, spare_uid = spare.name, spare.session_uid
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        assert bpy.ops.blender_raw.new_workspace() == {'FINISHED'}
    while not window.workspace.get('blender_raw_workspace') or gallery._timers:
        yield
    bpy.app.handlers.save_pre.append(saved.append)
    film_preview._snapshot = checked_snapshot
    previous = {}
    for turn in range(6):
        index = turn % 2
        photo = photos[index]
        open_photo(photo)
        cards = window.scene.compositor_effects
        if turn < 2:
            assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
            # Put Transform before Retouch to force both preview workers to
            # consume a compositor snapshot instead of the direct EXR path.
            assert bpy.ops.scene.move_compositor_effect_to_index(
                name=cards[3].name, index=2) == {'FINISHED'}
        skin = native_effects.effect_node(cards[3])
        film = native_effects.effect_node(cards[4])
        if turn < 2:
            skin.smoothing = 8.
            film.film = 'fujifilm_eterna_250'
            film.grain = True
            film.live_preview = True
        native_effects.set_input_value(cards[1], 'Exposure', -.6 + .19 * turn)
        print('PREVIEW_STRESS start', turn + 1, photo.name, flush=True)
        while True:
            yield
            if bpy.app.is_job_running('COMPOSITE'):
                counts['busy_ticks'] += 1
                if not counts['verified_deferral']:
                    preview_guard.discard(spare)
                    assert spare_uid in preview_guard._pending
                    assert preview_guard._collect() > 0
                    assert bpy.data.images[spare_name].session_uid == spare_uid
                    counts['verified_deferral'] += 1
                continue
            states = [film_preview.preview_status(node) for node in (skin, film)]
            assert all(state != 'ERROR' for state, _ in states), states
            if not all(state == 'READY' for state, _ in states):
                continue
            scan = film_preview._result_image(film)
            if scan.session_uid == previous.get(index):
                continue
            viewer = window.scene.viewer_image
            if not viewer.has_data or tuple(viewer.size) != dimensions[index]:
                continue
            assert tuple(scan.size) == dimensions[index] and scan.has_data
            assert all(np.isfinite(scan.pixels[:4]))
            previous[index] = scan.session_uid
            counts['complete_previews'] += 1
            break
        print('PREVIEW_STRESS ready', turn + 1, dict(counts), flush=True)
        # Simulate fast gallery navigation between fully completed scans.
        if turn in (1, 3):
            for j in range(6):
                open_photo(photos[j % 2])
                yield
    while preview_guard.busy() or spare_uid in preview_guard._pending:
        yield
    assert counts['verified_deferral'] and not bpy.data.images.get(spare_name), counts
    assert counts['film_snapshots'] >= 4 and counts['retouch_snapshots'] >= 4, counts
    assert not saved and bpy.data.filepath == original_file
    film_preview._snapshot = write_snapshot
    bpy.app.handlers.save_pre.remove(saved.append)


steps = test()
deadline = time.monotonic() + 180


def advance():
    try:
        assert time.monotonic() < deadline, dict(counts)
        next(steps)
        return .035
    except StopIteration:
        result = json.dumps(dict(counts, blender=bpy.app.version_string, project_saves=len(saved)))
        print('PASS PREVIEW_STRESS', result, flush=True)
        marker.write_text(result, encoding='utf8')
        temporary.cleanup()
        bpy.ops.wm.quit_blender()
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(advance, first_interval=1.)
