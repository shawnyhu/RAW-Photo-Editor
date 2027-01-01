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


def viewer_size():
    """Space.zoom sees the new buffer even when View2D still shows the old Fit."""
    preview = engine.preview_view
    old, new = (1024, 683), (3600, 2400)
    render = Obj(resolution_x=new[0], resolution_y=new[1], resolution_percentage=100)
    scene = Obj(render=render)
    image = Obj(type='COMPOSITING', has_data=True, size=old)
    space = Obj(mode='VIEW', image=image, zoom_percentage=125.)
    region = Obj(width=973, height=707, type='WINDOW', view2d=None)
    header = Obj(type='HEADER')
    area = Obj(type='IMAGE_EDITOR', spaces=Obj(active=space), regions=[header, region])

    def geometry(buffer, drawn=old, zoom=.65, mask=None):
        # Model ED_space_image_get_zoom independently from the pending zoom setter.
        w, h = drawn[0] * zoom, drawn[1] * zoom
        mw, mh = mask or (region.width, region.height)

        def project(x, y, *, clip):
            x, y = (x - .6) * w + mw / 2, (y - .4) * h + mh / 2
            if clip and not (0 <= x <= mw and 0 <= y <= mh):
                return (12000, 12000)
            return int(x), int(y)

        region.view2d = Obj(region_to_view=lambda x, y: (.6 + (x - mw / 2) / w,
                                                       .4 + (y - mh / 2) / h),
                            view_to_region=project)
        space.zoom = region.width / mw * w / buffer[0], region.height / mh * h / buffer[1]

    with patch.object(preview, '_read_size', wraps=preview._read_size) as read:
        def fallback():
            read.reset_mock()
            assert preview.viewer_size(scene, area, region) == image.size
            read.assert_called_once_with(image)

        for drawn in old, new:
            geometry(new, drawn)
            assert preview.viewer_size(scene, area, region) == new
            assert preview.viewer_size(scene, area) == new
        read.assert_not_called()
        for buffer in old, (3599, 2400), (3600, 2401), (256, 256):
            geometry(buffer)
            fallback()
        # During header layout, ED_space_image_get_zoom uses winrct, but
        # region_to_view uses the previous mask until the main region draws.
        # The old extent can exactly cancel a changed buffer on either axis.
        with patch.multiple(render, resolution_x=973, resolution_y=707):
            for width, height in ((974, 707), (972, 707), (973, 708), (973, 706)):
                with (patch.multiple(region, width=width, height=height),
                      patch.object(image, 'size', (width, height))):
                    geometry(image.size, mask=(973, 707))
                    fallback()
        # Even perfect agreement is unsafe at Blender's missing-buffer size
        # or at extreme zoom, where float32 precision can obscure a pixel.
        for w, h in (256, 256), (641, 256):
            with patch.multiple(render, resolution_x=w, resolution_y=h):
                geometry((w, h))
                fallback()
        geometry(new, new, 512.)
        fallback()
        geometry(new)
        zx, zy = space.zoom
        for owner, attr, value in (
                (space, 'zoom', None), (space, 'zoom', (zx, None)),
                (space, 'zoom', (float('nan'), zy)), (space, 'zoom', (zx, 0.)),
                (space, 'zoom', (float('inf'), zy)), (space, 'mode', 'PAINT'),
                (image, 'type', 'IMAGE'), (image, 'has_data', False),
                (render, 'resolution_percentage', 50), (region, 'type', 'HEADER'),
                (region, 'width', 1), (region, 'height', 1), (region, 'view2d', None)):
            with patch.object(owner, attr, value):
                fallback()
        with patch.object(area, 'regions', [header]):
            read.reset_mock()
            assert preview.viewer_size(scene, area) == image.size
            read.assert_called_once_with(image)
    print('PASS live Viewer size across stale Fit and guarded fallback to Image.size')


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
        def decoded(t):
            return canvas.choose(photo, views, 6000, None, t, False, False, decoded=True)

        assert decoded(0.) == (None, False)
        assert decoded(.09) == (None, False)
        assert decoded(.13) == (0, True)
        canvas.reset()
        assert decoded(0.) == (None, False)
        with patch.object(resolution.catalog, 'request', return_value={'key': 'changed'}):
            assert decoded(.13) == (None, False)
        canvas.reset()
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


def native_fit_submission():
    """Only an idle, warm, directly renderable Fit may overlap Reader composition."""
    from importlib import import_module
    film = import_module('.film_preview', engine.__package__)
    tile = engine.viewport_tile
    render = Obj(resolution_x=3600, resolution_y=2400, resolution_percentage=100)
    cards = [Obj(node_group=object(), enable_for_preview=True) for _ in range(6)]
    scene = Obj(session_uid=12, render=render, compositor_effects=cards, get=lambda key: 'photo')
    view = Obj(key=(12, 11, 10, 9, 8, 7), zoom=.6, detail_visible=True)
    window = Obj(scene=scene, workspace={'blender_raw_workspace': True})
    manager = Obj(windows=[window])
    ui = Obj(app=Obj(background=False), context=Obj(window_manager=manager, scene=scene))
    process = Obj(poll=lambda: None)
    session = Obj(rendered=True, last=99., heavy=False, process=process)

    device = Obj(vulkan_device='NVIDIA GeForce RTX')
    with (patch.object(film, 'sys', Obj(platform='win32')),
          patch.object(film.spektrafilm_engine, 'backend_info', return_value=device),
          patch.multiple(film, bpy=ui, _session=session, _job=None, _mask_job=None,
                         _pending={}, _dragging=set(), _resized={scene.session_uid}),
          patch.object(film, 'time', Obj(monotonic=lambda: 100.)),
          patch.object(resolution.focus_memory, 'available', return_value=8 << 30) as memory,
          patch.object(film.jobs, 'export_running', return_value=False),
          patch.object(film.preview_guard, 'busy', return_value=False),
          patch.object(tile, 'active', return_value=False),
          patch.object(tile, 'staged', return_value=False),
          patch.object(tile, 'fit_ready', return_value=True),
          patch.object(film, '_tick') as tick):
        film.start_native_fit(scene, (view,))
        tick.assert_called_once_with()
        tick.reset_mock()
        software = ('llvmpipe (LLVM 20)', 'Microsoft Basic Render Driver', 'lavapipe', 'SwiftShader', '')
        for adapter in software:
            with patch.object(device, 'vulkan_device', adapter):
                film.start_native_fit(scene, (view,))
            tick.assert_not_called()
        film.start_native_fit(scene, ())
        film.start_native_fit(scene, (view, view))
        tick.assert_not_called()
        # Vary one condition at a time. A rejected hint must never consume
        # the ordinary timer's pending work or launch a cold renderer.
        for owner, name, blocked in (
                (ui.app, 'background', True), (manager, 'windows', [window, window]),
                (window, 'scene', object()), (view, 'detail_visible', False), (view, 'zoom', .96),
                (scene, 'compositor_effects', cards[:-1]), (render, 'resolution_x', 800),
                (render, 'resolution_x', 5001), (film, '_session', None), (session, 'rendered', False),
                (process, 'poll', lambda: 0), (session, 'last', 0.),
                (film, '_session_headroom', lambda scene, size=None: False), (film, '_job', Obj(draft=False)),
                (film, '_mask_job', object()), (film, '_pending', {'film': 101.}),
                (film, '_dragging', {'film'}), (film.jobs, 'export_running', lambda: True),
                (film.preview_guard, 'busy', lambda: True), (tile, 'active', lambda: True),
                (tile, 'staged', lambda: True), (tile, 'fit_ready', lambda view: False),
                (tile, 'fit_ready', Mock(side_effect=ValueError('changed graph')))):
            with patch.object(owner, name, blocked):
                film.start_native_fit(scene, (view,))
                assert not tick.called, (name, blocked)
        # A deferred scan still has the proxy bound. Apply area and memory
        # limits to the incoming Reader, before any live graph is changed.
        detail = Obj(view=view, size=(3600, 2400))
        with (patch.multiple(render, resolution_x=1024, resolution_y=683),
              patch.object(tile, 'fit_ready', side_effect=AssertionError('Fit not yet published'))):
            def accepted(size=detail.size):
                return film._warm_fit(scene, (view,), size)

            def rejected():
                assert not accepted()
                with patch.object(film, '_warm_fit', wraps=film._warm_fit) as gate:
                    token = (1, Path('original.dng'), (), ())
                    assert film.defer_native_fit(scene, object(), detail, token) is False
                    gate.assert_called_once_with(scene, (view,), detail.size, painted=False, deferred_jpeg=False)

            assert accepted() and accepted((2000, 1000)) and accepted((4000, 3000))
            assert not accepted((1999, 1000)) and not accepted((4001, 3000))
            for adapter in (*software, None):
                with patch.object(device, 'vulkan_device', adapter):
                    rejected()
                    assert film._warm_fit(scene, (view,), detail.size, deferred_jpeg=True) == bool(adapter)
                    assert not film._warm_fit(scene, (view,), (4001, 3000), deferred_jpeg=True)
                    assert not film._warm_fit(scene, (view,), (1999, 1000), deferred_jpeg=True)
                    with patch.object(film.preview_guard, 'busy', lambda: True):
                        assert not film._warm_fit(scene, (view,), detail.size, deferred_jpeg=True)
            with patch.object(film.sys, 'platform', 'darwin'), patch.object(device, 'vulkan_device', ''):
                assert accepted()
            with patch.object(film, '_pending', {'film': 101.}):
                rejected()
            with patch.object(film, '_job', Obj(draft=False)):
                rejected()
            memory.return_value = 1100 << 20
            assert film._session_headroom(scene)  # Proxy alone would still fit.
            rejected()
            memory.return_value = 8 << 30
            assert accepted()
            tick.assert_not_called()
        with (patch.object(film.sys, 'platform', 'darwin'),
              patch.object(tile, 'active', return_value=True),
              patch.object(tile, 'staged', return_value=True)):
            zoomed = Obj(zoom=6., size=(1024, 683), detail_visible=True)
            def painted(size=(6048, 4032)):
                return film._warm_fit(scene, (zoomed,), size, painted=True)

            assert painted() and painted((6000, 5500))
            assert not painted((6000, 4000)) and not painted((6000, 5501))
            assert not film._warm_fit(scene, (zoomed,), (6048, 4032))
            for owner, name, value in (
                    (film.sys, 'platform', 'win32'), (zoomed, 'zoom', .7),
                    (tile, 'staged', lambda: False), (film, '_job', Obj(draft=False)),
                    (manager, 'windows', [window, window]), (film.jobs, 'export_running', lambda: True),
                    (film.preview_guard, 'busy', lambda: True), (film, '_pending', {'film': 1.}),
                    (session, 'rendered', False), (session, 'last', 0.)):
                with patch.object(owner, name, value):
                    assert not painted(), name
            memory.return_value = (768 << 20) + 6048 * 4032 * 72 - 1
            assert not painted()
            memory.return_value += 1
            assert painted()
            memory.return_value = 8 << 30
            print('PASS only large painted zoom retains Fit during a warm Mac scan')
        print('PASS deferred Fit uses original size and memory, software Vulkan only for the verified JPEG path')
        assert film._resized == {scene.session_uid}
        assert film._session is session
        pending = Obj(owner_scene=scene.session_uid, scan=object(), early_fit=False)
        tick.side_effect = lambda: setattr(film, '_job', pending)
        with patch.object(film.sys, 'platform', 'darwin'), patch.object(device, 'vulkan_device', ''):
            film.start_native_fit(scene, (view,))
        assert pending.early_fit
        tick.assert_called_once_with()
    print('PASS native Fit overlaps Reader only for a warm, idle, visible six-card preview')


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


viewer_size()
policy()
native_fit_submission()
with TemporaryDirectory() as folder:
    changed_source(Path(folder))
