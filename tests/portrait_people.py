# SPDX-License-Identifier: GPL-3.0-or-later
"""Editable portrait geometry survives EXR round trips and changes in resolution.

Run with Python, OpenImageIO, NumPy and ONNX Runtime or in installed Blender:
blender -b --offline-mode --python-exit-code 1 -P tests/portrait_people.py -- --installed
"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import OpenImageIO as oiio

if '--installed' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import portrait_faces, portrait_mask
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    import portrait_faces
    import portrait_mask


def detect(folder, name, rgb):
    source, result = folder / f'{name}.exr', folder / f'{name}-mask.exr'
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    assert oiio.ImageBuf(linear).write(str(source), oiio.FLOAT)
    portrait_mask.process(source, result)
    image = oiio.ImageBuf(str(result))
    spec = image.spec()
    people = json.loads(spec.get_string_attribute('retouch:people'))
    assert spec.get_int_attribute('retouch:faces', -1) == len(people)
    assert tuple(spec.channelnames) == ('R', 'G', 'B')
    return people, image.get_pixels(oiio.FLOAT)


def geometry(people, mask):
    height, width = mask.shape[:2]
    assert len(people) == 2
    for scale in (.5, 1, 3):
        h, w = int(height * scale), int(width * scale)
        coverage = np.zeros((h, w), np.float32)
        for i, person in enumerate(people):
            x0, y0, x1, y1 = person['box']
            x, y = 249 + i * 512, 120  # Cheek of the corresponding astronaut.
            assert 0 <= x0 < x/width < x1 <= 1 and 0 <= y0 < y/height < y1 <= 1
            roi, oval = portrait_faces.face_region(h, w, person)
            assert oval.dtype == np.float32 and 0 <= oval.min() < oval.max() <= 1
            assert np.any((oval > .05) & (oval < .95)), 'Face edge should be feathered'
            assert coverage[roi].max() == 0, 'Another face was picked'
            coverage[roi] = oval
            assert coverage[int(y*scale), int(x*scale)] > .95
            assert coverage[int(y*scale), int((x+120)*scale)] == 0
        if scale == 1:
            assert np.max(mask[..., 0] - coverage) < .005
    for dx in (0, 512):
        assert mask[120, 249+dx, :2].min() > .8
        assert mask[101, 202+dx, 0] < .05  # Eye, inside the oval but protected.
        assert mask[111, 246+dx, 2] > .5  # Under-eye.
        # Full-frame segmentation alone loses both necks in the wide pair.
        neck = mask[177:180, 202+dx:205+dx].mean(axis=(0, 1))
        assert neck[1] > .7 and neck[0] < .05 and neck[2] < .05
        assert mask[194, 237+dx, 1] < .05  # Collar below the neck.


def boundaries(person):
    outline = np.asarray(person['oval'])
    partial = {'oval': outline - (outline[:, 0].mean(), 0)}
    roi, oval = portrait_faces.face_region(512, 1024, partial)
    assert roi[1].start == 0 and oval[:, 0].max() > .5
    for invalid in (None, {}, {'oval': [0]}, {'oval': outline + 1},
                    {'oval': outline * np.nan}, {'oval': outline * 1e20}):
        assert portrait_faces.face_region(512, 1024, invalid) is None


with TemporaryDirectory(prefix='photo-people-') as temporary:
    fixture = Path(__file__).with_name('fixtures') / 'astronaut.png'
    rgb = oiio.ImageBuf(str(fixture)).get_pixels(oiio.FLOAT)
    people, mask = detect(Path(temporary), 'pair', np.tile(rgb, (1, 2, 1)))
    geometry(people, mask)
    boundaries(people[0])
    people, _ = detect(Path(temporary), 'empty', np.full((256, 256, 3), .5, np.float32))
    assert people == []
print('PORTRAIT_PEOPLE_PASS', flush=True)
