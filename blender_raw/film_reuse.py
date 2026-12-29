# SPDX-License-Identifier: GPL-3.0-or-later
"""Share completed full-resolution Film calls within one editor session.

Only the editor remembers the mapping. Neither a .blend nor a recovery file
can supply an entry. The export worker still develops and evaluates its own
input. A match is on the native float buffer, not on names or scene state.
"""
from collections import OrderedDict
from contextlib import closing
import ctypes as ct
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic

import numpy as np
import OpenImageIO as oiio

if __package__:
    from . import film_session
else:
    import film_session


_recent = OrderedDict()
_LIMIT = 16
_MISS = (AttributeError, KeyError, MemoryError, OSError, OverflowError, RuntimeError, TypeError, ValueError)


def _system_sha256():
    """Use the platform one-shot SHA-256 directly on the native buffer."""
    ptr, count = ct.c_void_p, ct.c_uint32
    if sys.platform == 'win32':
        bcrypt = ct.WinDLL('bcrypt.dll', winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        start, run, close = (bcrypt.BCryptOpenAlgorithmProvider, bcrypt.BCryptHash,
                             bcrypt.BCryptCloseAlgorithmProvider)
        start.argtypes = [ct.POINTER(ptr), ct.c_wchar_p, ct.c_wchar_p, count]
        run.argtypes = [ptr, ptr, count, ptr, count, ptr, count]
        close.argtypes = [ptr, count]

        def digest(data, size):
            handle = ptr()
            out = (ct.c_ubyte * 32)()
            if start(ct.byref(handle), 'SHA256', None, 0):
                return
            try:
                if not run(handle, None, 0, data, size, out, len(out)):
                    return bytes(out)
            finally:
                close(handle, 0)

    elif sys.platform == 'darwin':
        run = ct.CDLL('/usr/lib/libSystem.B.dylib').CC_SHA256
        run.argtypes = [ptr, count, ptr]
        run.restype = ptr

        def digest(data, size):
            out = (ct.c_ubyte * 32)()
            if run(data, size, out):
                return bytes(out)

    else:
        return
    # A missing or incompatible implementation must never change a cache key.
    sample = ct.create_string_buffer(b'abc')
    if digest(sample, 3) == sha256(b'abc').digest():
        return digest


@lru_cache(maxsize=1)
def _pixel_provider():
    # Blender can ship OpenSSL without optimized code for this CPU.
    try:
        return _system_sha256()
    except (AttributeError, OSError, ct.ArgumentError):
        return None


def _pixel_digest(pixels, timings=None):
    # The array stays alive and unmodified until the digest is complete.
    # Both system APIs take a 32-bit count. Never truncate or copy the frame.
    if timings is not None:
        started = monotonic()
    digest = None
    if (isinstance(pixels, np.ndarray) and not pixels.dtype.hasobject and pixels.flags.c_contiguous
            and 0 < pixels.nbytes < 2**32 and (provider := _pixel_provider())):
        try:
            digest = provider(pixels.ctypes.data, pixels.nbytes)
        except (OSError, ct.ArgumentError):
            pass
    native = digest is not None
    if not native:
        digest = sha256(pixels).digest()
    if timings is not None:
        timings.update(hash_s=monotonic() - started, hash_provider='system' if native else sha256.__module__)
    return digest.hex()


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


def identify(receipt, pixels, recipe, engine, timings=None):
    """Run only in the preview child, before the native call can alter input."""
    try:
        key = _signature(pixels, recipe, engine)
        if key:
            receipt.update(signature=key, pixels=_pixel_digest(pixels, timings))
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
        digest, stamp = matches[_pixel_digest(pixels)]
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
            from . import film_backend
            if (spec.deep or spec.depth != 1 or spec.format != oiio.FLOAT
                    or (spec.height, spec.width) != pixels.shape[:2]):
                return
            channels = tuple(spec.channelnames)
            if channels == ('R', 'G', 'B', 'A'):
                result = reader.read_image(format=oiio.FLOAT)
            elif (channels == ('R', 'G', 'B') and not spec.tile_width
                  and spec.get_int_attribute(film_backend._OPAQUE_SCAN, 0) == 1):
                result = film_backend._read_rgb(reader, spec)
            else:
                return
        if result is not None and result.shape == pixels.shape and film_session.file_stamp(path) == stamp:
            return result
    except _MISS:
        return  # Eviction, interrupted reads and unknown backends are ordinary misses.
