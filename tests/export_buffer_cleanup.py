# SPDX-License-Identifier: GPL-3.0-or-later
"""Fail after partial decode and before rendering, and check per-item cleanup."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import bpy

from bl_ext.user_default.raw_photo_editor import jobs, spektrafilm_engine, worker


def check(folder):
    package = Mock()
    package.spektrafilm_engine = spektrafilm_engine
    photo = package.catalog.lookup_photo.return_value
    photo.uid = 'test'
    photo.name = 'fixture'
    source, variant, dirty = Mock(is_dirty=False), Mock(is_dirty=False), Mock(is_dirty=True)
    def decode(*args, **kwargs):
        # Even failed items run inside the same logical export session.
        batches.append(spektrafilm_engine._batch.get())
        return source

    batches = []
    package.catalog.ensure_full.side_effect = decode
    package.catalog.ensure_developer_full.side_effect = [
        variant, RuntimeError('second variant failed'), variant, dirty]
    package.compositor.export_scene.side_effect = RuntimeError('render setup failed')
    inputs = ([photo], [(photo, Mock(instance_uid='A')), (photo, Mock(instance_uid='B'))], False)
    report = folder / 'events.jsonl'
    items = [dict(name=str(i), uid=photo.uid, path=str(folder / f'{i}.exr')) for i in range(2)]
    req = dict(items=items, report=str(report), bindings={}, format_override='', staging=str(folder))
    with patch.object(worker, '_load_snapshot', return_value=package), \
         patch.object(worker, '_render_inputs', return_value=inputs), \
         patch.object(worker.traceback, 'print_exc'), \
         patch.object(spektrafilm_engine._Batch, 'reset') as reset:
        worker.export_batch(req)
        # Before decoding each non-film photo, on each failure and at session exit.
        assert reset.call_count == 5
    assert batches[0] is batches[1] and batches[0] is not None
    assert spektrafilm_engine._batch.get() is None
    results = [json.loads(line) for line in report.read_text().splitlines()]
    assert [entry.get('error') for entry in results if 'ok' in entry] == [
        'second variant failed', 'render setup failed'], results
    assert source.buffers_free.call_count == variant.buffers_free.call_count == 2
    dirty.buffers_free.assert_not_called()
    assert list(folder.iterdir()) == [report]


with TemporaryDirectory() as tmp:
    check(Path(tmp))
print('PASS failed batch items release clean buffers and preserve dirty images')

# A hung decoder must not interrupt cleanup of later jobs on file load.
slow, done, first, second = Mock(), Mock(), Mock(), Mock()
slow.poll.return_value = None
slow.wait.side_effect = [subprocess.TimeoutExpired('decoder', 15), -9]
done.poll.return_value = 0
with patch.object(jobs, '_active', {('a',): (slow, first, {}), ('b',): (done, second, {})}):
    jobs.stop_previews()
    assert not jobs._active
slow.kill.assert_called_once_with()
done.terminate.assert_not_called()
first.cleanup.assert_called_once_with()
second.cleanup.assert_called_once_with()
print('PASS timed-out preview decoder cannot block cleanup of other previews')


def check_private_groups():
    groups = bpy.data.node_groups
    before = set(groups)
    first, second, child, retained, unrelated = [
        groups.new(name, 'CompositorNodeTree')
        for name in ('First', 'Second', 'Shared child', 'Still in use', 'Unrelated')]
    for parent in (first, second):
        parent.nodes.new('CompositorNodeGroup').node_tree = child
    unrelated.nodes.new('CompositorNodeGroup').node_tree = retained
    worker._release_export_groups([first, child, second, retained])
    assert set(groups) == before | {retained, unrelated}
    groups.remove(unrelated)
    groups.remove(retained)
    assert set(groups) == before


check_private_groups()
print('PASS only unreferenced worker groups are discarded, including shared children')
