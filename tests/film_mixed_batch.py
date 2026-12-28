# SPDX-License-Identifier: GPL-3.0-or-later
"""Alternate two resolutions in a single installed six-node export batch.

On a 7 GiB Apple Silicon host use --expect-protection to require automatic
protection on the large frames. The default large chart is 6102 x 4068.
With --compare-preview, render each identical Film input in an independent
serial preview session too. Neither its pixels nor its time enter the export.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from contextvars import copy_context
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import bpy
import numpy as np

from bl_ext.user_default import raw_photo_editor as addon
from bl_ext.user_default.raw_photo_editor import catalog, spektrafilm_engine as engine, worker


def run(folder, options):
    helpers = runpy.run_path(str(Path(__file__).with_name('jpeg_workflow_render.py')))
    small, large = options.small_width, options.large_width
    sequence = [small, large, small, large, small]
    inputs = {}
    for width in (small, large):
        source = folder / f'chart-{width}.jpg'
        helpers['make_chart'](source, width, round(width * 2 / 3), icc=True)
        photo = helpers['setup'](source)
        inputs[width] = dict(uid=photo.uid, name=photo.name)
    items = [dict(**inputs[width], path=str(folder / f'out-{i}.jpg'))
             for i, width in enumerate(sequence)]
    request = dict(items=items, report=str(folder / 'events.jsonl'), bindings={},
                   staging=str(folder), format_override='')
    groups = {g.session_uid for g in bpy.data.node_groups}
    scenes = {s.session_uid for s in bpy.data.scenes}
    render = engine.render_rgba
    report = worker._report_event
    mode = engine._library().photo_film_last_memory_mode if sys.platform == 'darwin' else None
    runs = []
    refs = {}
    native = []
    started = None

    def observe_render(*args, **kwargs):
        overhead = 0.
        if options.compare_preview:
            # Render first, then drop the large output before allocating its
            # export reference. The two sessions have independent handles.
            start = perf_counter()
            live = context.run(render, *args, **kwargs)
            duration = perf_counter() - start
            live_mode = mode() if mode else 0
            live_digest = hashlib.sha256(live).hexdigest()
            del live
            overhead = perf_counter() - start
        pixels = render(*args, **kwargs)
        memory_mode = mode() if mode else 0
        width = sequence[len(runs)]
        assert pixels.shape == (round(width * 2 / 3), width, 4) and pixels.dtype == np.float32
        before = perf_counter()
        digest = hashlib.sha256(pixels).hexdigest()
        if options.compare_preview:
            assert (live_digest, live_mode) == (digest, memory_mode), (width, live_mode, memory_mode)
            print('PREVIEW_MIXED', len(runs) + 1, width, live_mode, preview.created, preview.reused,
                  round(duration, 4), live_digest, flush=True)
        native.append((memory_mode, digest, perf_counter() - before + overhead))
        return pixels

    def observe_event(log, event):
        nonlocal started
        if event.get('stage') == 'Developing':
            started = perf_counter()
        report(log, event)
        if 'ok' not in event:
            return
        assert event['ok'], event
        index = len(runs)
        assert event['uid'] == items[index]['uid'] and event['path'] == items[index]['path']
        width = sequence[index]
        assert len(native) == index + 1
        memory_mode, film, hash_seconds = native[index]
        elapsed = perf_counter() - started - hash_seconds
        if width == small:
            assert memory_mode == 0, (width, memory_mode)
        elif options.expect_protection:
            assert memory_mode == 1, (width, memory_mode)
        stats = helpers['check_image'](event['path'], width, round(width * 2 / 3), False)
        hashes = (film, stats['sha256'])
        assert refs.setdefault(width, hashes) == hashes, (index, width, hashes)
        assert groups == {g.session_uid for g in bpy.data.node_groups}
        assert scenes == {s.session_uid for s in bpy.data.scenes}
        assert not any(folder.rglob('*.exr'))
        images = len(bpy.data.images)
        if index >= 2:
            assert images == runs[1]['images'], (index, images, runs[1]['images'])
        runs.append(dict(width=width, mode=memory_mode, seconds=round(elapsed, 4),
                         images=images, groups=len(groups), scenes=len(scenes),
                         film_sha256=film, sha256=stats['sha256']))
        print('MIXED_BATCH_ITEM', index + 1, json.dumps(runs[-1]), flush=True)

    with ExitStack() as stack:
        if options.compare_preview:
            preview = stack.enter_context(engine.preview_session())
            context = copy_context()
        batch = stack.enter_context(engine.export_session())
        stack.enter_context(patch.object(engine, 'render_rgba', observe_render))
        stack.enter_context(patch.object(worker, '_report_event', observe_event))
        worker._export_items(request, addon, batch)
        assert batch.created + batch.reused == len(sequence)
        if options.compare_preview:
            assert preview.created + preview.reused == len(sequence)
            if options.require_reuse:
                assert preview.created == 1 and preview.reused == len(sequence) - 1
    assert len(runs) == len(sequence) and refs[small] != refs[large]
    print('PASS mixed six-node batch, identical repeated FP32 and JPEG pixels, stable groups, modes',
          [run['mode'] for run in runs], flush=True)


parser = ArgumentParser(description=__doc__)
parser.add_argument('--installed', action='store_true')
parser.add_argument('--small-width', type=int, default=1536)
parser.add_argument('--large-width', type=int, default=6102)
parser.add_argument('--expect-protection', action='store_true')
parser.add_argument('--compare-preview', action='store_true')
parser.add_argument('--require-reuse', action='store_true')
options = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
assert 192 <= options.small_width < options.large_width
assert not options.require_reuse or options.compare_preview
assert bpy.app.background and not catalog.library(bpy.context).photos
assert not engine.backend_error(), engine.backend_error()
if sys.platform == 'darwin':
    assert 'SPEKTRAFILM_SCRATCH_STORAGE' not in os.environ
    assert 'SPEKTRAFILM_PASS_TIMING' not in os.environ
with TemporaryDirectory(prefix='mixed-film-') as tmp, patch.object(catalog, 'cache_dir', return_value=Path(tmp)):
    run(Path(tmp), options)
