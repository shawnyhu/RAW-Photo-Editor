# SPDX-License-Identifier: GPL-3.0-or-later
"""Check native Fit dwell, priority, invalidation and resource limits in Blender."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import bpy

if 'bl_ext.user_default.raw_photo_editor' in bpy.context.preferences.addons:
    from bl_ext.user_default.raw_photo_editor import adaptive_preview as engine
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from blender_raw import adaptive_preview as engine

resolution = engine.viewer_resolution


def policy():
    canvas = resolution.IdleCanvas()
    scene = Obj(as_pointer=lambda: 1, session_uid=2)
    photo = Obj(uid='active', scene=scene, decode_key='proxy', image=Obj(size=(1024, 683)))
    views = (Obj(zoom=.7, detail_visible=True),)
    window = Obj(scene=scene, workspace={'blender_raw_workspace': True})
    ui = Obj(app=Obj(background=False), context=Obj(window_manager=Obj(windows=[window])))
    token = (1, photo.uid, 'stack', 'proxy')

    def choose(now, limit=None, busy=False, interacting=False):
        return canvas.choose(photo, views, 6000, limit, now, busy, interacting)

    with (patch.object(resolution, 'bpy', ui),
          patch.object(resolution.focus_memory, 'available', return_value=8 << 30) as memory,
          patch.object(resolution, 'disk_usage', return_value=Obj(free=10 << 30)) as disk,
          patch.object(resolution.catalog, 'cache_dir', return_value=Path('.')),
          patch.object(resolution.catalog, 'request', return_value={'key': 'proxy'}) as req,
          patch.object(resolution.edited_preview, '_settled', token),
          patch.object(resolution.edited_preview, '_signature', return_value=token) as current):
        assert choose(0.) == (None, False)
        assert choose(.4) == (None, False)
        assert choose(.6, interacting=True) == (None, False)
        assert choose(.7) == (None, False)
        views = (Obj(zoom=.75, detail_visible=True),)
        assert choose(1.3) == (None, False)
        assert choose(1.9, busy=True) == (0, True)
        canvas.prepared = photo.uid, photo.decode_key
        assert choose(2., busy=True) == (None, False)
        assert choose(2.1) == (0, True)
        # A new compositor completion with equal data starts a new dwell.
        resolution.edited_preview._settled = tuple(list(token))
        assert choose(2.2) == (None, False)
        current.return_value = (1, photo.uid, 'edited', 'proxy')
        assert choose(3.) == (None, False)
        current.return_value = token
        req.return_value = {'key': 'new original'}
        assert choose(7.) == (None, False)
        req.return_value = {'key': 'proxy'}
        disk.return_value.free = 10 << 20
        assert choose(11.) == (None, False)
        disk.return_value.free = 10 << 30
        memory.return_value = 900 << 20
        assert choose(15.) == (None, False)
        assert choose(16., 0) == (0, False)
        assert choose(16., 2560) == (2560, False)
        memory.return_value = 8 << 30
        assert choose(18.) == (None, False)
        assert choose(18.6) == (0, True)
        photo.image.size = (6000, 4000)
        assert choose(19., 1024) == (None, False)
        assert choose(23., 1024) == (None, False)
        memory.return_value = 0
        assert choose(26., 1024) == (1024, False)
        memory.return_value = 8 << 30
        photo.image.size = (1024, 683)
        assert choose(27.) == choose(28.) == (None, False)
        assert choose(28., 0) == (0, False)
        canvas.reset()
        assert choose(28.) == (None, False)
        assert choose(29.) == (0, True)
        canvas.reset()
        assert choose(31., busy=True) == (None, False)
        assert choose(31.15, busy=True) == (0, True)
        canvas.prepared = photo.uid, photo.decode_key
        canvas.prepared_view = views
        resolution.edited_preview._settled = tuple(list(token))
        assert choose(32., busy=True) == (None, False)
        resolution.edited_preview._settled = tuple(list(token))
        assert choose(32.04) == (0, True)
        assert canvas.prepared_view is None
        # A camera change still blocks promotion after the worker was ready.
        canvas.prepared_view = views
        req.return_value = {'key': 'other'}
        assert choose(32.06) == (None, False)
        window.workspace.clear()
        photo.image.size = (6000, 4000)
        assert choose(29., 1024) == (1024, False)
    print('PASS automatic native view, no idle bounce, graph and source validation, low memory and disk')


def changed_source(folder):
    from importlib import import_module
    jobs = import_module('.jobs', engine.__package__)
    source = folder / 'original.jpg'
    source.write_bytes(b'original')
    expected = folder / 'full.exr'
    req = dict(mode='preview', source=str(source), output=str(expected))
    process = Mock(returncode=0)
    process.poll.return_value = 0
    with (patch.object(jobs, '_start', return_value=(process, Mock())),
          patch.object(engine, '_worker', None), patch.object(engine, '_fresh', None)):
        engine._worker = engine._start_decode('photo', req, 0.)
        stage = Path(engine._worker.staging.name)
        (stage / 'preview.exr').write_bytes(b'output')
        source.write_bytes(b'replaced file')
        assert engine._poll(1.)
        assert not stage.exists() and not expected.exists() and not engine._fresh
    print('PASS source replaced during full read cannot publish to shared cache')


policy()
with TemporaryDirectory() as folder:
    changed_source(Path(folder))
