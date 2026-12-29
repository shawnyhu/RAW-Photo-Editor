# SPDX-License-Identifier: GPL-3.0-or-later
"""blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/viewer_priority.py"""
from collections import OrderedDict
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import bpy
import numpy as np

installed = "bl_ext.user_default.raw_photo_editor" in bpy.context.preferences.addons
if installed:
    from bl_ext.user_default import raw_photo_editor as addon
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import blender_raw as addon

adaptive = import_module('.adaptive_preview', addon.__name__)
smart = import_module('.smart_preview', addon.__name__)
edited = import_module('.edited_preview', addon.__name__)
backend = import_module('.raw_backend', addon.__name__)
catalog, jobs = addon.catalog, addon.jobs


def priority():
    lib = Obj(photos=[Obj(uid='visible')], active_index=0)
    ui = Obj(app=Obj(background=False), context=Obj())
    first, second = ('other-window', 'preview'), ('offscreen', 'developer', 2, 'recipe')
    reader, recipe = ('visible', 'preview'), ('visible', 'developer', 3, 'WB')
    pending = OrderedDict.fromkeys((first, second), 0.)
    active = {}
    thumbnails = OrderedDict.fromkeys(['unseen'])

    def start(key):
        process = Mock()
        process.poll.return_value = None
        active[key] = process, Mock(), dict(mode='preview')

    with (patch.multiple(jobs, bpy=ui, _pending=pending, _active=active, _thumbnails=thumbnails,
                         _start_preview=start, _idle=False),
          patch.object(jobs, '_schedule_thumbnails') as thumbs,
          patch.object(jobs, '_poll_export'),
          patch.object(catalog, 'library', return_value=lib),
          patch.object(adaptive, 'running', return_value=False) as running,
          patch.object(adaptive, 'wants_decode', return_value=True) as wants,
          patch.object(adaptive, 'tick', return_value=.05) as refine,
          patch.object(smart, 'tick', return_value=False) as analysis,
          patch.object(jobs.gallery_prefetch, 'tick'),
          patch.object(jobs.gallery_prefetch, 'running', return_value=False) as prefetch):
        jobs.tick()
        assert list(active) == [first] and list(pending) == [second]
        wants.assert_called_once_with('visible')
        refine.assert_called_with(True)
        thumbs.assert_not_called()
        # The existing detail worker holds its reservation even while polling.
        running.return_value = True
        active.clear()
        jobs.tick()
        assert list(active) == [second] and not pending
        thumbs.assert_not_called()
        running.return_value = False
        # A live prefetch and a foreground worker leave no third decoder slot.
        prefetch.return_value = True
        jobs.tick()
        refine.assert_called_with(False)
        thumbs.assert_not_called()
        pending[first] = 0.
        active.clear()
        jobs.tick()
        assert not active and list(pending) == [first]
        refine.assert_called_with(True)
        analysis.return_value = True
        jobs.tick()
        refine.assert_called_with(False)
        analysis.return_value = prefetch.return_value = False
        # A slider edit and the visible Reader outrank refinement.
        pending[recipe] = pending[reader] = 0.
        jobs.tick()
        assert list(active) == [reader, recipe] and list(pending) == [first]
        refine.assert_called_with(False)
        wants.return_value = False
        active.clear()
        jobs.tick()
        assert list(active) == [first] and not pending
        thumbs.assert_called_once()
    print('PASS foreground detail priority, two decoder limit and deferred jobs preserved')


def warm_raw(folder):
    source = folder / 'warm.dng'
    source.write_bytes(b'RAW cache sentinel')
    photo, _ = catalog.add_photo(bpy.context, source)
    scene = addon.compositor.ensure_photo_scene(bpy.context, photo)
    node = addon.native_effects.effect_node(scene.compositor_effects[1])
    ui = Obj(app=Obj(background=False), context=Obj(window_manager=Obj(windows=[Obj(scene=photo.scene)])))
    with (patch.object(catalog, 'cache_dir', return_value=folder),
          patch.multiple(jobs, bpy=ui, _pending=OrderedDict(), redraw=Mock()),
          patch.object(jobs, 'preview_later') as later,
          patch.object(jobs.preview_guard, 'busy', return_value=False) as busy,
          patch.object(addon.film_preview, 'resolution_changed'),
          patch.object(edited, 'reader_ready') as ready):
        req = catalog.request(photo, 'preview')
        assert req['settings']['camera_input'] == 'AUTO'
        assert catalog.request(photo, 'preview', recipe=node)['key'] == req['key']
        backend._write_image(req['output'], np.full((4, 6, 3), .25, dtype=np.float32), np.eye(3),
                             input_name='Embedded DNG calibration', wb=(5500., 8.))
        assert not photo.image and not catalog.is_raster(photo)
        busy.return_value = True
        jobs.open_preview(photo)
        later.assert_called_once_with(photo, immediate=True)
        ready.assert_not_called()
        assert not photo.image
        later.reset_mock()
        busy.return_value = False
        jobs.open_preview(photo)
        assert photo.decode_key == req['key'] and tuple(photo.image.size) == (6, 4)
        assert not jobs.developing(photo.uid) and not node.get('recipe_dirty')
        assert node.node_tree.nodes['Developed RAW'].image == photo.image
        assert photo.image['photo_editor_profile'] == 'Embedded DNG calibration'
        assert tuple(photo.image['photo_editor_white_balance']) == (5500., 8.)
        jobs.open_preview(photo)
        later.assert_not_called()
        ready.assert_called_once_with(photo)
        # The same fast path can also be reached by adding a Developer
        # outside the job scheduler. Leave busy or mismatched data alone.
        node['recipe_dirty'] = True
        with (patch.object(jobs, 'developer_later') as queued,
              patch.object(addon.compositor, 'apply_developer_image') as bind):
            busy.return_value = True
            addon.compositor._refresh_developer(node, photo, preview=True)
            queued.assert_called_once_with(photo, node)
            busy.return_value = False
            queued.reset_mock()
            del photo.image['photo_editor_profile']
            addon.compositor._refresh_developer(node, photo, preview=True)
            queued.assert_called_once_with(photo, node)
            photo.image['photo_editor_profile'] = 'Embedded DNG calibration'
            queued.reset_mock()
            node.white_balance = 'CUSTOM'
            node.temperature = 6900.
            addon.compositor._refresh_developer(node, photo, preview=True)
            queued.assert_called_once_with(photo, node)
            bind.assert_not_called()
        source.write_bytes(b'replaced RAW cache sentinel')
        jobs.open_preview(photo)
        later.assert_called_once_with(photo, immediate=True)
    print('PASS linked RAW reuse, first visible Reader notification, metadata and source change')


if not installed:
    addon.register()
try:
    priority()
    with TemporaryDirectory() as root:
        warm_raw(Path(root))
finally:
    if not installed:
        addon.unregister()
