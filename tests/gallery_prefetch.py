# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the isolated Gallery decoder in Blender with no display or Film dependency."""
from contextlib import closing
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio

if '--installed' in sys.argv:
    from bl_ext.user_default import raw_photo_editor as addon
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import blender_raw as addon
    addon.register()

catalog, compositor, jobs = addon.catalog, addon.compositor, addon.jobs
prefetch = jobs.gallery_prefetch


def jpeg(path, color, width=480):
    with closing(oiio.ImageOutput.create(str(path))) as writer:
        assert writer.open(str(path), oiio.ImageSpec(width, 320, 3, oiio.UINT8))
        assert writer.write_image(np.full((320, width, 3), color, np.uint8))


def check_budget():
    source = Mock()
    source.spec.return_value = oiio.ImageSpec(6000, 4001, 3, oiio.UINT8)
    source.format_name.return_value = 'jpeg'
    with patch.object(oiio, 'ImageInput') as decoder:
        decoder.open.return_value = source
        try:
            catalog.raster.read('big.jpg', for_resize=True, prefetch=True)
        except ValueError as error:
            assert 'read-ahead' in str(error)
        else:
            raise AssertionError('Unexpected large prefetch')
        source.read_image.assert_not_called()
        source.close.assert_called_once()
    print('PASS large speculative input rejected before pixel allocation')


def check_pixels(candidate, req, folder):
    backend = import_module('.raw_backend', addon.__name__)
    reference = folder / 'reference.exr'
    backend.decode(req['source'], str(reference), req['settings'])
    with (closing(oiio.ImageInput.open(str(reference))) as expected,
          closing(oiio.ImageInput.open(str(candidate))) as actual):
        np.testing.assert_array_equal(actual.read_image(), expected.read_image())
    assert backend.decode_metadata(candidate, include_source_edge=True) == backend.decode_metadata(
        reference, include_source_edge=True)


def check_retry_limits(owner, other):
    for case in ('failure', 'timeout', 'second interruption', 'new selection'):
        process, scratch = Mock(), Mock()
        process.poll.return_value = None
        with (patch.object(prefetch, 'time') as clock,
              patch.object(jobs, '_start', return_value=(process, scratch)) as launch):
            clock.monotonic.return_value = 10.
            prefetch._intent = prefetch._Intent(owner.uid, 0., retry=case == 'second interruption')
            prefetch.tick(True)
            if case != 'failure':
                if case == 'timeout':
                    clock.monotonic.return_value += 61.
                prefetch.tick(case == 'timeout')
                process.kill.assert_called_once()
            if case == 'new selection':
                prefetch._intent = prefetch._Intent(other.uid, 11.)
            process.returncode = process.poll.return_value = -1
            prefetch.tick(True)
            scratch.cleanup.assert_called_once()
            launch.assert_called_once()
            assert not prefetch._work
            if case == 'new selection':
                assert prefetch._intent == prefetch._Intent(other.uid, 11.)
                prefetch.stop([other.uid])
            assert not prefetch._intent, case
    print('PASS no extra retries after failure, timeout, second interruption or new selection')


def run(folder):
    lib = catalog.library(bpy.context)
    for n, color in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 0, 0))):
        path = folder / f'photo{n}.jpg'
        jpeg(path, color)
        photo, _ = catalog.add_photo(bpy.context, path)
        photo.rating = 0 if n == 1 else 5
        compositor.ensure_photo_scene(bpy.context, photo)
    red, excluded, blue, last = lib.photos
    lib.min_rating = 3
    assert prefetch._adjacent(lib) == blue
    with patch.object(prefetch, 'bpy', Mock(app=Mock(background=False))):
        lib.active_index = 2
        prefetch.selecting(last)
        prefetch.selecting(blue)
        prefetch.selecting(blue)
        assert prefetch._adjacent(lib) == red
        lib.min_rating = 0
        assert prefetch._adjacent(lib) == excluded
        prefetch.stop([last.uid])
        assert prefetch._adjacent(lib) == last
        prefetch.selecting(red)
        prefetch.selecting(blue)
        assert prefetch._adjacent(lib) == last
        prefetch.stop()
    lib.min_rating = 3
    lib.active_index = 0
    print('PASS backward and forward prefetch follows the filtered catalog and drops stale directions')
    assert bpy.ops.blender_raw.open_photo(uid=red.uid) == {'FINISHED'}
    settle(red)
    assert red.image and not red.error
    initial = (red.decode_key, red.image, catalog.request(red, 'full'))
    check_retry_limits(red, last)

    # Use an elapsed idle interval and a known screen tier in background Blender.
    prefetch._intent = prefetch._Intent(red.uid, 0.)
    prefetch.tick(False)
    with patch.object(addon.adaptive_preview, 'running', return_value=True):
        prefetch.tick(True)
    with patch.object(addon.film_preview, 'busy', return_value=True):
        prefetch.tick(True)
    assert not prefetch._work
    process, scratch = Mock(), Mock()
    process.poll.return_value = None
    with patch.object(prefetch, 'time') as clock:
        clock.monotonic.return_value = time.monotonic()
        with patch.object(jobs, '_start', return_value=(process, scratch)) as launch:
            prefetch.tick(True)
            with patch.object(addon.adaptive_preview, 'running', return_value=True):
                prefetch.tick(True)
                process.kill.assert_called_once()
            process.returncode = process.poll.return_value = -1
            prefetch.tick(True)
            scratch.cleanup.assert_called_once()
            assert not prefetch._work and not blue.image
            # A foreground full decode can be followed by Film and compositing.
            # Do not restart in the gap, and do not select the owner again.
            clock.monotonic.return_value += 2.
            with patch.object(addon.film_preview, 'busy', return_value=True):
                prefetch.tick(True)
            prefetch.tick(True)
            launch.assert_called_once()
        clock.monotonic.return_value += 1.
        prefetch.tick(True)
    work = prefetch._work
    assert work, '1:1 interrupted read-ahead never recovered after returning to idle'
    assert work.retry
    assert work.uid == blue.uid and work.process.wait(timeout=30) == 0
    prefetch.tick(True)
    assert prefetch._work == work and not prefetch.running()
    req = catalog.request(blue, 'preview')
    assert req['key'] == work.key
    assert not Path(req['output']).exists() and not blue.image and not excluded.image
    candidate = Path(work.folder.name) / 'preview.exr'
    check_pixels(candidate, req, folder)
    staged = candidate.read_bytes()
    assert initial == (red.decode_key, red.image, catalog.request(red, 'full'))
    with patch.object(jobs, '_start', side_effect=AssertionError('duplicate decoder')):
        with patch.object(work.process, 'poll', return_value=None):
            assert bpy.ops.blender_raw.open_photo(uid=blue.uid) == {'FINISHED'}
            jobs.tick()
            assert jobs.developing(blue.uid) and prefetch.running()
        with patch.object(jobs.preview_guard, 'busy', return_value=True):
            jobs.tick()
            assert jobs.developing(blue.uid) and not blue.image
        settle(blue)
    assert not prefetch._work and not candidate.exists()
    assert blue.image and blue.image.pixels[2] > .95
    assert Path(req['output']).read_bytes() == staged
    print('PASS preempted 1:1 read-ahead recovers at idle, guarded promotion, exact EXR and untouched owner')

    prefetch._intent = prefetch._Intent(blue.uid, 0.)
    prefetch.tick(True)
    work = prefetch._work
    assert work.uid == last.uid and work.process.wait(timeout=30) == 0
    # The source can change while the user is still on the previous photo.
    old_key = work.key
    jpeg(folder / last.name, (0, 255, 0), width=640)
    assert catalog.request(last, 'preview')['key'] != old_key
    prefetch._intent = prefetch._Intent(last.uid, 0.)
    assert bpy.ops.blender_raw.open_photo(uid=last.uid) == {'FINISHED'}
    settle(last)
    prefetch.tick(True)
    assert not prefetch._work and not Path(work.folder.name).exists()
    assert last.decode_key != old_key and last.image.pixels[1] > .95
    assert initial == (red.decode_key, red.image, catalog.request(red, 'full'))
    with patch.object(catalog, '_cache_images', side_effect=AssertionError('rescanned bound Reader')):
        assert bpy.ops.blender_raw.open_photo(uid=red.uid) == {'FINISHED'}
        assert not jobs.developing(red.uid)
    print('PASS stale JPEG rejected, cached Reader reused, export request invariant')


def settle(photo):
    deadline = time.monotonic() + 30.
    while jobs.developing(photo.uid):
        assert time.monotonic() < deadline, 'Reader stalled'
        jobs.tick()
        time.sleep(.01)
    assert not photo.error, photo.error


request = catalog.request


def adaptive_request(photo, mode, recipe=None, *, preview_limit=None):
    if mode == 'preview' and preview_limit is None:
        preview_limit = 256
    return request(photo, mode, recipe, preview_limit=preview_limit)


try:
    check_budget()
    with (TemporaryDirectory() as tmp, patch.object(catalog, 'cache_dir', return_value=Path(tmp)),
          patch.object(addon.adaptive_preview, 'initial_limit', return_value=256),
          patch.object(catalog, 'request', side_effect=adaptive_request)):
        run(Path(tmp))
finally:
    jobs.stop_previews()
    if '--installed' not in sys.argv:
        addon.unregister()
