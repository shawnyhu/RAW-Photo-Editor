# SPDX-License-Identifier: GPL-3.0-or-later
"""Timing experiment for a stationary 3600x2400 six-card Fit, never part of the add-on.

Use a disposable installed profile and the generated chart only. Before
adaptive_preview_ui.py pass -P tests/fit_reader_probe.py and set
RPE_FIT_READER to 'normal' or 'idle'. Both modes observe the same idle point.
Only the second loads Reader while Film is running. Neither binds it early.
"""
from pathlib import Path
import os
import sys
from time import monotonic

import bpy

from bl_ext.user_default.raw_photo_editor import adaptive_preview, catalog, film_preview, viewport_tile

mode = os.environ['RPE_FIT_READER']
assert not bpy.app.background and mode in ('normal', 'idle')
assert any(Path(arg).name == 'adaptive_preview_ui.py' for arg in sys.argv)
assert {'--trace-passive', '--trace-gaps', '--six-stages'} <= set(sys.argv)
poll = film_preview._poll_job
load = catalog._cached_image
first = None
observed = False
priming = False


def measure(req, *args, **kwargs):
    start = monotonic()
    image = load(req, *args, **kwargs)
    duration = monotonic() - start
    if tuple(image.size) == (3600, 2400):
        print('PERF_LOAD', mode, kwargs.get('role', 'photo'), 'idle' if priming else 'publish',
              image.session_uid, f'{duration * 1000:.4f}', flush=True)
    return image


def trial(job, active, now):
    global first, observed, priming
    if (job and job.deferred and not observed and not job.cancelled and job.key in active
            and job.signature == film_preview._seen.get(job.key)
            and not job.done.is_file() and job.done.with_name('native-claim').is_file()):
        if first is None:
            first = now
        elif now - first >= .75:
            observed = True
            pending = job.deferred
            scene = active[job.key][0]
            fit = viewport_tile._at_fit
            if (fit and fit.prebind is pending.token and not viewport_tile.active()
                    and not pending.invalidated() and not adaptive_preview._modal()
                    and not film_preview.jobs.export_running() and pending.files_current()
                    and adaptive_preview.preview_view.capture_views(scene) == (fit.view,)
                    and not job.done.with_name('native-finished').is_file()):
                print('PERF_IDLE_POINT', mode, f'{now-first:.4f}', flush=True)
                if mode == 'idle':
                    priming = True
                    try:
                        catalog._cached_image(dict(output=str(pending.path), key=pending.path.stem))
                    finally:
                        priming = False
                    return job
    return poll(job, active, now)


catalog._cached_image = measure
film_preview._poll_job = trial
