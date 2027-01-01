# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify pinned Viewer timing with a deterministic clock in installed Blender.

blender -b --offline-mode --python-exit-code 1 -P tests/focus_handoff.py
"""
from contextlib import nullcontext
from unittest.mock import Mock, patch

from bl_ext.user_default.raw_photo_editor import adaptive_preview, edited_preview as edited


def check_handoff():
    scene = Mock(session_uid=10)
    scene.get.return_value = 'red'
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1280
    area = Mock(type='IMAGE_EDITOR', regions=[Mock(type='WINDOW')])
    area.spaces.active.image = Mock(type='COMPOSITING', size=(1920, 1280))
    window = Mock(scene=scene, screen=Mock(session_uid=20, areas=[area]))
    window.as_pointer.return_value = 1
    photo = Mock(status='Ready', error='', image=True, decode_key='reader')
    api = Mock()
    api.context.window_manager.windows = [window]
    api.context.window_manager.blender_raw_keep_focus = True
    api.context.temp_override.return_value = nullcontext()
    api.ops.image.view_all.return_value = {'FINISHED'}
    api.app.background = False
    timers = api.app.timers
    # Simulate a pending busy retry and an already queued thumbnail.
    timers.is_registered.return_value = True
    clock = Mock()
    clock.monotonic.return_value = 10.
    requests = {}
    pin = object()

    with (patch.object(edited, 'bpy', api),
          patch.object(edited, 'time', clock),
          patch.object(edited, '_fit_requests', requests),
          patch.object(edited, '_deferred', {}),
          patch.object(edited, '_finished', None),
          patch.object(edited, '_signature', return_value=(1, 'red', (), 'reader')) as signature,
          patch.object(edited.catalog, 'lookup_photo', return_value=photo),
          patch.object(edited.jobs, 'developing', return_value=False),
          patch.object(edited.preview_view, 'debug_viewer', return_value=False),
          patch.object(edited.preview_view, 'restore_focus', return_value=True) as restore,
          patch.object(adaptive_preview, 'request_actual_pixels') as refine):
        for scene_id, uid, focus in [(11, 'red', pin), (10, 'old', pin)]:
            requests[1] = edited._FitRequest(20, scene_id, uid, focus=focus)
            edited._post(scene)
            assert not requests[1].decode_key
        timers.unregister.assert_not_called()
        timers.register.assert_not_called()

        # Matching ordinary Fit completions also wake the UI timer.
        requests[1] = edited._FitRequest(20, 10, 'red')
        edited._post(scene)
        assert requests[1].decode_key == 'reader'
        timers.unregister.assert_called_once_with(edited._fit_views)
        timers.register.assert_called_once_with(edited._fit_views, first_interval=0.)
        timers.reset_mock()
        requests[1] = edited._FitRequest(20, 10, 'red', focus=pin)
        edited._post(scene)
        timers.unregister.assert_called_once_with(edited._fit_views)
        timers.register.assert_called_once_with(edited._fit_views, first_interval=0.)
        assert requests[1].decode_key == 'reader'
        api.app.is_job_running.return_value = True
        assert edited._fit_views() == .02
        photo.decode_key = 'changed'
        assert edited._fit_views() == .15
        photo.decode_key = 'reader'
        clock.monotonic.return_value = 11.
        assert edited._fit_views() == .15
        assert not api.ops.image.mock_calls
        restore.assert_not_called()
        refine.assert_not_called()
        api.app.is_job_running.return_value = False
        assert edited._fit_views() is None and not requests
        restore.assert_called_once_with(api.context, photo, pin)
        refine.assert_called_once_with(photo)

        # A Viewer without a completion signature must eventually fit,
        # even with the same canvas size as the previous photo.
        requests[1] = edited._FitRequest(20, 10, 'red', focus=pin)
        signature.return_value = None
        timers.reset_mock()
        api.ops.image.reset_mock()
        edited._post(scene)
        timers.unregister.assert_not_called()
        timers.register.assert_not_called()
        assert edited._fit_views() == .15
        assert not api.ops.image.mock_calls
        assert requests[1].fallback == 13.
        clock.monotonic.return_value = 12.
        assert edited._fit_views() == .15 and requests[1].fallback == 13.
        clock.monotonic.return_value = 13.1
        assert edited._fit_views() is None and not requests
        api.ops.image.view_all.assert_called_once_with(fit_view=True)
        assert restore.call_count == refine.call_count == 1

        # In A -> B -> A, even a completion for A is ambiguous while
        # the other jobs can still write to the shared Viewer.
        signature.return_value = (1, 'red', (), 'reader')
        signature.reset_mock()
        requests[1] = edited._FitRequest(20, 10, 'red', focus=pin, interrupted=True)
        api.app.is_job_running.return_value = True
        edited._post(scene)
        signature.assert_not_called()
        assert edited._fit_views() == .15 and requests[1].interrupted
        api.app.is_job_running.return_value = False
        assert edited._fit_views() == .15 and not requests[1].interrupted
        assert not requests[1].decode_key
        edited._post(scene)
        assert requests[1].decode_key == 'reader'
        assert edited._fit_views() is None and not requests
        assert restore.call_count == refine.call_count == 2

        # A normal cached Fit can paint before the add-on asks for a
        # fresh composite. Waiting never authorizes a stale thumbnail.
        class Effects:
            updates = 0
            card = object()

            @property
            def active(self):
                return self.card

            @active.setter
            def active(self, card):
                assert card is self.card
                self.updates += 1

        effects = scene.compositor_effects = Effects()
        api.context.window = window
        api.context.window_manager.blender_raw_keep_focus = False
        photo.uid, photo.image, photo.packed = 'red', Mock(has_data=True), False
        with (patch.object(edited.jobs, 'export_running', return_value=False) as exporting,
              patch.object(edited.focus_cache, 'fit_candidate', return_value=True) as candidate):
            def pending(**kwargs):
                requests[1] = edited._FitRequest(20, 10, 'red', **kwargs)
                return edited.defer_cached_fit(api.context, photo)

            window.modal_operators = {'IMAGE_OT_view_pan': object()}
            assert not pending()
            window.modal_operators = {}
            assert not pending(verify_pixels=True)
            candidate.return_value = False
            assert not pending()
            candidate.return_value = True
            exporting.return_value = True
            assert not pending()
            exporting.return_value = False
            assert pending(cached_fit=True)
            assert edited._fit_views() == .02 and effects.updates == 0
            requests[1].painted = ('crop', 7)
            assert edited._fit_views() == .15 and effects.updates == 1
            assert not requests[1].activate_by and not requests[1].verify_pixels
            edited._post(scene)
            assert edited._fit_views() is None and effects.updates == 1

            # Missed draw, failed validation, and a scene change mid-wait.
            assert pending(cached_fit=True)
            clock.monotonic.return_value += .11
            assert edited._fit_views() == .15 and effects.updates == 2
            assert pending()
            edited.resume_missed_fit(window, requests[1])
            assert not requests[1].activate_by and effects.updates == 3
            assert pending(cached_fit=True)
            window.screen.session_uid = 21
            assert edited._fit_views() is None and not requests and effects.updates == 3
            window.screen.session_uid = 20
            # A natural completion wins, even before the first timer.
            assert pending(cached_fit=True)
            edited._post(scene)
            assert edited._fit_views() is None and effects.updates == 3
            # A gallery click ends its modal just after opening a photo.
            # A cancelled overlay must resume without waiting for the deadline.
            window.modal_operators = {'BLENDER_RAW_OT_gallery_click': object()}
            assert pending(cached_fit=True)
            window.modal_operators = {}
            state = Mock(fit=True, request=requests[1])
            with patch.object(edited.focus_cache, '_overlay', state):
                edited.focus_cache.dismiss()
            assert edited._fit_views() == .15 and effects.updates == 4
            # If the render queue gets busy, wait until it releases the Viewer.
            assert pending()
            exporting.return_value = True
            edited.resume_missed_fit(window, requests[1])
            assert requests[1].activate_by and effects.updates == 4
            assert edited._fit_views() == .15 and effects.updates == 4
            exporting.return_value = False
            assert edited._fit_views() == .15 and effects.updates == 5
        print('PASS first cached redraw, bounded refresh, stale screen and native completion')
    print('PASS pinned Viewer completion, bounded busy retry and missing signature fallback')


check_handoff()

def check_prepared_fit():
    """Only a painted, matching proxy may consume the ordinary commit."""
    from bl_ext.user_default.raw_photo_editor import film_preview, preview_guard
    from types import SimpleNamespace as Obj
    scene = Mock(session_uid=10)
    scene.get.return_value = 'red'
    scene.as_pointer.return_value = 7
    photo = Obj(uid='red', scene=scene, decode_key='reader')
    view = edited.preview_view.ViewerSnapshot((10, 1, 2, 3, 4, 5), 520, 400, .5, 1024, 683, (.5, .5))
    token = (7, 'red', 'film', 'reader')
    api = Mock()
    ctx = api.context
    ctx.window_manager.windows = [ctx.window]
    ctx.scene = ctx.window.scene = scene
    ctx.window.as_pointer.return_value = 1
    ctx.screen.session_uid = 2
    ctx.area.as_pointer.return_value = 3
    ctx.region.as_pointer.return_value = 4
    ctx.space_data.image.session_uid = 5
    api.app.background = False
    timers = api.app.timers
    scheduled = set()
    timers.is_registered.side_effect = lambda fn: fn in scheduled
    timers.register.side_effect = lambda fn, **kw: scheduled.add(fn)
    timers.unregister.side_effect = scheduled.remove
    cache = edited.focus_cache
    canvas = Obj(prepared_view=(view,), prepared=('red', 'reader'))
    with (patch.multiple(edited, bpy=api, _fit_requests={}, _returned=None, _finished=None, _settled=None,
                         _signature=Mock(return_value=token)),
          patch.multiple(cache, bpy=api, _overlay=None, _waiting=None, prepared_draw=None),
          patch.multiple(adaptive_preview, _idle_canvas=canvas, _swap=None, _visible=Mock(return_value=photo)),
          patch.object(adaptive_preview, '_modal', return_value=False) as modal,
          patch.object(edited.preview_view, 'capture_views', return_value=(view,)) as capture,
          patch.object(edited.jobs, '_wake_scheduler') as wake,
          patch.object(edited.jobs, 'export_running', return_value=False),
          patch.object(film_preview, 'busy', return_value=False),
          patch.object(film_preview, 'interacting', return_value=False),
          patch.object(preview_guard, 'busy', return_value=False) as busy,
          patch.object(edited, '_commit', side_effect=lambda: setattr(edited, '_settled', token)) as commit):
        edited._post(scene)
        assert scheduled == {commit, edited._after_paint}
        ctx.space_data.image.session_uid = 6
        cache._draw()
        assert edited._after_paint() and not commit.called
        ctx.space_data.image.session_uid = 5
        cache._draw()
        assert cache.prepared_draw.painted
        busy.return_value = True
        assert edited._after_paint() is None and commit in scheduled and not commit.called
        assert edited._finished is token
        busy.return_value = False
        for reason in ['identity', 'pan', 'control', 'switch', 'undo']:
            edited._post(scene)
            cache._draw()
            if reason == 'identity':
                edited._finished = tuple(list(token))
            elif reason == 'pan':
                capture.return_value = ()
            elif reason == 'control':
                modal.return_value = True
            elif reason == 'switch':
                photo.uid = 'blue'
            else:
                edited._cancel()
            assert edited._after_paint() is None and commit in scheduled and not commit.called, reason
            capture.return_value = (view,)
            modal.return_value = False
            photo.uid = 'red'
        edited._post(scene)
        cache._draw()
        assert edited._after_paint() is None and commit not in scheduled
        commit.assert_called_once_with()
        wake.assert_called_once_with()
    print('PASS first Fit paint before prepared commit, busy, token identity, navigation and undo')


check_prepared_fit()
