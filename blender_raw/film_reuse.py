# SPDX-License-Identifier: GPL-3.0-or-later
"""Share completed full-resolution Film calls within one editor session.

Only the editor remembers the mapping. Neither a .blend nor a recovery file
can supply an entry. The export worker still develops and evaluates its own
input. A match is on the native float buffer, not on names or scene state.
"""
from collections import OrderedDict
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import numpy as np
import OpenImageIO as oiio

if __package__:
    from . import film_session
else:
    import film_session


_recent = OrderedDict()
_LIMIT = 16
_MISS = (AttributeError, KeyError, MemoryError, OSError, OverflowError, RuntimeError, TypeError, ValueError)


def _signature(pixels, recipe, engine):
    # Include the exact recipe (including frame), device, library and native
    # execution overrides. Never mix the special large portrait renderer.
    if (any(k.startswith('_') for k in recipe) or pixels.dtype != np.float32
            or not pixels.flags.c_contiguous or pixels.shape[-1] != 4):
        return
    info = engine.backend_info()
    if info.error:
        return
    library = Path(engine._library()._name).resolve(strict=True)
    overrides = {k: v for k, v in os.environ.items() if k.startswith('SPEKTRAFILM_')}
    resources = [library]
    if sys.platform in ('darwin', 'win32'):
        root = library.parent
        resources.extend((root / 'SpektraHanatos2025Spectra.f32', root / 'SpektraOutputGamutCompression.f32'))
        if sys.platform == 'darwin':
            resources.append(root / 'SpektraFilm.metal')
        else:
            shaders = sorted((root / 'shaders').glob('*.spv'))
            if not shaders:
                return
            resources.extend(shaders)
    files = [(str(path), film_session.file_stamp(path)) for path in resources]
    descriptor = [pixels.shape, recipe, sys.platform, info.vulkan_device, files, overrides]
    return sha256(json.dumps(descriptor, sort_keys=True, allow_nan=False).encode()).hexdigest()


def identify(receipt, pixels, recipe, engine):
    """Run only in the preview child, before the native call can alter input."""
    try:
        key = _signature(pixels, recipe, engine)
        if key:
            receipt.update(signature=key, pixels=sha256(pixels).hexdigest())
    except _MISS:
        pass


def remember(receipt, path):
    """Index a verified result only after it has been accepted by the editor."""
    try:
        key = receipt['signature'], receipt['pixels']
        if not all(isinstance(v, str) and len(v) == 64 for v in key):
            return
        uid = receipt['uid']
        if not isinstance(uid, str) or not uid:
            return
        key = (uid, *key)
        _recent[key] = (path.stem, film_session.file_stamp(path))
        _recent.move_to_end(key)
        while len(_recent) > _LIMIT:
            _recent.popitem(last=False)
    except _MISS:
        pass


def offers():
    grouped = {}
    for (uid, signature, source), value in _recent.items():
        grouped.setdefault(uid, []).append([signature, source, *value])
    return grouped


def clear():
    _recent.clear()


def read(entries, pixels, recipe, engine):
    """Return a lossless RGBA scan, or fall back to the same native renderer."""
    try:
        key = _signature(pixels, recipe, engine)
        if not key:
            return
        matches = {source: (digest, stamp) for signature, source, digest, stamp in entries
                   if signature == key}
        if not matches:
            return
        digest, stamp = matches[sha256(pixels).hexdigest()]
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            return
        from . import catalog
        path = catalog.cache_dir() / (digest + '.exr')
        if film_session.file_stamp(path) != stamp or film_session._checked_digest(path) != (digest, stamp):
            return
        reader = oiio.ImageInput.open(str(path))
        if not reader:
            return
        with closing(reader):
            spec = reader.spec()
            if (spec.deep or spec.depth != 1 or spec.format != oiio.FLOAT
                    or (spec.height, spec.width, spec.nchannels) != pixels.shape
                    or tuple(spec.channelnames) != ('R', 'G', 'B', 'A')):
                return
            result = reader.read_image(format=oiio.FLOAT)
        if result is not None and result.shape == pixels.shape and film_session.file_stamp(path) == stamp:
            return result
    except _MISS:
        return  # Eviction, interrupted reads and unknown backends are ordinary misses.
