# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --offline-mode --python-exit-code 1 -P tests/cache_buffers.py"""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import catalog


def trim(images, recent, *, live=(), busy=False, background=False):
    # Exercise the UI policy without opening a window or modifying Blender's
    # real cache history. Busy and background passes must not inspect windows.
    api = Obj(data=Obj(images=images), app=Obj(background=background))
    with (patch.object(catalog, 'bpy', api), patch.object(catalog, '_recent_images', recent),
          patch.object(catalog.preview_guard, 'busy', return_value=busy),
          patch.object(catalog, '_visible_images', return_value=set(live)) as visible):
        delay = catalog._trim_cache_buffers()
    assert visible.call_count == int(not busy and not background)
    assert delay == (.25 if busy else None)


def real_images(folder):
    path = folder / 'reader.exr'
    assert oiio.ImageBuf(np.ones((23, 41, 4), dtype='f')).write(str(path), oiio.FLOAT)
    images = []
    try:
        for index in range(8):
            image = bpy.data.images.load(str(path), check_existing=False)
            images.append(image)
            image[catalog._CACHE_KEY] = str(index)
            assert all(image.size) and image.has_data and not image.is_dirty
        old, reader, freed, foreign, fit, film, dirty, active = images
        dirty.pixels[0] = .25
        assert dirty.is_dirty
        freed.buffers_free()
        del foreign[catalog._CACHE_KEY]
        recent = [i.name for i in images]
        recent.insert(-1, 'deleted.exr')
        trim(bpy.data.images, recent, live=[active])
        assert recent == [reader.name, fit.name, film.name, dirty.name, active.name]
        assert not old.has_data and not freed.has_data
        assert all(i.has_data for i in (reader, foreign, fit, film, dirty, active))
    finally:
        for image in images:
            bpy.data.images.remove(image)
    print('PASS stale entries removed without decoding or evicting the previous Reader')


class Buffer:
    """Represent large images without allocating hundreds of MiB."""
    def __init__(self, size=None, *, dirty=False):
        self.dimensions = size
        self.has_data = True
        self.is_dirty = dirty

    def get(self, key):
        assert key == catalog._CACHE_KEY
        return 'cached'

    @property
    def size(self):
        assert self.has_data and self.dimensions is not None
        return self.dimensions

    def buffers_free(self):
        assert self.has_data and not self.is_dirty
        self.has_data = False


def limits():
    # 256 + 112 + 16 MiB fit exactly. Reject the newer 16 MiB + 16 KiB
    # candidate, then keep the Reader in the last slot.
    images = dict(reader=Buffer((1024, 1024)), too_large=Buffer((1025, 1024)),
                  mask=Buffer((3584, 2048)), film=Buffer((4096, 4096)),
                  active=Buffer(), dirty=Buffer(dirty=True))
    recent = list(images)
    trim(images, recent, live=[images['active']])
    assert recent == ['reader', 'mask', 'film', 'active', 'dirty']
    assert not images['too_large'].has_data and all(images[k].has_data for k in recent)

    # Old protected images remain exempt, without evicting newer buffers.
    images = {str(i): Buffer((32, 32), dirty=i == 1) for i in range(8)}
    recent = list(images)
    trim(images, recent, live=[images['0']])
    assert recent == ['0', '1', '3', '4', '5', '6', '7']
    assert [k for k, v in images.items() if not v.has_data] == ['2']
    protected = [Buffer(dirty=True) for _ in range(6)]
    images = dict(enumerate([Buffer((32, 32))] + protected))
    recent = list(images)
    trim(images, recent)
    assert recent == list(range(1, 7)) and all(i.has_data for i in protected) and not images[0].has_data
    print('PASS 384 MiB boundary, five retained slots and protected images')


def guards():
    recent = list(range(7))
    untouched = Mock()
    trim(untouched, recent, busy=True)
    trim(untouched, recent, busy=True, background=True)
    assert recent == list(range(7)) and not untouched.mock_calls
    images = {i: Buffer(dirty=i == 0) for i in recent}
    trim(images, recent, background=True)
    assert recent == list(range(2, 7))
    assert images[0].has_data and not images[1].has_data and all(images[i].has_data for i in recent)
    print('PASS busy deferral and background count-only policy')


def pressure_guards(folder):
    class FileBuffer(Buffer):
        source = 'FILE'
        library = packed_file = None
        is_float = True
        filepath = str(folder / 'cached.exr')

    class Stale(FileBuffer):
        @property
        def source(self):
            raise ReferenceError('expired Image')

    path = Path(FileBuffer.filepath)
    path.write_bytes(b'fixture')
    images = dict(stale=Stale(), linked=FileBuffer(), packed=FileBuffer(), dirty=FileBuffer(dirty=True),
                  viewer=FileBuffer(), unloaded=FileBuffer(), foreign=FileBuffer(), byte=FileBuffer(),
                  tiny=FileBuffer((1024, 511)), missing=FileBuffer((1024, 512)), moved=FileBuffer((1024, 512)),
                  first=FileBuffer((1024, 512)), second=FileBuffer((2048, 512)))
    images['linked'].library = object()
    images['packed'].packed_file = object()
    images['viewer'].source = 'VIEWER'
    images['unloaded'].has_data = False
    images['foreign'].get = lambda _: None
    images['byte'].is_float = False
    images['missing'].filepath = str(folder / 'missing' / path.name)
    images['moved'].filepath = str(folder / 'reader.exr')
    recent = ['deleted', *images]
    api = Obj(data=Obj(images=images), app=Obj(background=True), path=bpy.path)
    with (patch.object(catalog, 'bpy', api), patch.object(catalog, '_recent_images', recent),
          patch.object(catalog.preview_guard, 'busy', return_value=False) as busy,
          patch.object(catalog, '_visible_images', return_value=set()) as visible):
        assert catalog.release_inactive_buffer() == 0
        api.app.background = False
        busy.return_value = True
        assert catalog.release_inactive_buffer() == 0
        visible.assert_not_called()
        busy.return_value = False
        visible.side_effect = ReferenceError('window closed')
        assert catalog.release_inactive_buffer() == 0
        visible.side_effect = None
        assert catalog.release_inactive_buffer() == 8 << 20
        assert not images['first'].has_data and 'first' not in recent
        assert images['second'].has_data and 'second' in recent
        path.write_bytes(b'')
        assert catalog.release_inactive_buffer() == 0
        assert [name for name, image in images.items() if not image.has_data] == ['unloaded', 'first']
    print('PASS idle reclamation protects stale IDs, live data and unrecoverable files')


def pressure_real(folder):
    key = 'a' * 64
    path = folder / (key + '.exr')
    pixels = np.full((512, 1024, 4), .25, dtype=np.float32)
    assert oiio.ImageBuf(pixels).write(str(path), oiio.FLOAT)
    images = []
    try:
        for _ in range(2):
            image = bpy.data.images.load(str(path), check_existing=False)
            images.append(image)
            image[catalog._CACHE_KEY] = key
            assert tuple(image.size) == (1024, 512) and image.is_float
        live, idle = images
        area = Obj(type='IMAGE_EDITOR', spaces=Obj(active=Obj(image=live)))
        windows = [Obj(scene=None, screen=Obj(areas=areas)) for areas in ([], [area])]
        api = Obj(data=bpy.data, app=Obj(background=False), path=bpy.path,
                  context=Obj(window_manager=Obj(windows=windows)))
        recent = [live.name, idle.name]
        with (patch.object(catalog, 'bpy', api), patch.object(catalog, '_recent_images', recent),
              patch.object(catalog.preview_guard, 'busy', return_value=False)):
            assert catalog.release_inactive_buffer() == pixels.nbytes
            assert live.has_data and not idle.has_data and recent == [live.name]
            assert not catalog.release_inactive_buffer()
            assert catalog.ensure_cache_pixels(idle)
            received = np.empty_like(pixels)
            idle.pixels.foreach_get(received.ravel())
            assert np.array_equal(received, pixels)
    finally:
        for image in images:
            bpy.data.images.remove(image)
    print('PASS second-window protection and exact EXR reload after pressure eviction')


def deferred_reader(folder):
    """Test the real compositor assignment, ID isolation, reload and invalidation."""
    from bl_ext.user_default.raw_photo_editor import adaptive_preview, compositor, jobs, viewport_tile

    path = (folder / ('a' * 64 + '.exr')).resolve()
    pixels = np.linspace(-.1, 2.5, 23 * 41 * 3, dtype=np.float32).reshape(23, 41, 3)
    assert oiio.ImageBuf(pixels).write(str(path), oiio.FLOAT)
    tree = bpy.data.node_groups.new('Reader transfer', 'CompositorNodeTree')
    old = bpy.data.images.new('Independent proxy', width=2, height=1, float_buffer=True)
    slots = [tree.nodes.new('CompositorNodeImage') for _ in range(4)]
    for slot in slots:
        slot.image = old
    images = [old]
    try:
        with (patch.object(catalog, '_recent_images', []), patch.object(catalog, '_preview_headers', {}),
              patch.object(catalog, '_preview_rechecks', set())):
            req = dict(key=path.stem, output=str(path), _film_reader=(path, viewport_tile._file_id(path), (41, 23)))
            image = catalog._cached_image(req)
            images.append(image)
            assert catalog.preview_ready(image) and catalog.preview_size(image) == (41, 23)
            assert not image.has_data
            before = len(bpy.data.images)
            # A duplicate target gives the temporary ID fewer real users
            # than expected. Restore all slots, including an unrelated user.
            try:
                adaptive_preview._bind_unloaded([slots[0], slots[1], slots[1]], image)
            except RuntimeError as error:
                assert 'Unexpected image user' in str(error)
            else:
                raise AssertionError('Aliased Reader nodes must not be remapped')
            assert len(bpy.data.images) == before and all(slot.image == old for slot in slots)
            assert not image.has_data
            adaptive_preview._bind_unloaded(slots[:3], image)
            assert len(bpy.data.images) == before and slots[-1].image == old
            assert all(slot.image == image for slot in slots[:3])
            assert image == catalog._cached_image(req) and not image.has_data
            assert catalog.preview_size(image) == (41, 23) and not image.has_data
            # Later explicit demand must still give full precision on all three channels.
            assert catalog._cached_image(dict(key=path.stem, output=str(path))) == image
            assert image.has_data and tuple(image.size) == (41, 23)
            data = np.empty((23, 41, 4), dtype=np.float32)
            image.pixels.foreach_get(data.ravel())
            # Blender indexes rows from the bottom, OIIO from the top.
            assert np.array_equal(data[::-1, :, :3], pixels) and (data[:, :, 3] == 1.).all()
            assert catalog.preview_size(image) == (41, 23) and not catalog._preview_headers
            image.buffers_free()
            assert catalog._cached_image(req) == image and image.has_data  # Ordinary ID reuse.
            image.buffers_free()
            catalog._preview_headers[image.session_uid] = req['_film_reader']
            image.colorspace_settings.name = 'Non-Color'
            # Blender may materialize the EXR when assigning the color space.
            image.buffers_free()
            assert not catalog.preview_ready(image) and not catalog._preview_headers
            assert catalog.take_preview_recheck(image) and not catalog.take_preview_recheck(image)
            image.colorspace_settings.name = 'Linear Rec.709'
            image.buffers_free()
            image['photo_editor_preview_limit'] = 0
            catalog._preview_headers[image.session_uid] = req['_film_reader']
            photo = Obj(uid='test', scene={compositor.PHOTO_TAG: 'test'}, image=image, status='Ready')
            assert adaptive_preview.source_edge(photo) == 41 and not image.has_data
            other = folder / 'replacement.exr'
            assert oiio.ImageBuf(pixels[:12].copy()).write(str(other), oiio.FLOAT)
            other.replace(path)
            # Neither an ordinary UI check nor an export may schedule recovery.
            # A single idle pass should schedule it, without forcing any pixels.
            with (patch.object(catalog, 'library', return_value=Obj(active_index=0, photos=[photo])),
                  patch.object(adaptive_preview.edited_preview, 'fitting', return_value=False),
                  patch.object(jobs, 'developing', return_value=False),
                  patch.object(jobs, 'export_running', return_value=True) as exporting,
                  patch.object(jobs, 'preview_later') as schedule):
                assert adaptive_preview._visible() is None and not catalog._preview_headers
                assert adaptive_preview._visible(recover=True) is None
                schedule.assert_not_called()
                exporting.return_value = False
                assert adaptive_preview._visible(recover=True) is None
                assert adaptive_preview._visible(recover=True) is None
                schedule.assert_called_once_with(photo, immediate=True)
                assert not image.has_data
            assert catalog.preview_size(image) == (41, 12)
    finally:
        bpy.data.node_groups.remove(tree)
        for image in images:
            bpy.data.images.remove(image)
    print('PASS deferred Reader transfer, isolation, exact pixel demand and file replacement')


with TemporaryDirectory() as tmp:
    real_images(Path(tmp))
    pressure_guards(Path(tmp))
    pressure_real(Path(tmp))
    deferred_reader(Path(tmp))
limits()
guards()
