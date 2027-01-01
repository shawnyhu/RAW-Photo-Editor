# SPDX-License-Identifier: GPL-3.0-or-later
"""Order disjoint crops of an already computed, full-resolution Film scan."""
from math import isfinite


_EDGE = 512
_MIN_BAND = 64


def _core(lo, hi, focus):
    # Leave a useful band on either side or move the core to that edge.
    # This also keeps the outer feather entirely within one piece per axis.
    if hi - lo <= _EDGE + 2 * _MIN_BAND:
        return lo, hi
    start = round(focus) - _EDGE // 2
    if start - lo < _MIN_BAND:
        return lo, lo + _EDGE
    if hi - (start + _EDGE) < _MIN_BAND:
        return hi - _EDGE, hi
    return start, start + _EDGE


def plan(visible, center, size):
    """Cover the visible image once, focus first, in at most five crops.

    Input and output boxes are bottom-origin, half-open (x0, y0, x1, y1)
    in full-resolution pixels. The focus (u, v) is normalized to the entire
    image (width, height). A pan can move it beyond an edge. Invalid or
    empty intersections return (). The caller budgets the whole rectangle.
    """
    try:
        left, bottom, right, top = visible
        width, height = size
        u, v = center
        if (not all(type(n) is int for n in (left, bottom, right, top, width, height))
                or not isfinite(u) or not isfinite(v)):
            return ()
        left, bottom = max(0, left), max(0, bottom)
        right, top = min(width, right), min(height, top)
        if left >= right or bottom >= top:
            return ()
        cx = max(left, min(right, u * width))
        cy = max(bottom, min(top, v * height))
    except (TypeError, ValueError, OverflowError):
        return ()

    x, r = _core(left, right, cx)
    y, t = _core(bottom, top, cy)
    # Split the longer dimension along the central strip. Give each
    # remaining corner to exactly one of the two perpendicular bands.
    if right - left >= top - bottom:
        bands = ((left, y, x, t), (r, y, right, t),
                 (left, bottom, right, y), (left, t, right, top))
    else:
        bands = ((x, bottom, r, y), (x, t, r, top),
                 (left, bottom, x, top), (r, bottom, right, top))

    def priority(box):
        x0, y0, x1, y1 = box
        # Each band touches a side of the core. Resolve ties by crop cost.
        return max(x0 - cx, cx - x1, y0 - cy, cy - y1), (x1 - x0) * (y1 - y0)

    sides = (b for b in bands if b[0] < b[2] and b[1] < b[3])
    return ((x, y, r, t), *sorted(sides, key=priority))
