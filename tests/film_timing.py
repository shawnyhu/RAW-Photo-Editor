# SPDX-License-Identifier: GPL-3.0-or-later
"""Check cold detail admission without relying on system speed or load."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from bl_ext.user_default.raw_photo_editor import film_timing as timing, viewport_tile as tile


size = (3600, 2400)
recipe = dict(film='fujifilm_eterna_250', grain=True, grain_model=1, frame=1.)
plan = dict(padded=(100, 200, 1100, 1700))
pixels = 1_500_000
start = 100.


def begin(device='metal', **changes):
    return timing.Scan.begin(device, {**recipe, **changes}, size, start)


def allowed(job, elapsed):
    return tile._cold_window(job, plan, start + elapsed)


with TemporaryDirectory() as folder:
    job = SimpleNamespace(scan=begin(), done=Path(folder)/'done.json', retire_at=0.,
                          draft=False, cancelled=False)
    assert not allowed(job, .15)
    job.scan = begin('software')
    assert allowed(job, .15) and not allowed(job, 30.)
    assert job.scan.window(start, pixels*2)[1] > job.scan.window(start, pixels)[1]
    job.scan = begin('vulkan')
    assert not allowed(job, .15)  # no software rate for a hardware device
    job.scan = begin()
    for elapsed in (0., float('nan'), -1, 3600., None):
        job.scan.finished(size, elapsed)
    job.scan.finished((1024, 683), 40.)
    job.scan.finished(None, 1.)
    assert not timing._whole
    for elapsed in (11., 12., 92.):
        job.scan.finished(size, elapsed)
    job.scan = begin(frame=2.)
    assert job.scan.window(start, pixels)[0] == 12.
    assert allowed(job, .15) and not allowed(job, 10.)
    assert not allowed(job, 37.)
    assert begin(grain=False).window(start, pixels)[0] < 2.
    assert begin(film='other').window(start, pixels)[0] < 4.
    job.scan.painted(pixels, 9.)
    assert allowed(job, 1.) and not allowed(job, 3.)
    job.scan.overlapped = True
    job.scan.finished(size, 92.)
    assert len(timing._whole) == 3
    for key in ('draft', 'cancelled', 'retire_at'):
        with patch.object(job, key, True):
            assert not allowed(job, .15)
    # Once writing begins, the overlay has lost. Never read these pixels.
    for name in ('result.exr', 'done.json'):
        path = Path(folder)/name
        path.write_bytes(b'incomplete')
        with patch.object(tile, '_pan_headroom', side_effect=AssertionError('unneeded memory query')):
            assert not tile._start_cold(None, plan, job, start + .15)
    for _ in range(64):
        scan = begin()
        scan.finished(size, 1.)
        scan.painted(pixels, 2.)
    assert len(timing._whole) == 32 and len(timing._cold) == 16
    assert scan.window(start, pixels)[0] == 1.
print('PASS bounded service estimates, early/late zoom, software vs GPU, cold cost and publication')
