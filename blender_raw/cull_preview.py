# SPDX-License-Identifier: GPL-3.0-or-later
"""Original-only, session-local previews. No Blender Images or compositor writes."""
from pathlib import Path
from time import monotonic

import numpy as np

from . import catalog, jobs


# At most five RGB8 frames (36.7 MiB), including a pinned reference. The
# worker writes one result at a time so frame one needn't wait for frame five.
_LIMIT = 1600


def _source(photo):
    if photo.packed and photo.source_blob:
        # Never unpack a large original onto disk in the UI event loop.
        # An earlier development may already have materialized it.
        path = catalog._packed_path(photo.source_blob)
    else:
        path = catalog.linked_file(photo)
    try:
        return path, catalog.file_stamp(path)
    except OSError:
        return None


def _read(path):
    if path.stat().st_size > _LIMIT * _LIMIT * 3 + 4096:
        raise ValueError('Oversized Quick Cull frame')
    pixels = np.load(path, allow_pickle=False)
    if (pixels.ndim != 3 or pixels.shape[-1] != 3 or pixels.dtype != np.uint8
            or not pixels.size or max(pixels.shape[:2]) > _LIMIT):
        raise ValueError('Invalid Quick Cull frame')
    return pixels


class Cache:
    def __init__(self):
        self.frames = {}
        self.sources = {}
        self.process = None
        self.scratch = None
        self.pending = {}
        self.started = 0.
        self.changed = set()

    def current(self, photo):
        try:
            return _source(photo) == self.sources.get(photo.uid)
        except (ValueError, RuntimeError, OSError):
            return False

    def focus(self, photos):
        """Use a fixed horizon. A completed *previous* job must match the current source stamp."""
        sources = {}
        for photo in photos:
            try:
                sources[photo.uid] = _source(photo)
            except (ValueError, RuntimeError, OSError):
                sources[photo.uid] = None
        self.changed.update(uid for uid, source in sources.items()
                            if uid in self.sources and self.sources[uid] != source)
        self.changed.intersection_update(sources)
        self.frames = {uid: self.frames[uid] for uid, source in sources.items()
                       if uid in self.frames and self.sources.get(uid) == source}
        self.sources = sources
        for uid, source in sources.items():
            if not source:
                self.frames[uid] = None
        if self.process and self.pending:
            current = next(iter(sources), None)
            needed = {uid for uid, source in self.pending.values() if sources.get(uid) == source}
            if not needed or (current not in self.frames and current not in needed):
                # A rapid jump takes priority over speculative neighbors.
                # Reap on the next timer tick, never wait in the input handler.
                if self.process.poll() is None:
                    self.process.kill()
                self.pending.clear()

    def tick(self):
        """Poll from the main timer, never start a decoder from a draw callback."""
        changed = False
        if self.process:
            ended = self.process.poll() is not None or monotonic() - self.started > 30.
            for slot, (uid, source) in list(self.pending.items()):
                result = Path(self.scratch.name) / f'{slot}.npy'
                if not ended and not result.is_file() and not result.with_suffix('.failed').is_file():
                    continue
                del self.pending[slot]
                if self.sources.get(uid) != source:
                    continue
                try:
                    path, stamp = source
                    if catalog.file_stamp(path) != stamp:
                        self.changed.add(uid)
                        raise ValueError('Original changed')
                    self.frames[uid] = _read(result)
                    self.changed.discard(uid)
                except (EOFError, OSError, ValueError):
                    self.frames[uid] = None
                changed = True
            if ended:
                self._finish()
        if not self.process:
            items = []
            for uid, source in self.sources.items():
                if uid not in self.frames:
                    self.pending[len(items)] = uid, source
                    items.append(dict(source=str(source[0])))
            if items:
                try:
                    self.process, self.scratch = jobs._start(dict(mode='cull_previews', items=items))
                    self.started = monotonic()
                except (OSError, RuntimeError):
                    for uid, _ in self.pending.values():
                        self.frames[uid] = None
                    self.pending.clear()
                    changed = True
        return changed

    def _finish(self):
        if self.process and self.process.poll() is None:
            jobs._terminate_worker(self.process)
        self.process = None
        self.pending.clear()
        if self.scratch:
            self.scratch.cleanup()
            self.scratch = None

    def close(self):
        self.frames.clear()
        self.sources.clear()
        self.changed.clear()
        self._finish()
