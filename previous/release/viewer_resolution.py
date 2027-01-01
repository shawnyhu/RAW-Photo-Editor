# SPDX-License-Identifier: GPL-3.0-or-later
"""Decide when a settled editor can afford a native canvas at Fit."""
from shutil import disk_usage

import bpy

from . import catalog, edited_preview, focus_memory

_MIB = 1 << 20
# The completed compositor frame has already been stable for 350 ms
# before edited_preview marks it settled. Skip photos stepped over quickly.
_DWELL = .5
_RETRY = 3.


def _enough_space(size, native):
    """Estimate from the actual orientation and sensor area of the Reader."""
    if min(size) <= 0 or native <= 0:
        return False
    pixels = native * round(native * min(size) / max(size))
    # Leave space for linear buffers, compositing, masks and the Film scan.
    # These guards apply only to unsolicited work. Zoom and export still
    # use their own demand-driven paths on memory-constrained machines.
    if focus_memory.available() < 768 * _MIB + pixels * 112:
        return False
    try:
        return disk_usage(catalog.cache_dir()).free >= 1024 * _MIB + pixels * 48
    except OSError:
        return False


class IdleCanvas:
    """Keep only scalar identifiers and immutable snapshots across UI ticks."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.frame = None
        self.after = 0.
        self.check_pressure = 0.
        self.retain = False
        self.prepared = None
        self.prepared_view = None
        self.released = None

    def _hold(self, now):
        if now >= self.check_pressure:
            self.check_pressure = now + 2.
            # Do not bounce back to a proxy just because a large photo fits
            # the window. Keep the old downshift under real memory pressure.
            self.retain = focus_memory.available() >= 512 * _MIB
        return self.retain

    def choose(self, photo, views, native, requested, now, busy, interacting):
        """Return a target tier and whether it came from automatic refinement."""
        current = max(photo.image.size)
        if (bpy.app.background or not native or requested == 0 or
                (requested and requested > current)):
            self.frame = None
            return requested, False
        scene = photo.scene
        if not any(w.scene == scene and w.workspace.get('blender_raw_workspace')
                   for w in bpy.context.window_manager.windows):
            self.frame = None
            return requested, False
        if current >= native:
            self.frame = None
            if requested:
                if self._hold(now):
                    return None, False
                # After a pressure-driven downshift the released memory can
                # immediately look sufficient again. Wait for a new selection.
                self.released = photo.uid
            return requested, False
        if self.released == photo.uid:
            return requested, False
        token = edited_preview._settled
        if interacting or (self.prepared_view and views != self.prepared_view):
            self.prepared_view = None
        if (interacting or not token or token[0] != scene.as_pointer() or token[1] != photo.uid
                or token[-1] != photo.decode_key or not any(v.detail_visible for v in views)):
            self.frame = None
            return requested, False
        # The first completed Reader can already prepare files in parallel
        # with Film. Don't repeat its dwell once the same view settles.
        prepared = self.prepared == (photo.uid, photo.decode_key)
        joined = prepared and not busy and self.prepared_view == views
        if not self.frame or token is not self.frame[0] or views != self.frame[1]:
            self.frame = token, views
            self.after = now if joined else now + (.12 if busy else _DWELL)
        if now < self.after or (busy and prepared):
            return requested, False
        if (not _enough_space(photo.image.size, native)
                or edited_preview._signature(scene) != token
                or catalog.request(photo, 'preview')['key'] != photo.decode_key):
            self.after = now + _RETRY
            return requested, False
        if not busy:
            self.prepared_view = None
        return 0, True
