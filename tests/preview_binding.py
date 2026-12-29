# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed Blender. Check EXR bindings with real RNA buffers and node updates."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, film_node, film_preview as preview, raw_backend, retouch_maps, retouch_mask, retouch_node,
)


def write(folder, pixels, draft=False):
    path = folder / 'result.exr'
    writer = oiio.ImageOutput.create(str(path))
    h, w, channels = pixels.shape
    spec = oiio.ImageSpec(w, h, channels, oiio.FLOAT)
    assert writer.open(str(path), spec) and writer.write_image(pixels) and writer.close()
    if not draft:
        key = sha256(path.read_bytes()).hexdigest()
        return key, path.rename(folder / (key + '.exr'))


def check_pixels(image, expected):
    assert image.has_data
    actual = np.empty_like(expected)
    image.pixels.foreach_get(actual.ravel())
    assert np.array_equal(actual[::-1].view('u4'), expected.view('u4'))


def check_film(tree, folder):
    film = tree.nodes.new(film_node.FILM_TYPE)
    job = SimpleNamespace(snapshot_dir=SimpleNamespace(name=folder))
    size = 97, 63
    pixels = np.random.default_rng(15).uniform(-.5, 3., (*size[::-1], 4)).astype('f')
    pixels[..., 3] = 1.
    key, path = write(folder, pixels[..., :3])
    old = preview._bind_result(film, key, path)
    check_pixels(old, pixels)
    old.use_fake_user = True  # Keep this ID to check its buffer after replacement.
    write(folder, pixels[::2, ::2], draft=True)
    preview._show_draft(film, job, size)
    old.buffers_free()
    preview._show_draft(film, job, size)
    assert not old.has_data, 'The second draft decoded an evicted full scan'
    assert preview._settled_image(preview._result_image(film)) == old
    preview._restore_drafts()
    assert preview._result_image(film) == old
    check_pixels(old, pixels)

    preview._show_draft(film, job, size)
    old.buffers_free()
    pixels[..., 3] = .25
    pixels[..., :3] *= .25
    key, path = write(folder, pixels)
    image = preview._bind_result(film, key, path)
    assert not old.has_data, 'Replacing the draft reloaded the previous scan'
    assert preview._result_image(film) == image and image.alpha_mode == 'PREMUL'
    check_pixels(image, pixels)
    assert not any(preview._DRAFT in item for item in bpy.data.images)
    image.alpha_mode = 'STRAIGHT'
    assert preview._bind_result(film, key, path) == image
    check_pixels(image, pixels)
    image.use_fake_user = True
    write(folder, pixels[::2, ::2], draft=True)
    preview._show_draft(film, job, size)
    image.buffers_free()
    preview.discard_scan(film)
    assert not image.has_data and not preview._result_image(film)


def check_mask(tree, folder):
    node = tree.nodes.new(retouch_node.TYPE)
    rgba = np.ones((37, 51, 4), dtype='f')
    rgba[..., :3] = [.5, .25, .125]
    key, path = write(folder, rgba[..., :3])
    ensure = catalog.ensure_cache_pixels

    def mask_only(image):
        assert image.colorspace_settings.name == 'Non-Color', 'First read in the wrong color space'
        return ensure(image)

    with patch.object(catalog, 'ensure_cache_pixels', side_effect=mask_only):
        image = preview._bind_result(node, key, path)
        check_pixels(image, rgba)
        retouch_node.configure_image(image, path)
        assert image.has_data, 'Reconfiguring the mask freed its pixel buffer'
        edits = retouch_mask.encode(dict(retouch_mask.new([]), rest=.5))
        edited = retouch_maps.preview(image, edits)
        rgba[..., :2] *= .5
        check_pixels(edited, rgba)


with (TemporaryDirectory() as temp, patch.object(catalog, 'cache_dir', return_value=Path(temp)),
      patch.object(raw_backend, 'decode_metadata', side_effect=AssertionError('Unexpected RAW metadata read'))):
    tree = bpy.data.node_groups.new('Binding', 'CompositorNodeTree')
    check_film(tree, Path(temp))
    check_mask(tree, Path(temp))
print('PASS direct draft replacement, restore, discard, float RGBA and Non-Color mask bindings')
