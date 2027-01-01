# SPDX-License-Identifier: GPL-3.0-or-later
"""blender -b --offline-mode --python-exit-code 1 -P tests/preview_progress.py"""
from contextlib import ExitStack
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import bpy

from bl_ext.user_default.raw_photo_editor import preview_progress as hud


def coverage():
    session = hud._Session((8, 1), 0.)
    assert session.fraction(0., (0, 4)) == 0.
    assert session.fraction(.1, (1, 4)) == 0.
    half = session.fraction(.19, (1, 4))
    assert 0 < half < .25
    assert session.fraction(.19, (2, 4)) == half
    assert session.fraction(.6, (2, 4)) == .5
    assert session.fraction(.7, (1, 4)) == .25
    assert session.fraction(.8, (1, 7)) == 1 / 7
    assert session.fraction(1., None) == 0.


def cadence():
    s = hud._Session((4, 3), 100.)
    s.painted(100.)
    assert not s.needs_redraw(100.01)
    s.painted(100.02)  # zoom painted without a timer
    assert not s.needs_redraw(100.03)
    assert s.needs_redraw(100.05) and not s.needs_redraw(100.08)
    s.painted(100.09)
    assert not s.needs_redraw(100.25)  # presentation delayed the timer
    assert s.interval == .20
    assert not s.needs_redraw(100.29)
    for n in range(10):
        now = 101. + n
        assert s.needs_redraw(now)
        s.painted(now + .006)
        s.needs_redraw(now + .026)
        if s.interval == hud._INTERVAL:
            break
    assert s.interval == hud._INTERVAL
    assert s.needs_redraw(120.) and not s.needs_redraw(120.9)
    assert s.needs_redraw(121.1) and s.started == 100.
    header = hud._Session((4, 5), 130., split=True)
    assert header.needs_redraw(130.)
    header.painted(130.001)
    assert not header.needs_redraw(130.008)  # early wake for another editor
    assert header.needs_redraw(130.026)
    header.painted(130.027)
    assert header.needs_redraw(130.106)  # 80 ms display should not skip every other turn


class ID(dict):
    def __init__(self, uid, key, value):
        super().__init__({key: value})
        self.session_uid = uid


def launch(scene, root, kind, *, nested=False):
    preview = hud.film_preview
    key = (99 if nested else root, kind)
    parents = (NS(id_data=NS(session_uid=root)),) if nested else ()
    active = {key: (scene, NS(bl_idname=kind), parents)}
    job = preview.PreviewJob(key, None, None, None)
    with (patch.object(preview, '_pending', {key: 0.}),
          patch.object(preview, '_start', return_value=job)):
        assert preview._launch(key, active) is job
    assert job.activity == (scene.session_uid, root, kind) and not job.owner_scene
    return job


def editor(header_height=0):
    # No image pixels, dimensions or GPU objects exist in this fixture.
    window = NS(as_pointer=lambda: 1)
    region = NS(as_pointer=lambda: 2, type='WINDOW', x=0, y=0, width=600, height=400, tag_redraw=Mock())
    header = NS(as_pointer=lambda: 3, type='HEADER', x=0, y=region.height,
                width=region.width, height=header_height, tag_redraw=Mock())
    area = NS(type='IMAGE_EDITOR', regions=[header, region])
    window.screen = NS(areas=[area])
    scene = ID(101, hud.compositor.PHOTO_TAG, 'current')
    scene.compositor_effects = [
        NS(node_group=NS(session_uid=i), enable_for_preview=True) for i in (4, 5)]
    space = NS(type='IMAGE_EDITOR', mode='VIEW', image=NS(type='COMPOSITING'))
    return NS(window=window, window_manager=NS(windows=[window]), area=area, region=region, scene=scene,
              space_data=space, workspace={'blender_raw_workspace': True},
              preferences=NS(system=NS(ui_scale=1.)))


def visibility():
    context = editor()
    window, scene, space = context.window, context.scene, context.space_data
    header, region = context.area.regions
    app = NS(timers=bpy.app.timers, is_job_running=Mock(return_value=False))
    with ExitStack() as stack:
        def replace(module, name, value):
            return stack.enter_context(patch.object(module, name, value, create=True))
        replace(hud, 'bpy', NS(app=app, context=context))
        paint = replace(hud, '_paint', Mock())
        caption = replace(hud, '_caption', Mock())
        clock = replace(hud, 'monotonic', Mock(return_value=10.))
        tiles = replace(hud.viewport_tile, 'progress', Mock(return_value=None))
        replace(hud.jobs, '_pending', {('other', 'preview'): 0})
        running = NS(returncode=None), None, {}
        replace(hud.jobs, '_active', {('current', 'thumb'): running})
        replace(hud.jobs, 'export_running', Mock(return_value=False))
        replace(hud.edited_preview, 'awaiting_viewer', Mock(return_value=True))
        replace(hud.adaptive_preview, '_worker', None)
        replace(hud.adaptive_preview, '_intent', None)
        replace(hud.adaptive_preview, '_swap', None)
        replace(hud.smart_preview, '_pending', {})
        replace(hud.smart_preview, '_running', None)
        replace(hud.film_preview, '_pending', {})
        replace(hud.film_preview, '_job', None)
        replace(hud.film_preview, '_mask_job', None)
        stack.callback(hud._reset)

        hud._draw()
        assert not paint.called and not hud._sessions
        space.image = None
        hud.jobs._pending['current', 'preview'] = 1
        hud._draw()
        assert paint.call_args.args[1:] == ('Preparing preview', 0., None)
        assert caption.call_args.args[1:] == ('Preparing preview', 0., None)
        hud.jobs._active['current', 'preview'] = running
        assert hud._stage(context) == ('Raw Reader', None)
        assert bpy.app.timers.is_registered(hud._pulse)
        clock.return_value = 10.03
        assert hud._pulse() == hud._INTERVAL
        hud._pulse()  # one outstanding redraw until the region paints
        region.tag_redraw.assert_called_once()
        header.tag_redraw.assert_not_called()

        space.image = NS(type='COMPOSITING')
        hud.jobs._active['current', 'developer', 4, 6] = running
        assert hud._stage(context) == ('Reader + Developer', None)
        hud.jobs._active['current', 'preview'] = NS(returncode=0), None, {}
        # A queued Reader and held result cannot obscure an active Developer.
        clock.return_value = 10.5
        hud._draw()
        assert paint.call_args.args[1:] == ('Raw Developer', .5, None)
        hud.jobs._active.clear()
        hud.jobs._pending.clear()

        work = NS(uid='current', cancelled=False, speculative=True, developer=False, intent=(101, 'current'))
        hud.adaptive_preview._worker = work
        assert not hud._stage(context)
        work.speculative = False
        assert hud._stage(context) == ('Raw Reader', None)
        work.developer = True
        assert hud._stage(context) == ('Raw Developer', None)
        work.cancelled = True
        assert not hud._stage(context)
        work.cancelled, work.intent = False, (102, 'current')
        assert not hud._stage(context)
        work.cancelled = True

        # The Custom Compositor owns a nested Retouch. Its tree's type
        # cannot determine which node is processing.
        job = launch(scene, 5, hud.film_preview.film_node.FILM_TYPE)
        mask = launch(scene, 4, hud.retouch_node.TYPE, nested=True)
        hud.film_preview._job, hud.film_preview._mask_job = job, mask
        assert hud._stage(context) == ('Retouch + Film', None)
        scene.compositor_effects[1].enable_for_preview = False
        assert hud._stage(context) == ('Retouch', None)
        scene.compositor_effects[1].enable_for_preview = True
        scene.session_uid = 102
        assert not hud._stage(context)
        scene.session_uid = 101
        mask.cancelled = True
        work.intent, work.developer, work.cancelled = (101, 'current'), False, False
        assert hud._stage(context) == ('Reader + Film', None)
        tiles.return_value = (1, 4)
        assert hud._stage(context) == ('Film + Reader', (1, 4))
        mask.cancelled = False
        assert hud._stage(context) == ('Film+Reader+Retouch', (1, 4))
        work.cancelled = mask.cancelled = True
        hud.jobs._pending['current', 'preview'] = 1
        assert hud._stage(context) == ('Film Simulation', (1, 4))
        hud.jobs._pending.clear()
        tiles.return_value = (4, 4)
        assert hud._stage(context) == ('Film Simulation', None)
        job.retire_at = 17.
        assert not hud._stage(context)
        job.retire_at = 0.
        job.switch_requested = True
        assert not hud._stage(context)

        # A brief wait between successive jobs keeps the original clock.
        hud.film_preview._pending[job.key] = 15.
        clock.return_value = 11.
        hud._draw()
        assert paint.call_args.args[1:] == ('Preparing preview', 1., None)
        hud.film_preview._pending.clear()
        hud.smart_preview._pending[4, 'meter'] = 'here'
        hud.smart_preview._running = ('elsewhere',)
        assert hud._stage(context) == ('Preparing preview', None)
        hud.smart_preview._running = ('here',)
        assert hud._stage(context) == ('Raw Developer', None)
        hud.smart_preview._pending.clear()
        assert not hud._stage(context)
        hud.adaptive_preview._intent = 101, 'current', 'decode', 0
        with patch.object(hud.adaptive_preview, 'wants_decode', return_value=True):
            assert hud._stage(context) == ('Preparing preview', None)
        hud.adaptive_preview._intent = None
        app.is_job_running.side_effect = lambda key: key == 'COMPOSITE'
        assert hud._stage(context) == ('Compositing', None)
        context.window_manager.windows.append(NS())
        assert not hud._stage(context)
        context.window_manager.windows.pop()
        scene.session_uid = 102
        clock.return_value = 16.
        hud._draw()
        assert paint.call_args.args[1:] == ('Compositing', 0., None)
        hud.jobs.export_running.return_value = True
        hud._draw()
        assert not hud._sessions and hud._pulse() is None
        hud.jobs.export_running.return_value = False
        hud._draw()
        window.screen.areas.clear()
        assert hud._pulse() is None and not hud._sessions
        hud._reset()
        assert not bpy.app.timers.is_registered(hud._pulse)
        space.image.type = 'IMAGE'
        assert not hud._stage(context)


def top_header():
    """Advancing the clock should not force a new image draw on every frame."""
    context = editor(header_height=27)
    header, region = context.area.regions
    app = NS(timers=bpy.app.timers, is_job_running=Mock(return_value=False))
    with (patch.object(hud, 'bpy', NS(app=app, context=context)),
          patch.object(hud, '_paint') as paint, patch.object(hud, '_caption') as caption,
          patch.object(hud, 'monotonic', return_value=20.) as clock,
          patch.object(hud, '_stage', return_value=('Raw Reader', None)) as stage,
          ExitStack() as cleanup):
        cleanup.callback(hud._reset)
        hud._draw()
        caption.assert_called_once_with(context, 'Raw Reader', 0., None)
        paint.assert_not_called()
        with patch.object(context, 'region', header):
            hud._draw_header()
            paint.assert_called_once_with(context, 'Raw Reader', 0., None)
        header.tag_redraw.reset_mock()
        for frame in range(1, 5):
            clock.return_value = 20. + frame * .03
            hud._pulse()
            assert header.tag_redraw.call_count == frame
            with patch.object(context, 'region', header):
                hud._draw_header()
                assert paint.call_count == frame + 1
                assert paint.call_args.args[1:] == ('Raw Reader', clock.return_value - 20., None)
        region.tag_redraw.assert_not_called()
        caption.assert_called_once()

        # Navigation can repaint the header between pulses. Reuse that frame
        # and wake at its deadline without requesting another immediate draw.
        clock.return_value += .02
        with patch.object(context, 'region', header):
            hud._draw_header()
        clock.return_value += .01
        delay = hud._pulse()
        assert abs(delay - .015) < 1e-6 and header.tag_redraw.call_count == 4
        clock.return_value += delay + .0001
        assert hud._pulse() == hud._INTERVAL and header.tag_redraw.call_count == 5
        with patch.object(context, 'region', header):
            hud._draw_header()
        # A late presentation should show the current frame immediately,
        # without repeating the missed animation or redrawing the photograph.
        clock.return_value += .15
        assert hud._pulse() == hud._INTERVAL and header.tag_redraw.call_count == 6
        clock.return_value += .002
        assert hud._pulse() == hud._INTERVAL and header.tag_redraw.call_count == 6
        with patch.object(context, 'region', header):
            hud._draw_header()
        assert paint.call_args.args[1:] == ('Raw Reader', clock.return_value - 20., None)
        region.tag_redraw.assert_not_called()

        # A node transition updates the caption once without resetting time.
        stage.return_value = 'Film Simulation', (0, 5)
        clock.return_value += .03
        hud._pulse()
        with patch.object(context, 'region', header):
            hud._draw_header()
        stage.return_value = 'Film Simulation', (1, 5)
        clock.return_value += .03
        hud._pulse()
        with patch.object(context, 'region', header):
            hud._draw_header()
        region.tag_redraw.assert_called_once()
        hud._draw()
        assert caption.call_count == 2
        assert caption.call_args.args[1:] == ('Film Simulation', clock.return_value - 20., (1, 5))

        # A native pass can take many seconds. Its moving track does
        # not need to re-render the photo on each whole second.
        job = NS(scan=NS(size=(6048, 4032)), owner_scene=context.scene.session_uid,
                 cancelled=False, switch_requested=False, retire_at=0.)
        with patch.object(hud.film_preview, '_job', job):
            hud._draw()
            assert next(iter(hud._sessions.values())).caption[1] == '6048×4032'
            region.tag_redraw.reset_mock()
            with patch.object(context, 'region', header):
                for _ in range(3):
                    clock.return_value += 1.01
                    hud._pulse()
                    hud._draw_header()
                region.tag_redraw.assert_not_called()
                job.cancelled = True
                hud._draw_header()
                region.tag_redraw.assert_called_once()
            hud._draw()  # Consume the pending caption change.
        # Completion must clear the last caption even if the Viewer is idle.
        region.tag_redraw.reset_mock()
        stage.return_value = None
        clock.return_value += .03
        hud._pulse()
        with patch.object(context, 'region', header):
            hud._draw_header()
        region.tag_redraw.assert_called_once()
        hud._draw()
        assert caption.call_count == 4 and not hud._sessions and hud._pulse() is None


assert bpy.app.background and hud._handle is None and not hud._sessions
coverage()
cadence()
visibility()
top_header()
print('PASS preview progress: ownership, stage, clock, tile coverage, redraw isolation and cleanup')
