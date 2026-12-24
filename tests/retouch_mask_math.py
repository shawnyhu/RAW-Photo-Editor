# SPDX-License-Identifier: GPL-3.0-or-later
"""Normalized portrait selection and brush replay in Blender 5.3.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/retouch_mask_math.py
Installed copy: omit --factory-startup and append -- --installed.
"""
from pathlib import Path
import sys

import numpy as np

if '--installed' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import retouch_mask as rm
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from blender_raw import retouch_mask as rm


def person(cx, cy=.5):
    angles = np.arange(36) * (np.pi / 18)
    oval = np.column_stack((cx + .16*np.sin(angles), cy - .32*np.cos(angles)))
    return {'box': [cx-.16, cy-.32, cx+.16, cy+.32], 'oval': oval.tolist()}


def stroke(points, mode='ADD', target=-1, radius=.05, strength=1., hardness=.5):
    return dict(points=points, mode=mode, target=target, radius=radius,
                strength=strength, hardness=hardness)


def people_and_resolution():
    faces = [person(.25), person(.75)]
    edits = rm.new(faces)
    assert not rm.encode(edits)
    edits.update(weights=[.65, 0.], rest=0.)
    edits['strokes'] = [stroke([[.25, .5]], 'ERASE', target=0),
                        stroke([[.75, .5]], target=1),
                        stroke([[.5, .8]], strength=.4)]
    saved = rm.encode(edits)
    assert rm.decode(saved, faces) == edits
    for w in (128, 512, 2048):
        image = np.ones((w//2, w), np.float32)
        auto = rm.base(image, faces, edits)
        result = rm.render(image, faces, edits)
        assert result.dtype == np.float32 and image.min() == 1
        assert auto[w//4, w//4] == auto.max() == np.float32(.65)
        assert result[w//4, w//4] == 0
        assert result[:, 3*w//5:].max() == 0
        assert result[int(.4*w), w//2] == np.float32(.4)
        assert result[0].max() == 0
        assert (result[:, :w//2] > 0).any()
    # A missing or newly acquired face must never inherit someone else's local brush.
    shifted = rm.decode(saved, [person(.76), person(.255), person(.5)])
    assert shifted['weights'] == [0., .65, 0.]
    assert [s['target'] for s in shifted['strokes']] == [1, 0, -1]
    missing = rm.decode(saved, [person(.75)])
    assert missing['weights'] == [0.]
    assert [s['target'] for s in missing['strokes']] == [0, -1]
    absent = rm.decode(saved, [])
    assert absent['rest'] == 0 and absent['strokes'] == edits['strokes'][-1:]
    for invalid in ('bad', saved.replace('"target":0', '"target":9'),
                    saved.replace('"radius":0.05', '"radius":NaN')):
        try:
            rm.decode(invalid, faces)
        except ValueError:
            continue
        raise AssertionError('Malformed mask accepted')
    print('PASS per-face weights, save/load, reordered or missing detections and resolution replay')


def brush_math():
    image = np.zeros((300, 600), np.float32)
    # Cross multiple tile boundaries, leave the canvas and retrace the same path.
    path = [[-.1, .2], [1.1, .2], [-.1, .2], [-.1, .2]]
    drag = stroke(path, strength=.5)
    original = image.copy()
    brush = rm.Brush(image, original, [], drag)
    assert brush.point(*path[0]) is None
    for xy in path[1:-1]:
        assert brush.point(*xy) is not None
    assert brush.point(*path[-1]) is None
    assert image[60].min() == image.max() == .5
    assert image[90:].max() == 0
    assert 0 < image[82, 20] < image[76, 20] < .5
    result = original.copy()
    rm.paint(result, original, [], drag)
    np.testing.assert_array_equal(result, image)
    rm.paint(result, original, [], drag)
    assert result[60].min() == result.max() == .75
    rm.paint(result, original, [], stroke(path, 'ERASE', strength=.5))
    assert result[60].min() == result[60].max() == .375
    # The same gesture must be independent of mouse event frequency.
    direct, sampled = original.copy(), original.copy()
    rm.paint(direct, original, [], stroke([[0., 0.], [1., 1.]]))
    rm.paint(sampled, original, [], stroke([[x, x] for x in np.linspace(0, 1, 500)]))
    np.testing.assert_allclose(direct, sampled, atol=1e-5)
    assert direct[0, 0] == direct[-1, -1] == 1
    # Restore a mixture of added and removed pixels to a fractional weighted base.
    mask = np.ones_like(original)
    edits = rm.new([])
    edits['rest'] = .6
    edits['strokes'] = [stroke([[.25, .5]]), stroke([[.75, .5]], 'ERASE'),
                        stroke([[.25, .5], [.75, .5]], 'RESTORE', radius=.12)]
    np.testing.assert_allclose(rm.render(mask, [], edits), .6, atol=1e-6)
    print('PASS incremental and saved brushes, soft edges, clipping, overlap and weighted restore')


def overlap():
    people = [person(.39), person(.61)]
    image = np.ones((256, 512), np.float32)
    edits = rm.new(people)
    edits.update(weights=[.8, 0.], rest=0.)
    cache = {}
    selected = rm.base(image, people, edits, cache=cache)
    assert selected[128, 180] == np.float32(.8)
    assert selected[128, 256:].max() < 1e-6
    # A huge stroke across both faces cannot change the background or touch
    # a neighboring face. Restoring a disabled person's brush is also inert.
    edits['strokes'] = [stroke([[0., .5], [1., .5]], target=i, radius=.4) for i in (0, 1)]
    added = rm.render(np.zeros_like(image), people, edits, cache=cache)
    np.testing.assert_array_equal(rm.base(image, people, edits, cache=cache), selected)
    assert added[128, 180] == added.max() == np.float32(.8)
    assert added[:, 256:].max() == added[:, :80].max() == added[:20].max() == 0
    assert not np.shares_memory(added, image)
    edits.update(weights=[1., 1.], rest=1.)
    edits['strokes'] = [stroke([[0., .5], [1., .5]], 'ERASE', target=0, radius=.4)]
    erased = rm.render(image, people, edits, cache=cache)
    np.testing.assert_array_equal(erased, rm.render(image, people, edits))
    assert erased[128, 180] == 0 and erased[:, 256:].min() == 1
    print('PASS adjacent face protection and target-restricted strokes')


people_and_resolution()
brush_math()
overlap()
print('RETOUCH_MASK_MATH_PASS', flush=True)
