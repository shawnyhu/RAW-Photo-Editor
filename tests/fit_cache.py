# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the normal Fit revisit guards and memory limits without a window.

blender -b --offline-mode --python-exit-code 1 -P tests/fit_cache.py
"""
from contextlib import nullcontext
from importlib import import_module
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import bpy
import numpy as np

if 'bl_ext.user_default.raw_photo_editor' in bpy.context.preferences.addons:
    from bl_ext.user_default import raw_photo_editor as addon
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import blender_raw as addon

cache = import_module('.focus_cache', addon.__name__)
edited = import_module('.edited_preview', addon.__name__)
adaptive = import_module('.adaptive_preview', addon.__name__)


def check_pixels():
    source = np.ones((701, 1025, 4), dtype=np.float32)
    source[1::2, ::2, :3] = 2.
    source[-1, -1, 0] = .75
    saved = cache._fit_pixels(source)
    assert saved.shape == (351, 513, 4) and saved.flags.owndata
    assert np.all(saved[:-1, :-1, :3] == 1.25)
    assert saved[-1, -1, 0] == .75 and np.all(saved[..., 3] == 1.)
    source[-1, -1, 3] = .8
    assert cache._fit_pixels(source) is None
    source[-1, -1, 3] = 1.
    source[0, 0, 1] = np.nan
    assert cache._fit_pixels(source) is None
    assert np.isfinite(saved).all()
    print('PASS linear box sampling, independent storage, odd edges, opacity and finite pixels')


def check_return():
    scene = Mock(session_uid=27, compositor_effects=[None]*6)
    scene.get.return_value = 'red'
    photo = Obj(uid='red', scene=scene, packed=False, image=Obj(size=(48, 32)),
                decode_key='reader', status='Ready')
    viewer = Obj(size=(48, 32))
    area = Mock(spaces=Obj(active=Obj(image=viewer, zoom_percentage=100.)))
    window = Obj(scene=scene, screen=Obj(session_uid=20, areas=[]), as_pointer=lambda: 1,
                 modal_operators=[], workspace={'blender_raw_workspace': True})
    manager = Obj(blender_raw_keep_focus=False, windows=[window])
    context = Obj(window=window, window_manager=manager, scene=scene, area=area,
                  space_data=area.spaces.active, region=Obj(width=48, height=32))
    context.temp_override = Mock(return_value=nullcontext())
    view_all = Mock(return_value={'FINISHED'})
    api = Obj(context=context, app=Obj(background=False, is_job_running=lambda _: False),
              ops=Obj(image=Obj(view_all=view_all)))
    token = ('stack', 'red')
    source = np.ones((32, 48, 4), dtype=np.float32)
    view = Obj(key=(27, 1, 20, 10, 11, 12), size=viewer.size, width=48, height=32)
    requests = {}

    def capture():
        cache.remember(scene, photo, token[0], source, viewer)

    def offer():
        cache.dismiss()
        requests[1] = edited._FitRequest(20, scene.session_uid, 'red')
        cache.show_fit(context, photo)
        return cache._overlay

    with (patch.object(cache, 'bpy', api),
          patch.object(cache.preview_view, '_viewers', return_value=[(window, area, context.region)]),
          patch.object(cache.preview_view, '_snapshot', return_value=view),
          patch.object(cache.viewer_background, 'is_viewer', return_value=True),
          patch.object(cache.viewer_background, 'image_bounds', return_value=(0., 0., 48., 32.)) as bounds,
          patch.object(cache, '_display', return_value=True) as display,
          patch.object(cache, '_controls', return_value=('exposure',)) as controls,
          patch.object(edited, '_fit_requests', requests),
          patch.object(adaptive, 'bound_limit', return_value=0) as limit,
          patch.object(cache.focus_memory, 'available', return_value=3 << 30) as memory,
          patch.object(cache.focus_stamp, 'stamp', return_value=token) as stamp,
          patch.object(cache.preview_guard, 'focus_revision', 40),
          patch.object(addon.jobs, 'export_running', return_value=False),
          patch.object(addon.catalog, 'request', return_value={'key': 'reader'}) as recipe):
        cache.clear()
        limit.return_value = 1024
        capture()
        limit.return_value = 0
        memory.return_value = 128 << 20
        capture()
        memory.return_value = 3 << 30
        cache.remember(scene, photo, token[0], None, viewer)
        assert not cache._fits
        with patch.object(cache, '_FIT_BYTES', 2*source.nbytes):
            for scene.session_uid in range(21, 28):
                capture()
            assert list(cache._fits) == [26, 27]
        state = offer()
        assert state and state.fit and requests[1].cached_fit
        view_all.assert_not_called()
        context.space_data.zoom_percentage = 200.
        with patch.object(cache.preview_guard, 'busy', return_value=True) as busy:
            assert not offer()
            busy.return_value = False
            window.modal_operators = [object()]
            assert not offer()
            view_all.assert_not_called()
            window.modal_operators.clear()
            state = offer()
            assert state and state.fit
            view_all.assert_called_once_with(fit_view=True)
            context.temp_override.assert_called_once_with(window=window, area=area, region=context.region)
        context.space_data.zoom_percentage = 100.
        cache.clear_pinned()
        assert cache._overlay is state and len(cache._fits) == 2
        assert cache._position(context, state) is not None
        for changed in ((2., 3., 50., 35.), (0., 0., 100., 80.)):
            bounds.return_value = changed
            assert cache._position(context, state) is None
        bounds.return_value = (0., 0., 48., 32.)
        controls.return_value = ('changed',)
        assert cache._position(context, state) is None
        controls.return_value = ('exposure',)
        display.return_value = False
        assert cache._position(context, state) is None and not offer()
        display.return_value = True
        assert offer()
        cache.preview_guard.focus_revision += 1
        cache.reap()
        assert cache._overlay is None and offer()
        requests[1].decode_key = 'reader'
        cache.reap()
        assert cache._overlay is None and offer()
        requests.clear()
        cache.reap()
        assert cache._overlay is None
        recipe.return_value = {'key': 'changed'}
        assert not offer() and 27 not in cache._fits
        recipe.return_value = {'key': 'reader'}
        requests.clear()
        capture()
        stamp.return_value = ('other-frame', 'red')
        assert not offer() and 27 not in cache._fits
        cache.clear()
        assert not cache._fits
    print('PASS Fit cache eligibility, byte budget, handoff and invalidation')


check_pixels()
check_return()
