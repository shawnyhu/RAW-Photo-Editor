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


class ID(dict):
    def __init__(self, uid, key, value):
        super().__init__({key: value})
        self.session_uid = uid


def visibility():
    # No image pixels, dimensions or GPU objects exist in this fixture.
    window = NS(as_pointer=lambda: 1)
    region = NS(as_pointer=lambda: 2, type='WINDOW', tag_redraw=Mock())
    header = NS(as_pointer=lambda: 3, type='HEADER', tag_redraw=Mock())
    window.screen = NS(areas=[NS(type='IMAGE_EDITOR', regions=[header, region])])
    scene = ID(101, hud.compositor.PHOTO_TAG, 'current')
    scene.compositor_effects = [
        NS(node_group=ID(i, hud.native_effects.KIND_TAG, kind), enable_for_preview=True)
        for i, kind in [(4, hud.retouch_node.TYPE), (5, hud.film_preview.film_node.FILM_TYPE)]]
    space = NS(type='IMAGE_EDITOR', mode='VIEW', image=NS(type='COMPOSITING'))
    context = NS(window=window, window_manager=NS(windows=[window]), region=region, scene=scene,
                 space_data=space, workspace={'blender_raw_workspace': True})
    app = NS(timers=bpy.app.timers, is_job_running=Mock(return_value=False))
    with ExitStack() as stack:
        def replace(module, name, value):
            return stack.enter_context(patch.object(module, name, value, create=True))
        replace(hud, 'bpy', NS(app=app, context=context))
        paint = replace(hud, '_paint', Mock())
        clock = replace(hud, 'monotonic', Mock(return_value=10.))
        tiles = replace(hud.viewport_tile, 'progress', Mock(return_value=None))
        replace(hud.jobs, '_pending', {('other', 'preview'): 0})
        replace(hud.jobs, '_active', {('current', 'thumb'): ()})
        replace(hud.jobs, 'export_running', Mock(return_value=False))
        replace(hud.edited_preview, 'awaiting_viewer', Mock(return_value=True))
        replace(hud.adaptive_preview, '_worker', None)
        replace(hud.film_preview, '_job', None)
        replace(hud.film_preview, '_mask_job', None)
        stack.callback(hud._reset)

        hud._draw()
        assert not paint.called and not hud._sessions
        space.image = None
        hud.jobs._pending['current', 'preview'] = 1
        hud._draw()
        assert paint.call_args.args[1:] == ('Raw Reader', 0., None)
        assert bpy.app.timers.is_registered(hud._pulse)
        assert hud._pulse() == hud._INTERVAL
        hud._pulse()  # one outstanding redraw until the region paints
        region.tag_redraw.assert_called_once()
        header.tag_redraw.assert_not_called()

        space.image = NS(type='COMPOSITING')
        del hud.jobs._pending['current', 'preview']
        hud.jobs._active['current', 'developer', 4, 6] = ()
        clock.return_value = 10.5
        hud._draw()
        assert paint.call_args.args[1:] == ('Raw Developer', .5, None)
        hud.jobs._active.clear()

        work = NS(uid='current', cancelled=False, speculative=True, developer=False, intent=(101, 'current'))
        hud.adaptive_preview._worker = work
        assert not hud._stage(context)
        work.speculative = False
        assert hud._stage(context) == ('Raw Reader', None)
        work.developer = True
        assert hud._stage(context) == ('Raw Developer', None)
        work.cancelled = True
        assert not hud._stage(context)
        job = NS(key=(5, 'film'), switch_requested=False, cancelled=False)
        mask = NS(key=(4, 'mask'), switch_requested=False, cancelled=False)
        hud.film_preview._job, hud.film_preview._mask_job = job, mask
        assert hud._stage(context) == ('Retouch + Film Simulation', None)
        mask.cancelled = True
        tiles.return_value = (1, 4)
        assert hud._stage(context) == ('Film Simulation', (1, 4))
        tiles.return_value = (4, 4)
        assert hud._stage(context) == ('Film Simulation', None)
        job.switch_requested = True
        assert not hud._stage(context)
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


assert bpy.app.background and hud._handle is None and not hud._sessions
coverage()
visibility()
print('PASS preview progress: ownership, stage, clock, tile coverage, redraw isolation and cleanup')
