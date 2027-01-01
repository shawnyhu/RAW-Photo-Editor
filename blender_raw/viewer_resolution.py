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


def _canvas_bytes(pixels):
    return 768 * _MIB + pixels * 112


def idle_jpeg_limit(size, native):
    """Budget a disk-only JPEG worker when the full composite cannot fit."""
    # The proxy aspect is rounded. Allow an extra proxy pixel per edge,
    # and require the worker to verify the JPEG header before allocating.
    pixels = native * round(native * min(size) / max(size))
    if not 12_000_000 < pixels <= 33_000_000:
        return 0
    limit = min(33_000_000, pixels + native * (native // max(size) + 2))
    available = focus_memory.available()
    # No allocation during elevated pressure (reported as zero). Leave
    # headroom for the foreground, ICC conversion, strips and the decoder.
    if not (1024 * _MIB + limit * 32 <= available < _canvas_bytes(pixels)):
        return 0
    if disk_usage(catalog.cache_dir()).free < 2048 * _MIB + limit * 96:
        return 0
    return limit


def _enough_space(size, native):
    """Estimate from the actual orientation and sensor area of the Reader."""
    if min(size) <= 0 or native <= 0:
        return False
    pixels = native * round(native * min(size) / max(size))
    # Leave space for linear buffers, compositing, masks and the Film scan.
    # These guards apply only to unsolicited work. Zoom and export still
    # use their own demand-driven paths on memory-constrained machines.
    if focus_memory.available() < _canvas_bytes(pixels):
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
        self.space_blocked = False
        self.reclaims = 0
        self.disk_attempted = False

    def _hold(self, now):
        if now >= self.check_pressure:
            self.check_pressure = now + 2.
            # Do not bounce back to a proxy just because a large photo fits
            # the window. Keep the old downshift under real memory pressure.
            self.retain = focus_memory.available() >= 512 * _MIB
        return self.retain

    def choose(self, photo, views, native, requested, now, busy, interacting, *, decoded=False):
        """Return a target tier and whether it came from automatic refinement."""
        self.space_blocked = False
        size = catalog.preview_size(photo.image)
        current = max(size)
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
            # A completed original still needs a stable view, but not the
            # extra half-second for deciding whether to start a disk read.
            # Keep all signature, source and pressure checks below.
            self.after = now if joined else now + (.12 if busy or decoded else _DWELL)
        if now < self.after or (busy and prepared):
            return requested, False
        if not _enough_space(size, native):
            # One opportunity per actual check, never on a debounce tick.
            self.space_blocked = not busy
            self.after = now + _RETRY
            return requested, False
        if (edited_preview._signature(scene) != token
                or catalog.request(photo, 'preview')['key'] != photo.decode_key):
            self.after = now + _RETRY
            return requested, False
        if not busy:
            self.prepared_view = None
        return 0, True
