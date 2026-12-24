# SPDX-License-Identifier: GPL-3.0-or-later
"""Resolution-independent, top-down edits over a single portrait mask channel."""
import json

import numpy as np

from . import portrait_faces


def new(people):
    return {'faces': [list(p['box']) for p in people], 'weights': [1.] * len(people),
            'rest': 1., 'strokes': []}


def encode(edits):
    """Keep the original detector cache path when no edits remain."""
    if not edits['strokes'] and edits['rest'] == 1 and all(w == 1 for w in edits['weights']):
        return ''
    return json.dumps(edits, separators=(',', ':'), allow_nan=False, default=lambda v: v.item())


def _match(saved, current):
    # Match the most similar boxes first. A detection can disappear, split,
    # or change position in the sorted list between proxy and full resolution.
    scores = []
    for i, (x0, y0, x1, y1) in enumerate(saved):
        area = (x1 - x0) * (y1 - y0)
        for j, (u0, v0, u1, v1) in enumerate(current):
            overlap = max(0., min(x1, u1) - max(x0, u0)) * max(0., min(y1, v1) - max(y0, v0))
            if overlap:
                ratio = overlap / (area + (u1 - u0) * (v1 - v0) - overlap)
                if ratio >= .35:
                    scores.append((-ratio, i, j))
    result = {}
    for _, i, j in sorted(scores):
        if i not in result and j not in result.values():
            result[i] = j
    return result


def decode(text, people):
    """Rebind face-local edits by geometry. Never broaden a missing target."""
    out = new(people)
    if not text:
        return out
    try:
        saved = json.loads(text)
        weights, boxes, rest = saved['weights'], saved['faces'], saved['rest']
        if (len(weights) != len(boxes) or len(boxes) > 64
                or not all(0 <= w <= 1 for w in [*weights, rest])
                or not all(0 <= x0 <= x1 <= 1 and 0 <= y0 <= y1 <= 1 for x0, y0, x1, y1 in boxes)):
            raise ValueError
        mapping = _match(boxes, out['faces'])
        out['rest'] = rest
        out['weights'] = [rest] * len(people)
        for i, j in mapping.items():
            out['weights'][j] = weights[i]
        for stroke in saved['strokes']:
            target = stroke['target']
            if (not isinstance(target, int) or not -1 <= target < len(boxes)
                    or stroke['mode'] not in {'ADD', 'ERASE', 'RESTORE'}
                    or not 0 < stroke['radius'] <= 1 or not 0 <= stroke['strength'] <= 1
                    or not 0 <= stroke['hardness'] <= 1
                    or not all(abs(x) < 1e6 and abs(y) < 1e6 for x, y in stroke['points'])):
                raise ValueError
            if target != -1:
                if target not in mapping:
                    continue
                stroke['target'] = mapping[target]
            out['strokes'].append(stroke)
    except (TypeError, KeyError, ValueError, OverflowError) as exc:
        raise ValueError('Invalid Retouch mask edits') from exc
    return out


def _region(shape, people, index, cache):
    """Cache only geometry. One cache belongs to one photo, scale and detection."""
    key = ('oval', index)
    if cache is None:
        return portrait_faces.face_region(*shape, people[index])
    if key not in cache:
        cache[key] = portrait_faces.face_region(*shape, people[index])
    return cache[key]


def base(mask, people, edits, *, cache=None):
    """Scale automatic coverage per face, favoring protection in overlaps."""
    rest, weights = edits['rest'], edits['weights']
    if all(w == rest for w in weights):
        return mask * rest
    factor = np.full(mask.shape, rest, dtype=np.float32)
    # Apply the least-retouched face last so an excluded face stays protected
    # even when another person's outline overlaps it.
    peak = max(weights)
    for index in sorted(range(len(weights)), key=weights.__getitem__, reverse=True):
        weight = weights[index]
        if weight == rest == peak:
            continue
        region = _region(mask.shape, people, index, cache)
        if region is not None:
            roi, oval = region
            factor[roi] += (weight - factor[roi]) * oval
    factor *= mask
    return factor


def _scope(shape, people, target, cache):
    """Confine local brushwork to the chosen oval, protecting touching faces."""
    region = _region(shape, people, target, cache)
    if region is None:
        return None
    (y, x), oval = region
    for index in range(len(people)):
        if index == target:
            continue
        other = _region(shape, people, index, cache)
        if other is None:
            continue
        (v, u), guard = other
        x0, x1 = max(x.start, u.start), min(x.stop, u.stop)
        y0, y1 = max(y.start, v.start), min(y.stop, v.stop)
        if y0 < y1 and x0 < x1:
            if oval is region[1]:
                oval = oval.copy()  # The unmodified oval is also used for base().
            overlap = guard[y0-v.start:y1-v.start, x0-u.start:x1-u.start]
            oval[y0-y.start:y1-y.start, x0-x.start:x1-x.start] *= overlap == 0
    return (y, x), oval


_TILE = 128


class Brush:
    """One drag, with the same coverage regardless of pointer event rate.

    Hold only touched tiles of the pre-stroke mask. Each line segment moves
    the current pixel toward its goal by at most the strongest dab so far.
    """
    def __init__(self, mask, original, people, stroke, weight=1., *, cache=None):
        self.mask, self.original = mask, original
        self.tiles = {}
        self.previous = None
        self.mode = stroke['mode']
        self.strength = stroke['strength']
        radius = max(.5, stroke['radius'] * max(mask.shape))
        feather = radius * (1 - stroke['hardness'])
        # A hard edge still needs one pixel of antialiasing.
        self.outer = radius + .5 * max(0., 1 - feather)
        self.width = max(1., feather)
        target = stroke['target']
        self.weight = 1. if target == -1 else weight
        self.oval = None
        self.y, self.x = (slice(0, size) for size in mask.shape)
        if target != -1:
            if not 0 <= target < len(people) or not weight:
                self.strength = 0.
                return
            if cache is None:
                cache = {}
            if target not in cache:
                cache[target] = _scope(mask.shape, people, target, cache)
            if cache[target] is None:
                self.strength = 0.
            else:
                (self.y, self.x), self.oval = cache[target]

    def point(self, x, y):
        """Paint to normalized (x, y) and return the dirty bounds or None."""
        if not self.strength:
            return None
        h, w = self.mask.shape
        end = float(x) * w, float(y) * h
        sx, sy = self.previous or end
        self.previous = end
        ex, ey = end
        x0 = max(self.x.start, int(min(sx, ex) - self.outer))
        y0 = max(self.y.start, int(min(sy, ey) - self.outer))
        x1 = min(self.x.stop, int(max(sx, ex) + self.outer) + 1)
        y1 = min(self.y.stop, int(max(sy, ey) + self.outer) + 1)
        if x0 >= x1 or y0 >= y1:
            return None
        dx, dy = ex - sx, ey - sy
        length2 = dx*dx + dy*dy
        for v in range(y0 // _TILE * _TILE, y1, _TILE):
            for u in range(x0 // _TILE * _TILE, x1, _TILE):
                # Skip distant tiles inside the bounding box of a long diagonal.
                if length2:
                    cx, cy = u + _TILE/2 - sx, v + _TILE/2 - sy
                    t = min(1., max(0., (cx*dx + cy*dy) / length2))
                    if (cx-t*dx)**2 + (cy-t*dy)**2 > (self.outer + .71*_TILE)**2:
                        continue
                if (v, u) not in self.tiles:
                    self.tiles[v, u] = self.mask[v:v+_TILE, u:u+_TILE].copy()
                left, right = max(x0, u), min(x1, u + _TILE)
                top, bottom = max(y0, v), min(y1, v + _TILE)
                px = np.arange(left, right, dtype=np.float32) + (.5 - sx)
                py = np.arange(top, bottom, dtype=np.float32)[:, None] + (.5 - sy)
                if length2:
                    t = np.clip((px*dx + py*dy) / length2, 0., 1.)
                    px, py = px - t*dx, py - t*dy
                a = np.clip((self.outer - np.sqrt(px*px + py*py)) / self.width, 0., 1.)
                a *= a * (3 - 2*a) * self.strength
                if self.oval is not None:
                    a *= self.oval[top-self.y.start:bottom-self.y.start, left-self.x.start:right-self.x.start]
                start = self.tiles[v, u][top-v:bottom-v, left-u:right-u]
                roi = np.s_[top:bottom, left:right]
                dest = self.mask[roi]
                if self.mode == 'ADD':
                    np.maximum(dest, start + (self.weight - start)*a, out=dest)
                elif self.mode == 'ERASE':
                    np.minimum(dest, start * (1 - a), out=dest)
                else:
                    goal = self.original[roi]
                    restored = start + (goal - start)*a
                    dest[:] = np.where(goal > start, np.maximum(dest, restored), np.minimum(dest, restored))
        return np.s_[y0:y1, x0:x1]


def paint(mask, original, people, stroke, weight=1., *, cache=None):
    """Apply one complete stroke in place. original is the weighted base."""
    brush = Brush(mask, original, people, stroke, weight, cache=cache)
    for x, y in stroke['points']:
        brush.point(x, y)


def render(mask, people, edits, *, cache=None):
    """Replay the same edits at preview or export resolution."""
    if cache is None:
        cache = {}
    original = base(mask, people, edits, cache=cache)
    result = original.copy() if any(s['mode'] == 'RESTORE' for s in edits['strokes']) else original
    for stroke in edits['strokes']:
        target = stroke['target']
        weight = edits['weights'][target] if target >= 0 else 1.
        paint(result, original, people, stroke, weight, cache=cache)
    return result
