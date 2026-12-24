# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare Smart, Global and Center on a local RAW with no external services.

blender -b --offline-mode --python-exit-code 1 -P tests/smart_exposure_raw.py -- photo.dng
The percentages count channel excursions over scene-linear 1, before the display transform.
"""
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import metering, raw_backend, smart_exposure


def compare(source, path, preview):
    raw_backend.decode(str(source), str(path), dict(camera_input='AUTO', look='NONE',
                                                 preview=preview, white_balance='CAMERA',
                                                 temporary_output=True))
    meters = metering._read_exr(path)
    reading = smart_exposure.read(str(path), path.stat().st_mtime_ns, path.stat().st_size)
    meters = dict(AsShot=0., Global=meters['GLOBAL'], Center=meters['CENTER'], Smart=reading.ev)
    highs = dict.fromkeys(meters, 0)
    with closing(oiio.ImageInput.open(str(path))) as reader:
        spec = reader.spec()
        for y in range(0, spec.height, 64):
            rows = reader.read_scanlines(0, 0, y, min(y+64, spec.height), 0, 0, 3, oiio.FLOAT)
            maximum = rows.max(axis=2)
            for mode, ev in meters.items():
                highs[mode] += int(np.count_nonzero(maximum*2**ev > 1.))
        print('SMART_RAW', json.dumps(dict(size=[spec.width, spec.height], ev=meters, basis=reading.basis,
                                           faces=reading.faces, above_one_percent={
                                               k: 100*v/(spec.width*spec.height) for k, v in highs.items()})),
              flush=True)


with TemporaryDirectory() as directory:
    for i, filename in enumerate(sys.argv[sys.argv.index('--')+1:]):
        for preview in (True, False):
            path = Path(directory) / f'{i}-{int(preview)}.exr'
            compare(Path(filename).resolve(), path, preview)
            path.unlink()
