# SPDX-License-Identifier: GPL-3.0-or-later
"""Reduce memory in a background export without changing the photo compositor."""
from contextlib import contextmanager
from pathlib import Path

import bpy

from . import catalog, compositor, native_effects, native_preview, scene_pipeline


class _PhotoSource(bpy.types.RenderEngine):
    bl_idname = 'PHOTO_EDITOR_SOURCE'
    bl_label = "RAW Photo Editor Source"

    def render(self, depsgraph):
        # Blender still requires a render result before running scene effects.
        # Nothing reads the 3D layer. Submit the smallest valid tile and let
        # the independent Reader provide the full-resolution image.
        self.end_result(self.begin_result(0, 0, 1, 1))


def _independent_reader(scene):
    effects = scene_pipeline.effects(scene, mode='RENDER')
    if not effects or scene.animation_data or scene.render.engine != 'BLENDER_WORKBENCH':
        return False
    first = effects[0]
    reader = native_effects.effect_node(first)
    if (not reader or reader.bl_idname != compositor.READER_TYPE or reader.mute
            or scene_pipeline.first_input(first.node_group) is not None):
        return False
    output = scene_pipeline.output_socket(first.node_group)
    if not output or not any(link.is_valid and not link.is_muted and link.from_node == native_preview.output(reader)
                             for link in output.links):
        return False
    # A custom graph can consult render passes even when its main output
    # starts at the Reader. Include child groups and side-effect outputs.
    pending = [effect.node_group for effect in effects]
    seen = set()
    while pending:
        tree = pending.pop()
        if tree in seen:
            continue
        seen.add(tree)
        if tree.animation_data:
            return False
        for node in tree.nodes:
            if node.bl_idname in {'CompositorNodeRLayers', 'CompositorNodeCryptomatteV2',
                                  'CompositorNodeCryptomatte'}:
                return False
            child = getattr(node, 'node_tree', None)
            if child:
                pending.append(child)
    return True


def _drop_baseline(scene, photo):
    # A separate developed image (e.g. custom WB) normally supersedes the
    # as-shot decode. Dimensions were resolved already. Blender can still
    # reload the baseline from its EXR if another branch needs it.
    image = photo.image
    if (not image or not image.has_data or image.source != 'FILE' or image.is_dirty
            or image.packed_file or image.library or not image.get(catalog._CACHE_KEY)):
        return
    path = Path(bpy.path.abspath(image.filepath))
    if path.stem != image[catalog._CACHE_KEY] or not path.is_file():
        return
    for _, node, _ in scene_pipeline.node_instances(scene, compositor.DEVELOPER_TYPE, mode='RENDER'):
        if node.photo_uid != photo.uid or not node.node_tree:
            continue
        developed = node.node_tree.nodes.get('Developed RAW')
        if developed and developed.image and developed.image != image:
            image.buffers_free()
            return


def _release_pixels(image, *, mask_path=None, portrait=False):
    """Drop clean EXR buffers only. Keep the Image ID and its file for fallback."""
    if (not image or image.library or not image.has_data or image.is_dirty
            or image.source != 'FILE' or image.type != 'IMAGE' or image.packed_file
            or image.use_multiview or not image.is_float):
        return 0
    path = Path(bpy.path.abspath(image.filepath))
    if path.suffix.lower() != '.exr' or not path.is_file():
        return 0
    if mask_path is not None:
        # Only this export's freshly generated mask, never a preview or user image.
        if path != mask_path:
            return 0
    elif path.stem != image.get(catalog._CACHE_KEY):
        return 0
    width, height = image.size
    if not portrait and mask_path is None and width * height <= 16_000_000:
        return 0
    image.buffers_free()
    return 0 if image.has_data else width * height


def release_captured_inputs(scene, masks=()):
    """Called after synchronous capture in an isolated standard background export."""
    if not bpy.app.background or scene.render.engine != _PhotoSource.bl_idname:
        return 0
    # A portrait holds both the decoded frame and its full-size mask. Even
    # 12 MP can retain two extra RGBA float buffers during Metal execution.
    # A mask must never count toward the large Film result's memory allowance.
    for image, path in masks:
        _release_pixels(image, mask_path=path)
    released = 0
    for effect, name in zip(scene_pipeline.effects(scene, 'RENDER'), ('Decoded Image', 'Developed RAW')):
        node = native_effects.effect_node(effect)
        source = node.node_tree.nodes.get(name)
        if source and source.bl_idname == 'CompositorNodeImage':
            released = max(released, _release_pixels(source.image, portrait=bool(masks)))
    return released


@contextmanager
def prepare(scene, photo):
    """Scope the substitution to the worker's temporary scene, including errors."""
    if not _independent_reader(scene):
        yield
        return
    _drop_baseline(scene, photo)
    original = scene.render.engine
    bpy.utils.register_class(_PhotoSource)
    try:
        scene.render.engine = _PhotoSource.bl_idname
        yield
    finally:
        scene.render.engine = original
        bpy.utils.unregister_class(_PhotoSource)
