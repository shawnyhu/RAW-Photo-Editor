# SPDX-License-Identifier: GPL-3.0-or-later
"""Test-only experiment on the synthetic DNG from adaptive_preview_ui.

Prepend -P tests/film_decode_trial.py to the --reader-zoom --raw-dng
--trace-gaps command. Only in that isolated process, overlap decoding with
the proxy Film pass. The ordinary UI scheduler still owns publication.
"""
from pathlib import Path
import sys
from time import monotonic

from bl_ext.user_default.raw_photo_editor import adaptive_preview as preview, catalog, film_preview, jobs

flags = set(sys.argv[sys.argv.index('--') + 2:])
assert flags - {'--trace-draw'} == {'--raw-dng', '--reader-zoom', '--trace-gaps'}


def trial():
    original = film_preview._interactive

    def schedule(key, scene, node, scratch, direct, token, draft, *, deferred=None):
        job = original(key, scene, node, scratch, direct, token, draft, deferred=deferred)
        if draft or not direct or deferred:
            return job
        photo = catalog.lookup_photo(scene, scene.get('blenderraw_photo_id'))
        if not photo or Path(photo.filepath).name != 'red.dng':
            return job
        film_preview._interactive = original
        assert preview.bound_limit(photo) and not preview._worker and not jobs.export_running()
        assert preview.source_edge(photo) == 3600 and len(scene.compositor_effects) == 6
        assert preview.viewer_resolution._enough_space(photo.image.size, 3600)
        req = catalog.request(photo, 'preview', preview_limit=0)
        assert not Path(req['output']).exists()
        preview._worker = preview._start_decode(photo.uid, req, monotonic())
        preview._worker.intent = scene.session_uid, photo.uid, photo.decode_key, 0
        print('PERF_TRIAL concurrent decode', flush=True)
        return job

    film_preview._interactive = schedule


trial()
