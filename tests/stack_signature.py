# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --offline-mode --python-exit-code 1 -P tests/stack_signature.py"""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, film_node, film_preview, focus_stamp, native_effects, native_preview,
    scene_pipeline as pipeline, spektrafilm_engine as engine,
)


def original_values(owner, skip=(), **_):
    """Independent, uncached beta.19 field selection and normalization."""
    values = []
    for prop in owner.bl_rna.properties:
        name = prop.identifier
        if prop.is_readonly or name in skip or prop.type not in {"BOOLEAN", "INT", "FLOAT", "STRING", "ENUM"}:
            continue
        value = getattr(owner, name)
        if getattr(prop, "is_array", False):
            value = tuple(value)
        elif isinstance(value, set):
            value = tuple(sorted(value))
        values.append(value)
    return tuple(values)


def make_image(folder, key):
    path = str(folder / (key + '.exr'))
    output = oiio.ImageOutput.create(path)
    assert output.open(path, oiio.ImageSpec(128, 96, 4, oiio.FLOAT))
    assert output.write_image(np.ones((96, 128, 4), np.float32))
    output.close()
    return catalog._cached_image(dict(key=key, output=path))


def run(folder):
    context = bpy.context
    context.scene.blender_raw.owner = True
    photo = catalog.library(context).photos.add()
    photo.uid = photo.name = 'signature'
    photo.filepath = photo.source_absolute = str(folder / 'chart.jpg')
    Path(photo.filepath).write_bytes(b'file identity only')
    catalog.set_camera_input(photo, 0)
    scene = compositor.ensure_photo_scene(context, photo)
    with context.temp_override(scene=scene):
        assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
    cards = [native_effects.effect_node(effect) for effect in scene.compositor_effects]
    reader, developer, retouch, _, film, levels = cards
    photo.image = make_image(folder, 'reader')
    photo.decode_key = 'reader'
    photo.status = 'Ready'
    compositor._bind_node(reader, photo)
    compositor.apply_developer_image(developer, photo, photo.image)
    developer.error = ''
    film.live_preview = True
    scan = make_image(folder, 'scan')
    film_node.apply_result(film, scan)
    film.status = 'Ready'
    film_preview._pending.clear()
    (key, reusable), missing = film_preview._signature(film, scene)
    assert reusable and not missing
    film[film_preview._stamp_key(film)] = key + ':scan'

    def snapshot():
        actual = pipeline.stack_signature(scene)
        with patch.object(film_preview, '_values', original_values):
            assert actual == pipeline.stack_signature(scene)
        return actual

    original = snapshot()
    baseline = focus_stamp.stamp(scene, photo, stack=original)
    assert baseline and baseline == focus_stamp.stamp(scene, photo)
    external = levels.node_tree.nodes.new('CompositorNodeMask')
    assert not focus_stamp.stamp(scene, photo)
    levels.node_tree.nodes.remove(external)
    assert baseline == focus_stamp.stamp(scene, photo)
    field_counts = Counter()
    fields = film_preview._value_fields

    def count(owner, skip):
        field_counts[type(owner)] += 1
        return fields(owner, skip)

    with patch.object(film_preview, '_value_fields', count):
        assert pipeline.stack_signature(scene) == original
    maths = [n for card in cards for n in card.node_tree.nodes if n.bl_idname == 'ShaderNodeMath']
    assert len(maths) > 1 and field_counts[type(maths[-1])] == 1

    def traversal():
        return (tuple(pipeline.node_instances(scene)), tuple(pipeline.upstream(scene)),
                tuple(pipeline.immediate_image_source(scene, n) for n in cards[1:]),
                film_preview._signature(film, scene), film_preview._signature(film, scene, inputs_only=True),
                film_preview._signature(retouch, scene))

    before = traversal()
    assert before[2] == tuple(cards[:-1])
    for node in cards:
        assert native_preview.attach(node), node.name
    assert traversal() == before
    assert snapshot() == original and focus_stamp.stamp(scene, photo) == baseline

    # Change a later node of a repeated type, an input, a standalone output
    # and a display property. Reverting each edit must restore the same key.
    value = next(n for card in cards for n in card.node_tree.nodes if n.bl_idname == 'ShaderNodeValue')
    for owner, name, replacement in (
            (maths[-1], 'use_clamp', not maths[-1].use_clamp),
            (maths[-1].inputs[0], 'default_value', .173),
            (value.outputs[0], 'default_value', .341),
            (scene.view_settings, 'gamma', 1.25)):
        old = getattr(owner, name)
        setattr(owner, name, replacement)
        assert snapshot() != original and focus_stamp.stamp(scene, photo) != baseline
        setattr(owner, name, old)
        assert snapshot() == original

    # Alter only a mirrored input, leaving the control and its graph untouched.
    proxy = native_preview.output(levels)
    assert proxy != levels
    link = proxy.inputs['Image'].links[0]
    link.is_muted = True
    assert snapshot() != original and focus_stamp.stamp(scene, photo) != baseline
    link.is_muted = False
    for node in cards:
        native_preview.restore_tree(node.id_data)
    assert traversal() == before and snapshot() == original
    assert focus_stamp.stamp(scene, photo) == baseline
    Path(photo.filepath).write_bytes(b'changed')
    assert focus_stamp.stamp(scene, photo) != baseline
    print(f'PASS six effects, {len(maths)} Math nodes, field parity and native proxy traversal')


with (TemporaryDirectory(prefix='photo-stack-') as temp,
      patch.object(engine, 'backend_error', return_value=''),
      patch.multiple(engine, default_film=lambda: 'kodak_portra_400', validate_parameter=lambda *args: None)):
    run(Path(temp))
