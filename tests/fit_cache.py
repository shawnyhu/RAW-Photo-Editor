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
    assert cache._fit_pixels(source[:, :1024]) is None
    view = source[1:, :1024]
    copy = cache._fit_pixels(view)
    assert copy.flags.owndata and copy.flags.c_contiguous and np.array_equal(copy, view)
    view[0, 0, 3] = 0.
    assert cache._fit_pixels(view) is None and copy[0, 0, 3] == 1.
    print('PASS linear box sampling, independent storage, odd edges, opacity and finite pixels')


def check_refinement():
    def sample(edge, shared):
        def image(key):
            return key, (f'{key}.exr', 1, 2, 1000, 11, 12)

        def record(binding):
            return binding[0], binding[0], False, (11, 1000)

        reader = image(f'reader{edge}')
        dev = reader if shared else image(f'dev{edge}')
        scan = image(f'scan{edge}')
        stack = (1, 3., edge, edge, 100, 'sRGB', record(reader), record(reader),
                 record(dev), record(scan), ('Film', 'Eterna'))
        return (stack, 'photo', 2, reader[0], ('source', 3), reader, dev, scan,
                f'film{edge}', .33, (0., 1.), 'CPU', 'FULL', 1., 1.)

    for shared in (False, True):
        proxy, native = sample(1024, shared), sample(4000, shared)
        keys = native[3], native[6][0]
        node = Obj(auto_exposure='AS_SHOT')
        scene = Obj(compositor_effects=[None, None])

        def request(photo, mode, recipe, *, preview_limit):
            prefix = 'reader' if shared or recipe is None else 'dev'
            return {'key': f'{prefix}{preview_limit or 4000}'}

        with (patch.object(cache.focus_stamp.native_effects, 'effect_node', return_value=node),
              patch.object(cache.focus_stamp.catalog, 'request', side_effect=request)):
            predict = cache.focus_stamp.native_keys
            assert predict(scene, None, proxy, 1024) == keys
            assert not predict(scene, None, proxy, 768)
            node.auto_exposure = 'SMART'
            assert not predict(scene, None, proxy, 1024)
        matches = cache.focus_stamp.same_refinement
        assert matches(proxy, native, keys)
        assert not matches(proxy, native, (keys[0], 'another-developer'))
        for i in (1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14):
            changed = list(native)
            changed[i] = proxy[i] if native[i] != proxy[i] else 'changed'
            assert not matches(proxy, tuple(changed), keys), i
        for i in (0, 1, 4, 5, 6, 7, 8, 9, 10):
            graph = list(native[0])
            graph[i] = 'changed'
            assert not matches(proxy, (tuple(graph), *native[1:]), keys), i
    print('PASS Fit promotion requires exact source, frame, colors, controls and four EXR swaps')


def check_gallery_handoff():
    """Only an unchanged, saved six-card Fit may stand in for a native thumbnail."""
    class Photo(dict):
        decode_key = 'native'

    photo = Photo(edited_thumbnail_path='fit.png', edited_thumbnail_bytes=b'gallery')
    proxy = Obj(key=(1, 2), size=(1024, 683))
    view = Obj(key=proxy.key, size=(3600, 2400))
    viewer = Obj(size=view.size, type='COMPOSITING', has_data=True)
    area = Obj(spaces=Obj(active=Obj(image=viewer)))
    scene = Obj(session_uid=11, compositor_effects=[None]*6, as_pointer=lambda: 7,
                render=Obj(resolution_x=3600, resolution_y=2400))
    window = Obj(scene=scene)
    manager = Obj(windows=[window], blender_raw_keep_focus=False)
    api = Obj(context=Obj(window_manager=manager), app=Obj(is_job_running=lambda _: False),
              data=Obj(scenes=[scene], images=[viewer]))
    stack = (1, 2, *proxy.size)
    token = (7, 'red', (1, 2, *view.size), 'native')
    crop = cache._Crop(proxy, (stack,), (0, 0), np.ones((1, 1, 4)), ('native', 'developed'))
    with (patch.object(cache, 'bpy', api), patch.object(edited, 'bpy', api),
          patch.object(cache, '_fits', {11: crop}),
          patch.object(cache.preview_view, '_viewers', return_value=[(window, area, None)]),
          patch.object(cache.preview_view, '_snapshot', return_value=view),
          patch.object(cache, '_display', return_value=True),
          patch.object(adaptive, 'bound_limit', return_value=0),
          patch.object(cache.focus_stamp, 'stamp', return_value=None) as stamp,
          patch.object(cache.focus_stamp, 'same_refinement', return_value=True) as matches,
          patch.object(cache.native_effects, 'effect_node', return_value=object()),
          patch.object(cache.focus_stamp.film_preview, '_worker_phase', return_value='PROCESSING'),
          patch.object(edited, '_signature', return_value=token) as signature,
          patch.object(edited, '_settled', None), patch.object(edited, '_finished', token),
          patch.object(edited.catalog, 'lookup_photo', return_value=photo),
          patch.object(edited.compositor, 'check_viewer_pixels'),
          patch.object(edited, '_read_small', return_value=((1, 1), np.zeros(4))) as read):
        cache.remember_thumbnail(scene, token[2], 'other.png')
        assert not crop.thumbnail
        cache.remember_thumbnail(scene, stack, 'fit.png')
        assert edited._commit() is None and edited._finished is None
        assert cache._fits[11] is crop and crop.native_keys  # Never promote a mixed frame.
        read.assert_not_called()
        signature.return_value = None  # Switch away before Film completes.
        edited._finished = token
        assert edited._commit() is None and edited._finished is None
        read.assert_not_called()
        signature.return_value = token
        stamp.return_value = (token[2],)
        edited._finished = token
        assert edited._commit() is None and not cache._fits[11].native_keys
        assert cache._fits[11].thumbnail == 'fit.png'
        read.assert_not_called()

        def fallback():
            cache._fits[11] = crop
            edited._finished = token
            assert edited._commit() is None
            read.assert_called_once()
            read.reset_mock()

        manager.blender_raw_keep_focus = True
        fallback()
        manager.blender_raw_keep_focus = False
        manager.windows.append(window)
        fallback()
        manager.windows.pop()
        photo['edited_thumbnail_path'] = 'other.png'
        fallback()
        photo['edited_thumbnail_path'] = 'fit.png'
        del photo['edited_thumbnail_bytes']
        fallback()
        photo['edited_thumbnail_bytes'] = b'gallery'
        matches.return_value = False
        fallback()
        assert not cache._fits
        viewer.size = (4320, 2880)  # Hard cutoff remains unconditional.
        edited._finished = token
        assert edited._commit() is None
        read.assert_not_called()
    print('PASS delayed Film handoff, saved gallery reuse, stale and pinned fallback, hard cutoff')


def check_revisit_handoff():
    """Only the completed frame for this draw can skip the thumbnail read."""
    class Photo(dict):
        uid = 'red'
        decode_key = 'native'
        status = 'Ready'
        error = ''

    photo = Photo(edited_thumbnail_path='fit.png', edited_thumbnail_bytes=b'gallery')
    scene = Mock(session_uid=11, compositor_effects=[None]*6)
    scene.get.return_value = photo.uid
    scene.as_pointer.return_value = 7
    scene.render.resolution_x, scene.render.resolution_y = 3600, 2400
    view = Obj(key=(11, 1, 20, 10, 12, 13), size=(3600, 2400))
    viewer = Obj(size=view.size, type='COMPOSITING', has_data=True, session_uid=13)
    area = Obj(spaces=Obj(active=Obj(image=viewer)))
    window = Obj(scene=scene, screen=Obj(session_uid=20), as_pointer=lambda: 1,
                 workspace={'blender_raw_workspace': True})
    manager = Obj(windows=[window], blender_raw_keep_focus=False)
    api = Obj(context=Obj(window_manager=manager), data=Obj(scenes=[scene], images=[viewer]),
              app=Obj(background=False, is_job_running=Mock(return_value=False), timers=Mock()))
    token = (7, photo.uid, (1, 2, *view.size), photo.decode_key)
    stamp = (token[2], photo.uid, 2, photo.decode_key, 'source')
    crop = cache._Crop(view, stamp, (0, 0), np.ones((1, 1, 4)), thumbnail='fit.png')
    requests = {}
    with (patch.object(edited, 'bpy', api), patch.object(cache, 'bpy', api),
          patch.object(edited, '_fit_requests', requests), patch.object(edited, '_returned', None),
          patch.object(edited, '_finished', None), patch.object(edited, '_settled', None),
          patch.object(edited, '_signature', return_value=token),
          patch.object(edited.catalog, 'lookup_photo', return_value=photo),
          patch.object(cache, '_overlay', None), patch.object(cache, '_fits', {11: crop}),
          patch.object(cache.preview_view, '_viewers', return_value=[(window, area, None)]),
          patch.object(cache.preview_view, '_snapshot', return_value=view) as snapshot,
          patch.object(cache.preview_guard, 'focus_revision', 31),
          patch.object(cache, '_display', return_value=True),
          patch.object(cache.focus_stamp, 'stamp', return_value=stamp) as validate,
          patch.object(adaptive, 'bound_limit', return_value=0),
          patch.object(addon.jobs, 'export_running', return_value=False),
          patch.object(edited.compositor, 'check_viewer_pixels') as check,
          patch.object(edited, '_read_small', return_value=((1, 1), np.zeros(4))) as read):
        def complete(**kwargs):
            request = edited._FitRequest(20, 11, photo.uid, cached_fit=True, **kwargs)
            requests[1] = request
            edited._post(scene)
            requests.clear()  # Fit timer consumes this request before the thumbnail timer.
            return request

        def commit(expected_reads, *, ticket=None):
            if ticket is not None:
                edited._finished = token
                edited._returned = ticket
            edited._commit()
            assert edited._returned is None and edited._finished is None
            assert read.call_count == expected_reads
            if expected_reads:
                check.assert_called_once_with(scene, viewer, empty=True)
            read.reset_mock()
            check.reset_mock()

        painted = (crop, 31)
        complete(painted=painted)
        assert edited._returned[0] is token and edited._returned[1] is painted
        commit(0)
        assert edited._settled is token
        validate.assert_called_once()
        complete()  # A successful offer without a draw still has to read.
        commit(1)
        complete(painted=painted, verify_pixels=True)
        commit(1)
        complete(painted=painted, decode_key=photo.decode_key)
        commit(1)
        complete(painted=painted, interrupted=True)
        assert edited._returned is None and edited._finished is None
        request = complete(painted=painted)
        requests[1] = request
        edited._cancel()
        assert request.verify_pixels and edited._returned is None
        requests.clear()

        # An identical graph can be reached again by A -> B -> A.
        same_value = tuple(list(token))
        assert same_value == token and same_value is not token
        commit(1, ticket=(same_value, painted))
        commit(1, ticket=(token, (crop, 30)))
        ticket = (token, painted)
        with patch.dict(cache._fits, {11: cache._Crop(view, stamp, (0, 0), crop.pixels, thumbnail='fit.png')}):
            commit(1, ticket=ticket)
        with patch.object(manager, 'blender_raw_keep_focus', True):
            commit(1, ticket=ticket)
        with patch.object(addon.jobs, 'export_running', return_value=True):
            commit(1, ticket=ticket)
        with patch.object(cache, '_overlay', object()):
            commit(1, ticket=ticket)
        with patch.dict(requests, {1: request}):
            commit(1, ticket=ticket)
        with patch.dict(photo, edited_thumbnail_path='different.png'):
            commit(1, ticket=ticket)
        del photo['edited_thumbnail_bytes']
        commit(1, ticket=ticket)
        photo['edited_thumbnail_bytes'] = b'gallery'
        with patch.object(snapshot, 'return_value', Obj(key=(*view.key[:-1], 14), size=view.size)):
            commit(1, ticket=ticket)
        with patch.object(validate, 'return_value', (*stamp[:-1], 'changed')):
            commit(1, ticket=ticket)
        api.app.is_job_running.side_effect = lambda name: name == 'COMPOSITE'
        commit(0, ticket=ticket)
        api.app.is_job_running.side_effect = None
        edited._finished = token
        commit(1)  # Even the busy path must consume the authorization.
    print('PASS one-use Fit thumbnail, stale draws, cancellation, busy compositor and empty-frame checks')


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
        cache._fits[27].native_keys = ('reader', 'reader')
        assert not offer()  # A pending proxy cannot be shown before native validation.
        cache._fits[27].native_keys = ()
        with (patch.object(cache, '_refresh_large') as refresh,
              patch.object(cache, '_THUMBNAIL_PIXELS', 1500)):
            with patch.object(cache, '_MAC_LARGE_REVISIT', False):
                assert offer()
                refresh.assert_not_called()
            with patch.object(cache, '_MAC_LARGE_REVISIT', True):
                assert offer()
                refresh.assert_called_once_with(scene, requests[1])
        state = offer()
        assert state and state.fit and requests[1].cached_fit
        area.as_pointer.return_value = view.key[3]
        with patch.object(cache, 'gpu', Mock()), patch.object(cache, 'draw_texture_2d') as draw:
            assert requests[1].painted is None
            cache._draw()
            draw.assert_called_once()
            assert requests[1].painted[0] is state.crop and requests[1].painted[1] == 40
            offer()
            requests[1].verify_pixels = True
            cache._draw()
            assert draw.call_count == 2 and requests[1].painted is None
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
check_refinement()
check_gallery_handoff()
check_revisit_handoff()
check_return()
