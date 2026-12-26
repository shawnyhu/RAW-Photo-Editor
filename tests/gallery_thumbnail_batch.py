# SPDX-License-Identifier: GPL-3.0-or-later
"""Run in Blender with the extension installed. Test the actual Gallery worker."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import catalog, jobs


def settle():
    deadline = time.monotonic() + 60
    while jobs._active or jobs._thumbnails or jobs._pending:
        assert time.monotonic() < deadline, 'Gallery decoder stalled'
        jobs.tick()
        time.sleep(.025)


def run(folder):
    source = folder/'original.jpg'
    out = oiio.ImageOutput.create(str(source))
    assert out.open(str(source), oiio.ImageSpec(480, 240, 3, oiio.UINT8))
    assert out.write_image(np.arange(480*240*3, dtype=np.uint8).reshape(240, 480, 3))
    assert out.close()
    original = source.read_bytes()
    names = [f'still-{i}.jpg' for i in range(6)]
    for i, name in enumerate(names):
        (folder/name).write_bytes(b'bad JPEG' if i == 1 else original)
    assert bpy.ops.blender_raw.import_photos(directory=str(folder), files=[{'name': n} for n in names]) == {'FINISHED'}
    photos = catalog.library(bpy.context).photos
    a, broken, c, d, e, f = photos
    # Make the batch boundary deterministic even on a slow filesystem.
    clock = Mock()
    clock.monotonic.return_value = 1.
    start = jobs._start
    with patch.object(jobs, 'time', clock), patch.object(jobs, '_start', wraps=start) as calls:
        jobs.prioritize_thumbnails([(5, f, 0, 0), (0, a, 0, 0)])
        jobs.tick()
        assert list(jobs._active) == [(f.uid, 'thumb')]
        assert calls.call_count == 1
        assert [item['uid'] for item in calls.call_args.args[0]['items']] == [
            p.uid for p in (f, a, broken, c, d, e)]
        # Removing a member of a running batch must not drop the other jobs.
        jobs.stop_previews({c.uid})
        assert not jobs._active and set(jobs._thumbnails) == {p.uid for p in (a, broken, d, e, f)}
    jobs.thumbnail_later(c)
    with patch.object(jobs, '_start', wraps=start) as calls:
        jobs.tick()
        jobs.open_preview(d)
        jobs.tick()
        assert len(jobs._active) <= 2
        assert any(call.args[0]['mode'] == 'preview' for call in calls.call_args_list)
        settle()
    assert d.image and tuple(d.image.size) == (480, 240) and not d.error
    assert broken.get('thumbnail_error') and not broken.thumbnail_path
    good = [a, c, d, e, f]
    for photo in good:
        assert photo.get('thumbnail_bytes') == Path(photo.thumbnail_path).read_bytes()
        assert (folder/photo.name).read_bytes() == original
    with patch.object(jobs, '_start', side_effect=AssertionError('Warm Gallery started a decoder')):
        for photo in good:
            photo.thumbnail_path = ''
            jobs.thumbnail_later(photo)
        settle()
        assert all(photo.thumbnail_path for photo in good)
    # Simulate a native exit between items. Publish the first thumbnail while
    # still running, fail only the interrupted file and requeue the rest.
    items = []
    for i, photo in enumerate((a, c, d)):
        req = catalog.request(photo, 'thumb')
        items.append(dict(uid=photo.uid, key=req['key'], output=str(folder/f'{i}.jpg'),
                          cache=req['output']))
        photo.thumbnail_path = ''
        if i:
            Path(req['output']).unlink()
    with TemporaryDirectory() as scratch:
        (Path(scratch)/'worker.log').write_text('test failure')
        failed = Mock(name='scratch')
        failed.name = scratch
        jobs._poll_thumbnails(failed, items, False)
        assert a.thumbnail_path and not c.thumbnail_path and len(items) == 2
        jobs._poll_thumbnails(failed, items, True)
        assert c.get('thumbnail_error') == 'test failure' and list(jobs._thumbnails) == [d.uid]
    settle()
    assert d.thumbnail_path and not d.get('thumbnail_error')
    jobs.thumbnail_later(c)
    settle()
    assert c.thumbnail_path and not c.get('thumbnail_error')
    print('PASS Gallery batches, visible priority, cancellation, corrupt input, interactive slot, warm cache and recovery')


with TemporaryDirectory() as root:
    folder = Path(root)
    cache = folder/'cache'
    cache.mkdir()
    with patch.object(catalog, 'cache_dir', return_value=cache):
        try:
            run(folder)
        finally:
            jobs.stop_previews()
