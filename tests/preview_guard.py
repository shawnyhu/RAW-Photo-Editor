# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the installed preview job boundaries without needing a GPU."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, film_preview, native_effects, preview_guard,
)


def image_lifetime(folder):
    path = folder / 'source.png'
    with closing(oiio.ImageOutput.create(str(path))) as output:
        assert output.open(str(path), oiio.ImageSpec(8, 8, 3, oiio.UINT8))
        assert output.write_image(np.full((8, 8, 3), 128, dtype=np.uint8))
    unused, reused = (bpy.data.images.load(str(path), check_existing=False) for _ in range(2))
    name = unused.name
    with patch.object(preview_guard, 'busy', return_value=True):
        preview_guard.discard(unused)
        preview_guard.discard(reused)
        assert preview_guard._collect() > 0
        assert bpy.data.images.get(name) == unused
        with patch.object(film_preview, '_active_nodes', side_effect=AssertionError('busy graph')):
            assert film_preview._tick() > 0
        assert compositor._flush_source_updates() > 0
    # A card can reattach the same cached image before the next idle tick.
    group = bpy.data.node_groups.new('Reused image', 'CompositorNodeTree')
    source = group.nodes.new('CompositorNodeImage')
    source.image = reused
    assert preview_guard._collect() is None
    assert bpy.data.images.get(name) is None and source.image == reused
    preview_guard._reset()
    print('PASS compositor deferral, unreferenced image removal and reattachment')


def snapshot(folder):
    context = bpy.context
    context.scene.blender_raw.owner = True
    gallery = catalog.library(context)
    for name in ('Working photo', 'Unrelated photo'):
        photo = gallery.photos.add()
        photo.uid = photo.name = name
        compositor.ensure_photo_scene(context, photo)
    scene = gallery.photos[0].scene
    developer = native_effects.effect_node(scene.compositor_effects[1])
    old = bpy.data.filepath
    calls = []
    bpy.app.handlers.save_pre.append(calls.append)
    try:
        result = film_preview._snapshot(scene, developer, folder)
    finally:
        bpy.app.handlers.save_pre.remove(calls.append)
    assert not calls and bpy.data.filepath == old
    with open(result['snapshot'], 'rb') as stream:
        assert stream.read(7) == b'BLENDER'
    with bpy.data.libraries.load(result['snapshot']) as (source, _):
        assert source.scenes == [scene.name], source.scenes
        assert developer.id_data.name in source.node_groups
    print('PASS uncompressed isolated preview, no project save hooks or unrelated gallery scenes')


with TemporaryDirectory(prefix='preview-guard-') as directory:
    image_lifetime(Path(directory))
    snapshot(Path(directory))
