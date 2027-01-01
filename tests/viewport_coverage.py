# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with Python or the installed Blender extension in background mode."""
from importlib.util import find_spec
from itertools import combinations
from pathlib import Path
from random import Random
import sys

if find_spec('bpy') is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    from viewport_coverage import plan
else:
    from bl_ext.user_default.raw_photo_editor.viewport_coverage import plan


def check(visible, center, size):
    boxes = plan(visible, center, size)
    width, height = size
    left, bottom, right, top = visible
    left, bottom = max(0, left), max(0, bottom)
    right, top = min(width, right), min(height, top)
    if right <= left or top <= bottom:
        assert not boxes
        return
    assert 1 <= len(boxes) <= 5 and boxes == plan(visible, center, size)
    cx = min(right, max(left, center[0] * width))
    cy = min(top, max(bottom, center[1] * height))
    first = boxes[0]
    assert first[0] <= cx <= first[2] and first[1] <= cy <= first[3]
    assert first[2] - first[0] <= 640 and first[3] - first[1] <= 640
    area = 0
    distances = []
    for x, y, r, t in boxes:
        assert left <= x < r <= right and bottom <= y < t <= top
        area += (r-x) * (t-y)
        distances.append(max(0., x-cx, cx-r)**2 + max(0., y-cy, cy-t)**2)
    assert distances == sorted(distances)
    assert area == (right-left) * (top-bottom)
    for a, b in combinations(boxes, 2):
        assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
    return boxes


def run():
    size = (2400, 1800)
    assert check((100, 200, 740, 840), (.2, .3), size) == ((100, 200, 740, 840),)
    assert check((-45, 1799, 1, 1860), (0., 1.), size) == ((0, 1799, 1, 1800),)
    assert check((-40, 500, 1400, 1900), (-.1, 1.1), size)[0] == (0, 1288, 512, 1800)
    assert check((1000, -30, 2500, 1000), (1.1, -.1), size)[0] == (1888, 0, 2400, 512)
    assert len(check((600, 450, 1800, 1350), (.5, .5), size)) == 5
    assert len(check((0, 0, 2400, 1), (.5, .5), size)) == 3
    assert len(check((0, 0, 1, 1800), (.5, .5), size)) == 3
    assert len(check((0, 0, 10**9, 10**9), (.5, .5), (10**9, 10**9))) == 5
    for visible in (None, (), (1, 2, 3), (0., 0, 1, 1), (0, 0, 0, 2), (2400, 0, 4000, 2)):
        assert plan(visible, (.2, .3), size) == ()
    for center in (None, (), (None, 0), (.1, float('nan')), (float('inf'), .5)):
        assert plan((0, 0, 1, 1), center, size) == ()
    rng = Random(147)
    for _ in range(1000):
        x, y = rng.randrange(-800, 2500), rng.randrange(-800, 1900)
        w, h = rng.randrange(1, 3000), rng.randrange(1, 2300)
        check((x, y, x+w, y+h), ((x + w/2) / size[0], (y + h/2) / size[1]), size)
    print('PASS focus-first coverage, clipped edges, 1000 pans, disjoint bounded crops')


if __name__ == '__main__':
    run()
