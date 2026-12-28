# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise pan scheduling without starting another renderer.

blender -b --offline-mode --python-exit-code 1 -P tests/viewport_queue.py
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

from bl_ext.user_default.raw_photo_editor import jobs, preview_guard, viewport_tile as queue


def run(folder):
    detail = queue._Detail((), None, (), (3600, 2400), {}, {}, 1., preview_guard.detail_revision)
    worker = Mock()
    worker.poll.return_value = None
    detail.worker = (worker, folder)
    queue._detail = detail

    def next_view(x, now=2.):
        detail.demand = ((x, .5), (320, 240))
        queue._pan(detail, now)

    def complete():
        request = detail.pending
        x, y, r, t = request.box
        np.save(request.path, np.zeros((t-y, r-x, 4), dtype=np.float32))
        queue.load()
        assert request in detail.tiles and not request.path.exists() and not detail.pending

    assert queue.awaiting_first()
    detail.due = 1.5
    next_view(.4, 1.4)
    assert not detail.pending
    with patch.object(jobs, 'export_running', return_value=True):
        next_view(.7)
        assert not detail.pending
    next_view(.15)
    first = detail.pending
    assert first and first.box[0] < 540 < first.box[2]
    next_view(.35)
    next_view(.55)
    assert detail.pending is first
    complete()
    assert not queue.awaiting_first()
    queue._pan(detail, 3.)
    assert detail.pending.box[0] < 1980 < detail.pending.box[2]
    complete()
    second = detail.tiles[-1]

    for x in (.35, .75):
        next_view(x)
        complete()
    next_view(.151)
    assert detail.tiles[-1] is first and not detail.pending
    next_view(.95)
    complete()
    assert len(detail.tiles) == 4 and first in detail.tiles and second not in detail.tiles

    detail.size = (7008, 4672)
    next_view(.35)
    assert not detail.pending
    detail.size = (6000, 4000)
    detail.demand = ((.5, .5), (1800, 1400))
    queue._pan(detail, 4.)
    assert not detail.pending

    # Force the pixel limit before reaching the count limit.
    detail.tiles.clear()
    with patch.object(queue, '_MAX_PIXELS', 170_000):
        next_view(.3)
        complete()
        next_view(.5)
        complete()
        assert len(detail.tiles) == 1
    next_view(.7)
    assert detail.pending
    detail.revision -= 1
    queue.load()
    assert queue._detail is None
    worker.kill.assert_called_once_with()
    assert queue._reap() and Path(folder.name).exists()
    worker.poll.return_value = 1
    assert queue._reap() is None and not Path(folder.name).exists()


with TemporaryDirectory() as root, patch.object(queue, '_redraw'):
    assert not queue.active()
    run(TemporaryDirectory(dir=root))
print('PASS pan coalescing, in-flight request, LRU, memory guards, invalidation and async cleanup')
