# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the early detail and Reader handoff without a window or GPU.

blender -b --offline-mode --python-exit-code 1 -P tests/staged_detail.py
"""
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    adaptive_preview as adaptive, catalog, film_node, film_preview, jobs,
    preview_guard, preview_view, viewport_tile as tile,
)


class ID(dict):
    """Stand in for the subset of custom properties and RNA used by the probe."""
    def __init__(self, **attributes):
        super().__init__()
        self.__dict__.update(attributes)

    def __bool__(self):
        return True


@contextmanager
def fixture(folder):
    source, full = folder / 'source.jpg', folder / 'full.exr'
    fit = ID(size=(384, 256), session_uid=1, has_data=True, filepath=str(folder / 'fit.exr'), library=None)
    fit.update(photo_editor_source_edge=768, photo_editor_preview_limit=384)
    render = Obj(resolution_x=384, resolution_y=256)
    scene = ID(session_uid=4, frame_current_final=1, render=render)
    scene[adaptive.compositor.PHOTO_TAG] = 'photo'
    photo = Obj(scene=scene, image=fit, uid='photo', decode_key='fit', packed=False)
    developer = ID(auto_exposure='AS_SHOT', photo_uid=photo.uid, error='')
    film = ID(status='Ready', bl_idname=film_node.FILM_TYPE, id_data=scene, instance_uid='film')
    last = ID(session_uid=3, size=fit.size, packed_file=None, filepath=str(folder / 'scan.exr'), library=None)
    last['photo_editor_decode_cache'] = 'scan'
    film[film_preview._stamp_key(film)] = 'fit:scan'
    view = preview_view.ViewerSnapshot((4, 2, 3, 4, 5, 6), 96, 64, 2., 384, 256, (.5, .5))
    reader = dict(key='full', settings={'camera_input': 'IMAGE'}, source=str(source), output=str(full))
    requests = [(None, reader), (developer, reader.copy())]
    worker = Obj(folder=folder, process=Mock())
    worker.process.poll.return_value = None
    state = Obj(photo=photo, film=film, developer=developer, requests=requests, view=view,
                source=source, full=full, exposure=.25, signature='fit', inbox=folder / 'detail.json')
    with (patch.object(tile, 'sys', Obj(platform='darwin')),
          patch.object(tile, '_stack', side_effect=lambda _: (film, photo.image, state.exposure, 'auto')),
          patch.object(tile, '_redraw'),
          patch.object(catalog, 'request', return_value={'key': 'fit'}),
          patch.object(film_node, 'recipe', return_value={'grain': True, 'grain_model': 1}),
          patch.object(film_preview, '_result_image', return_value=last),
          patch.object(film_preview, '_signature', side_effect=lambda *_: ((state.signature, True), False)),
          patch.object(film_preview, '_recent_results', {}),
          patch.object(film_preview, 'warm_session', return_value=worker),
          patch.object(jobs, '_start', side_effect=AssertionError('Unexpected child'))):
        try:
            yield state
        finally:
            tile.clear()
            state.inbox.unlink(missing_ok=True)


def start(s):
    assert tile.stage(s.photo, [s.view], s.requests)
    assert tile.staged() and adaptive.running()
    request = json.loads(s.inbox.read_text())
    s.inbox.unlink()  # Simulate the serial worker taking the request.
    assert request['source'] == str(s.full.resolve()) and request['exposure'] == s.exposure
    assert request['plan']['size'] == [768, 512] and s.photo.image.size == (384, 256)
    return tile._detail


def bind(s):
    s.photo.image = ID(size=(768, 512), session_uid=2, filepath=str(s.full), library=None)
    s.photo.scene.render.resolution_x, s.photo.scene.render.resolution_y = s.photo.image.size
    s.signature = s.photo.decode_key = 'full'
    preview_guard.invalidate_focus()  # The normal Reader rebind updates Developer metering.
    tile.request(s.photo.scene, [s.view])
    assert not tile.staged()


def admission(s):
    def refused():
        assert not tile.stage(s.photo, [s.view], s.requests)
        assert not tile.active() and not s.inbox.exists()

    for mode in ('SMART', 'GLOBAL', 'CENTER'):
        with patch.object(s.developer, 'auto_exposure', mode):
            refused()
    with patch.dict(s.requests[1][1], key='other'):
        refused()
    with patch.object(s, 'signature', 'changed-before-fit'):
        refused()
    with patch.object(s.photo, 'packed', True):
        refused()
    with patch.object(tile, 'sys', Obj(platform='win32')):
        refused()
    with patch.object(s, 'view', replace(s.view, detail_visible=False)):
        refused()
    assert not tile.stage(s.photo, [s.view, s.view], s.requests)
    print('PASS automatic exposure, split recipes, stale Fit and unsupported view guards')


def raw_handoff(folder):
    for platform in ('darwin', 'win32'):
        with fixture(folder) as s, patch.object(tile, 'sys', Obj(platform=platform)):
            settings = dict(camera_input='AUTO', white_balance='CAMERA', look='NONE', preview=False)
            s.requests[0][1]['settings'] = settings
            s.requests[1][1]['settings'] = settings.copy()
            for change in (dict(camera_input='APPLE'), dict(white_balance='AUTO'), dict(look='LUT'),
                           dict(preview=True), dict(preview_limit=384)):
                with patch.dict(settings, change), patch.dict(s.requests[1][1]['settings'], change):
                    assert not tile.stage(s.photo, [s.view], s.requests)
            with patch.dict(s.requests[1][1]['settings'], white_balance='DAYLIGHT'):
                assert not tile.stage(s.photo, [s.view], s.requests)
            old = start(s)
            assert tile.wait_for_paint(old.started + 3.) == (platform == 'win32')
            assert not tile.wait_for_paint(old.started + 10.)
            with patch.object(old, 'pending', None):
                assert not tile.wait_for_paint(old.started + 3.)  # no draw or live request
            bind(s)
            assert tile._detail is old and not s.inbox.exists()
    print('PASS shared full LibRaw decode on Mac and Windows, no proxy or separate WB')


def display_modes():
    image = Obj(type='COMPOSITING', use_view_as_render=True)
    space = Obj(mode='VIEW', image=image, show_repeat=False, display_channels='COLOR_ALPHA')
    assert preview_view.detail_visible(space)
    for attr, value in (('show_repeat', True), ('display_channels', 'ALPHA'), ('mode', 'PAINT')):
        with patch.object(space, attr, value):
            assert not preview_view.detail_visible(space)
    with patch.object(image, 'use_view_as_render', False):
        assert not preview_view.detail_visible(space)
    print('PASS disabled overlay for channels, tiling, painting and non-rendered display')


def header(s):
    # The Reader still has Fit dimensions. Keep Fit reachable from the
    # header while the requested 1:1 detail is displayed above that image.
    image = Obj(type='COMPOSITING', size=s.view.size, has_data=True)
    space = Obj(mode='VIEW', image=image, zoom_percentage=s.view.zoom * 100.)
    context = Obj(scene=s.photo.scene, space_data=space, workspace=None)
    owner = Mock()
    with patch.object(catalog, 'library', return_value=Obj(active_index=0, photos=[s.photo])):
        adaptive._draw_header(owner, context)
    row = owner.layout.row.return_value
    assert row.enabled is True and row.operator.call_args.kwargs['text'] == 'Fit'
    assert row.label.called


def handoff(s):
    detail = start(s)
    header(s)
    assert tile.wait_for_paint(detail.started) and not tile.wait_for_paint(detail.started + 3)
    pending = detail.pending
    x, y, right, top = pending.box
    pixels = np.full((top-y, right-x, 4), .25, dtype=np.float32)
    np.save(pending.path, pixels)
    tile.poll(s.photo.scene, [s.view])
    assert detail.tiles == [pending] and not detail.pending
    np.testing.assert_array_equal(pending.pixels, pixels.ravel())
    # Keep a held pan alive past the preview deadline. A reset of the
    # zoom intent here would drop the tile on the next scheduler tick.
    intent = (s.photo.scene.session_uid, s.photo.uid, s.photo.decode_key, 0)
    with (patch.object(adaptive, '_intent', intent), patch.object(adaptive, '_modal', return_value=True),
          patch.object(adaptive, '_visible', return_value=s.photo),
          patch.object(preview_view, 'capture_views', return_value=[s.view])):
        for dt in (3., 4.):
            adaptive._update(detail.started + dt, True)
            assert adaptive._intent == intent and tile._detail is detail
    bind(s)
    assert tile._detail is detail and not s.inbox.exists() and not detail.invalidated()
    tile.poll(s.photo.scene, [s.view])
    assert tile.active() and detail.tiles[0] is pending
    preview_guard.invalidate_focus()
    tile.during_composite()
    assert not tile.active() and not pending.path.exists()
    print('PASS Fit header, exact pending pixels, deadline, held pan, one submission, handoff and grade change')


def replace_file(path):
    other = path.with_suffix('.new')
    other.write_bytes(path.read_bytes())
    other.replace(path)


def invalidation(folder):
    for change in ('source', 'full', 'signature', 'exposure', 'visibility', 'zoom'):
        with fixture(folder) as s:
            detail = start(s)
            if change in ('source', 'full'):
                replace_file(getattr(s, change))
            elif change == 'signature':
                s.signature = 'edited'
            elif change == 'exposure':
                s.exposure += 1
            elif change == 'visibility':
                s.view = replace(s.view, detail_visible=False)
            else:
                s.view = replace(s.view, zoom=.25)
            tile.poll(s.photo.scene, [s.view])
            assert not tile.active() and not detail.slot.exists(), change
    for change in ('source', 'full', 'exposure', 'recalled'):
        with fixture(folder) as s:
            old = start(s)
            if change in ('source', 'full'):
                replace_file(getattr(s, change))
            elif change == 'exposure':
                s.exposure += 1
            else:
                film_preview._recent_results[old.key, 'full'] = 'cached'
            bind(s)
            assert tile._detail is not old and not old.slot.exists(), change
            if change == 'recalled':
                assert not tile.active() and not s.inbox.exists()
    print('PASS replaced original and EXR, graph edit, Fit, changed exposure and cached full scan')


with TemporaryDirectory() as root:
    folder = Path(root)
    assert oiio.ImageBuf(np.zeros((512, 768, 3), np.float32)).write(str(folder / 'full.exr'), oiio.FLOAT)
    assert oiio.ImageBuf(np.zeros((512, 768, 3), np.uint8)).write(str(folder / 'source.jpg'))
    with fixture(folder) as state:
        admission(state)
        handoff(state)
    raw_handoff(folder)
    display_modes()
    invalidation(folder)
print('STAGED_DETAIL_PASS')
