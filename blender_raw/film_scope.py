# SPDX-License-Identifier: GPL-3.0-or-later
"""Transfer bounded histogram samples from a completed, opaque Film scan."""
from collections import OrderedDict
from hashlib import sha256
import math
from pathlib import Path
import struct

import numpy as np

if __package__:
    from . import levels_math
else:
    import levels_math


# Fixed-size floats, no object deserialization. Each entry owns at most 4 MB.
_HEADER = struct.Struct('<IIff')
_recent = OrderedDict()


def write_opaque(path, pixels, measured):
    """Sample a validated opaque Film scan in the same order as analyze(flip_y=True)."""
    height, width = pixels.shape[:2]
    total = width * height
    step = math.ceil(total / (1_000_000 // 3))
    count = math.ceil(total / step)
    data = bytearray(_HEADER.size + count * 12)
    _HEADER.pack_into(data, 0, width, height, *measured)
    rgb = np.frombuffer(data, dtype=np.float32, offset=_HEADER.size).reshape(count, 3)
    bottom_up = pixels[::-1]
    if step == 1:
        rgb.reshape(height, width, 3)[:] = bottom_up[..., :3]
    else:
        # Reversing rows and then flattening to sample would copy the frame.
        # Compute only the selected addresses, in bounded batches.
        for start in range(0, count, 32768):
            end = min(start + 32768, count)
            rows, cols = np.divmod(np.arange(start * step, end * step, step, dtype=np.intp), width)
            rgb[start:end] = bottom_up[rows, cols, :3]
    digest = _scope_digest(data)
    path.write_bytes(data)
    return digest


def write(path, pixels, *, bounds=None):
    """The EXR has top-down rows. Match image.pixels sampling from the bottom."""
    sample = levels_math.analyze(pixels, flip_y=True)
    header = _HEADER.pack(sample.width, sample.height, sample.low, sample.high)
    digest = sha256(header)
    digest.update(sample.rgb)
    with path.open('wb') as stream:
        stream.write(header)
        stream.write(sample.rgb)
    if bounds is not None:
        bounds[:] = sample.low, sample.high
    return digest.hexdigest()


def _identity(image, path):
    from .film_session import file_stamp
    # The same TEMP folder can use short and long spellings on Windows.
    return image.session_uid, path.resolve(strict=True), file_stamp(path)


def _scope_digest(data, timings=None):
    # Both the isolated preview worker and the UI verify the exact wire bytes.
    if __package__:
        from . import film_reuse
    else:
        import film_reuse
    return film_reuse._pixel_digest(np.frombuffer(data, dtype=np.uint8), timings)


def receive(image, exr, path, digest):
    """Called only after a verified Film result is bound, before job cleanup."""
    try:
        size = path.stat().st_size
        if not _HEADER.size < size <= _HEADER.size + 4_000_000:
            return
        with path.open('rb') as stream:
            data = stream.read(size + 1)
        if len(data) != size or _scope_digest(data) != digest:
            return
        width, height, low, high = _HEADER.unpack_from(data)
        if (not width or not height or (width, height) != tuple(image.size)
                or not math.isfinite(low) or not math.isfinite(high) or low > high):
            return
        pixels = width * height
        step = math.ceil(pixels / (1_000_000 // 3))
        if size != _HEADER.size + 12 * math.ceil(pixels / step):
            return
        rgb = np.frombuffer(data, dtype=np.float32, offset=_HEADER.size).reshape(-1, 3)
        sample = levels_math.LevelSample(low, high, rgb.ravel(), width, height, 3 * pixels, rgb)
        _recent[exr.stem] = (_identity(image, exr), sample)
        _recent.move_to_end(exr.stem)
        while len(_recent) > 4:
            _recent.popitem(last=False)
    except (AttributeError, MemoryError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return  # A missing or damaged scope must never invalidate a good scan.


def lookup(image):
    """The normal graph and Blender pixels remain authoritative on any miss."""
    if not _recent:
        return
    import bpy
    try:
        key = image.get('photo_editor_decode_cache')
        if (key not in _recent or image.is_dirty or image.packed_file or image.source != 'FILE'
                or image.type != 'IMAGE' or image.use_multiview or image.alpha_mode != 'PREMUL'
                or image.colorspace_settings.name != 'Linear Rec.709'
                or bpy.data.colorspace.working_space != 'Linear Rec.709'):
            return
        identity, sample = _recent[key]
        path = Path(bpy.path.abspath(image.filepath, library=image.library))
        if (identity != _identity(image, path) or tuple(image.size) != (sample.width, sample.height)):
            _recent.pop(key, None)
            return
        _recent.move_to_end(key)
        return sample
    except (AttributeError, OSError, ReferenceError, RuntimeError, TypeError, ValueError):
        return


def clear():
    _recent.clear()
