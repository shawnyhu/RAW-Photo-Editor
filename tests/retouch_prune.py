# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare a full Retouch graph with the smoothing-only export path in Blender.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/retouch_prune.py
For an installed copy omit --factory-startup and append -- --installed.
"""
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

helpers = runpy.run_path(str(Path(__file__).with_name('auto_level.py')), run_name='photo_helpers')
effects = helpers['native_effects']
retouch = import_module(effects.__package__ + '.retouch_node')
portrait = import_module(effects.__package__ + '.portrait_mask')


def topology(tree):
    return sorted((l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
                  for l in tree.links)


def upstream(socket):
    visited = set()

    def collect(target):
        for link in target.links:
            source = link.from_node
            if source.name not in visited:
                visited.add(source.name)
                for inlet in source.inputs:
                    collect(inlet)
    collect(socket)
    return visited


def check_branch(node, expected, interrupt=False):
    tree = node.node_tree
    before = topology(tree)
    try:
        with ExitStack() as stack:
            retouch.prepare_render(node, stack)
            active = upstream(tree.nodes['Output'].inputs['Image'])
            assert ('Tone Blur' not in active) == expected
            assert {'Fine Blur', 'Detail Blur', 'Skin Mask'} <= active
            if interrupt:
                raise RuntimeError('interrupted')
    except RuntimeError as error:
        assert interrupt and str(error) == 'interrupted'
    assert before == topology(tree)


def check(folder):
    bpy.context.scene.blender_raw.owner = True
    rng = np.random.default_rng(8321)
    pixels = rng.random((129, 193, 4), dtype=np.float32)
    pixels[..., 3] = 1.
    pixels[:8, :, 3] = .25
    pixels[..., :3] *= pixels[..., 3:]
    pixels[20:24] = (0., 0., 0., 0.)
    pixels[32:39] = (-.1, 2., .4, 1.)
    photo, scene = helpers['make_photo'](folder, 'chart', pixels)
    node = effects.effect_node(effects.create_effect(scene, retouch.TYPE))
    node.smoothing, node.texture = 8., 98.

    # A deterministic mask isolates the compositor math from ONNX providers.
    mask = rng.random((*pixels.shape[:2], 3), dtype=np.float32)
    mask[96:] = 0.

    def generate(source, output, **kwargs):
        assert oiio.ImageBuf(mask).write(str(output), oiio.HALF)

    prepare = retouch.prepare_render

    def check_export(copy, stack):
        prepare(copy, stack)
        assert 'Tone Blur' not in upstream(copy.node_tree.nodes['Output'].inputs['Image'])

    with patch.object(portrait, 'process', generate):
        for mode, strength in (('AUTO', 0.), ('FACE', 37.)):
            node.selection, node.wrinkles = mode, strength
            # Keep the existing whitening bypass in both renders.
            with patch.object(retouch, '_skip_tone', return_value=False):
                baseline = helpers['render'](folder, mode + '-baseline', photo, scene)
            with patch.object(retouch, 'prepare_render', side_effect=check_export) as enabled:
                current = helpers['render'](folder, mode + '-pruned', photo, scene)
                enabled.assert_called_once()
            assert not np.array_equal(current, pixels)
            assert baseline.tobytes() == current.tobytes(), np.max(abs(current - baseline))
    print('PASS bit-identical Retouch RGBA with nonempty AUTO and FACE masks, fine lines and smoothing')

    export = helpers['compositor'].export_scene(scene)
    node = effects.effect_node(export.compositor_effects['Retouch'])
    check_branch(node, True, interrupt=True)
    for attr in ('blemishes', 'whitening', 'dark_circles', 'even_tone'):
        setattr(node, attr, .01)
        check_branch(node, False)
        setattr(node, attr, 0.)
    tree = node.node_tree
    tree.nodes['Even Tone'].outputs[0].default_value = .1
    check_branch(node, False)
    tree.nodes['Even Tone'].outputs[0].default_value = 0.
    tree.nodes['Combined Repair'].operation = 'MULTIPLY'
    check_branch(node, False)
    tree.nodes['Combined Repair'].operation = 'ADD'
    tree.nodes['Spot Repair'].mute = True
    check_branch(node, False)
    tree.nodes['Spot Repair'].mute = False
    tree.links.new(tree.nodes['No Detection'].outputs[0], tree.nodes['Eye Gain'].inputs[0])
    check_branch(node, False)
    tree.links.new(tree.nodes['Under-eye Lift'].outputs[0], tree.nodes['Eye Gain'].inputs[0])
    shared = node.id_data.nodes.new('CompositorNodeGroup')
    shared.node_tree = tree
    check_branch(node, False)
    node.id_data.nodes.remove(shared)
    tree.animation_data_create()
    check_branch(node, False)
    tree.animation_data_clear()
    check_branch(node, True)
    node.selection = 'COLOR'
    check_branch(node, False)
    bpy.data.scenes.remove(export)
    print('PASS zero control guards, edited links and interrupted render restoration')


with TemporaryDirectory(prefix='retouch-prune-') as tmp:
    check(Path(tmp))
