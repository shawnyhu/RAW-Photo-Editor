# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate a finished Viewer crop on the main thread, outside drawing."""

from pathlib import Path
from stat import S_ISREG

import bpy

from . import (catalog, compositor, film_preview, jobs, levels_node, native_effects,
               scene_pipeline, viewport_tile)


def _file(path):
    info = path.stat()
    if not S_ISREG(info.st_mode) or not info.st_size:
        raise ValueError("Missing preview input")
    return str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _image(image, size, *, allow_unloaded=False):
    if (not image or image.library or image.packed_file or image.is_dirty
            or image.source != 'FILE' or image.type != 'IMAGE' or image.use_multiview
            or image.alpha_mode != 'PREMUL' or image.colorspace_settings.name != 'Linear Rec.709'):
        raise ValueError("Untracked preview image")
    if catalog.preview_ready(image):
        if catalog.preview_size(image) != size:
            raise ValueError("Unexpected preview dimensions")
    elif not allow_unloaded:
        raise ValueError("Preview pixels unavailable")
    path = Path(bpy.path.abspath(image.filepath))
    if path.suffix.lower() != '.exr' or path.stem != image.get(catalog._CACHE_KEY):
        raise ValueError("Untracked preview file")
    return image.session_uid, _file(path)


def stamp(scene, photo, *, stack=None):
    """Match the active Reader, completed Film scan and final Auto Level graph.

    On capture, stack may be the freshly validated thumbnail signature. On
    return, recompute after open_preview has rechecked the linked recipes.
    Never unpack, reload or schedule a missing input for this optimization.
    """
    try:
        if (not photo or photo.scene != scene or photo.packed or photo.status != 'Ready'
                or photo.error or not photo.decode_key or not photo.image
                or photo.image.get(catalog._CACHE_KEY) != photo.decode_key
                or scene.get(compositor.PHOTO_TAG) != photo.uid or jobs.developing(photo.uid)
                or len(scene.compositor_effects) != 6 or len(scene_pipeline.effects(scene)) != 6):
            return
        # The same direct-input checks used for Film tiles reject arbitrary
        # graphs, animations, non-identity Transform and active Retouch.
        direct = viewport_tile._stack(scene)
        if not direct:
            return
        film, developed, exposure, points = direct
        reader, developer, retouch, _, _, levels = map(native_effects.effect_node, scene.compositor_effects)
        if (reader.photo_uid != photo.uid or reader.node_tree.nodes['Decoded Image'].image != photo.image
                or developer.photo_uid != photo.uid or developer.get('recipe_dirty') or developer.error
                or developer.node_tree.nodes['As Shot RAW'].image != photo.image
                or developer.look == 'LUT' or catalog.has_custom_input(developer)
                or film.status != 'Ready' or film_preview._worker_phase(film) or film_preview._worker_phase(retouch)):
            return
        scan = film_preview._result_image(film)
        # The catalog trims full EXR buffers independently of the crop LRU.
        # Capture needs resident pixels. On return the same image ID, file
        # stamp, canvas and complete graph suffice. Reading image.size or
        # is_float on an unloaded scan would reload it on the UI thread.
        returning = stack is None
        if (not scan or film_preview._DRAFT in scan or (not returning and not scan.has_data)
                or levels_node._scope_image(scene, levels, film.outputs['Image'], allow_unloaded=returning) != scan):
            return
        (signature, reusable), missing = film_preview._signature(film, scene)
        if missing or not reusable or film.get(film_preview._stamp_key(film)) != signature + ':' + scan[catalog._CACHE_KEY]:
            return
        render = scene.render
        size = render.resolution_x, render.resolution_y
        if stack is None:
            stack = scene_pipeline.stack_signature(scene)
        source = _file(catalog.linked_file(photo))
        reader_image = _image(photo.image, size)
        developed_image = reader_image if developed == photo.image else _image(developed, size)
        return (stack, photo.uid, photo.process_version, photo.decode_key, source,
                reader_image, developed_image, _image(scan, size, allow_unloaded=returning),
                signature, exposure, points, render.compositor_device, render.compositor_precision,
                render.pixel_aspect_x, render.pixel_aspect_y)
    except (AttributeError, KeyError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return None  # Missing files and hand-edited cards stay on the native Viewer.


def native_keys(scene, photo, saved, limit):
    """Predict both native decodes while the proxy's recipe is still active."""
    developer = native_effects.effect_node(scene.compositor_effects[1])
    if developer.auto_exposure != 'AS_SHOT':
        return
    keys = []
    for recipe, binding in ((None, saved[5]), (developer, saved[6])):
        if catalog.request(photo, 'preview', recipe, preview_limit=limit)['key'] != Path(binding[1][0]).stem:
            return
        keys.append(catalog.request(photo, 'preview', recipe, preview_limit=0)['key'])
    return tuple(keys)


def _entry(binding):
    # Exact scene_pipeline.stack_signature image record, with the decoded
    # path and stat fields supplied by _image. A format change fails closed.
    uid, (path, _, _, size, modified, _) = binding
    return uid, Path(path).stem, False, (modified, size)


def same_refinement(before, after, keys):
    """Require the same complete graph except the four verified EXR rebinds.

    Each stamp already checked the Film signature against its *own* decode.
    The frame, all links, controls, render and color settings remain exact.
    """
    a, b = before[0], after[0]
    if (len(a) != len(b) or a[:2] != b[:2] or before[1:3] != after[1:3]
            or before[4] != after[4] or before[9:] != after[9:]
            or keys != (after[3], _entry(after[6])[1])):
        return False
    # Reader, Developer baseline, developed image, completed Film result.
    # A shared Reader and Developer contribute three instances of the same ID.
    changes = [(_entry(before[i]), _entry(after[i])) for i in (5, 5, 6, 7)]
    for old, new in zip(a[4:], b[4:]):  # Canvas dimensions occupy slots 2 and 3.
        if old != new:
            if (old, new) not in changes:
                return False
            changes.remove((old, new))
    return not changes
