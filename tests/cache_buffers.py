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


with TemporaryDirectory() as tmp:
    real_images(Path(tmp))
limits()
guards()
