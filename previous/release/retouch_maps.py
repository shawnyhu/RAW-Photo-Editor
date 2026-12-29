# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a derived Non-Color map without painting into the shared detector cache."""
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np

from . import retouch_mask


def people(image):
    return json.loads(image.get('retouch_people', '[]')) if image else []


def read(image, *, side=None):
    """Read top-down RGB. A packed cache can survive deletion of the temporary EXR."""
    import OpenImageIO as oiio
    path = Path(bpy.path.abspath(image.filepath, library=image.library))
    if path.is_file() and not image.is_dirty:
        buf = oiio.ImageBuf(str(path))
        spec = buf.spec()
        if side and max(spec.width, spec.height) > side:
            scale = side / max(spec.width, spec.height)
            roi = oiio.ROI(0, max(1, round(spec.width*scale)), 0, max(1, round(spec.height*scale)))
            buf = oiio.ImageBufAlgo.resize(buf, filtername='triangle', roi=roi)
        data = buf.get_pixels(oiio.FLOAT)
        if data is None or buf.has_error or data.shape[2] < 3:
            raise RuntimeError(buf.geterror() or 'Could not read the skin mask')
        return data
    w, h = image.size
    if not w or not h or image.channels < 3:
        raise ValueError('Waiting for the skin mask')
    pixels = np.empty(w*h*image.channels, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    data = pixels.reshape(h, w, image.channels)[::-1, :, :3]
    if side and max(w, h) > side:
        from .portrait_faces import resize
        return resize(data, max(1, round(h*side/max(w,h))), max(1, round(w*side/max(w,h))))
    return data


def write(image, text, path):
    """Replay at the actual render size, leaving the orbital signal unpainted."""
    import OpenImageIO as oiio
    faces = people(image)
    edits = retouch_mask.decode(text, faces)
    data = read(image)
    cache = {}
    for channel in (0, 1):
        data[..., channel] = retouch_mask.render(data[..., channel], faces, edits, cache=cache)
    buf = oiio.ImageBuf(np.ascontiguousarray(data))
    if not buf.write(str(path), oiio.HALF):
        raise OSError(buf.geterror() or 'Could not write skin mask edits')


def preview(image, text):
    from . import catalog
    if not text or not image:
        return None
    with TemporaryDirectory(dir=catalog.cache_dir(), prefix='retouch-') as tmp:
        path = Path(tmp) / 'edited.exr'
        write(image, text, path)
        with path.open('rb') as stream:
            key = file_digest(stream, 'sha256').hexdigest()
        dest = catalog.cache_dir() / (key + '.exr')
        if not dest.exists() or dest.stat().st_size != path.stat().st_size:
            path.replace(dest)
        result = catalog._cached_image(dict(key=key, output=str(dest)))
        result.colorspace_settings.name = 'Non-Color'
        return result
