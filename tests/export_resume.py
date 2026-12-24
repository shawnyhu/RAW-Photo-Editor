# SPDX-License-Identifier: GPL-3.0-or-later
"""Interrupt an installed export, resume in a new Blender and verify its pixels."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import catalog, export_recovery as recovery, jobs


def finish():
    deadline = time.monotonic() + 180
    try:
        while jobs.export_running():
            assert time.monotonic() < deadline, jobs.export_status()
            jobs._poll_export()
            time.sleep(.03)
    finally:
        jobs.cancel_export()


def resume(key):
    assert key in {row[0] for row in recovery.entries()}
    assert not bpy.data.filepath
    bpy.context.scene.render.image_settings.file_format = 'JPEG'
    before = bpy.context.scene.as_pointer()
    assert bpy.ops.blender_raw.resume_export(key=key) == {'FINISHED'}
    request = json.loads((Path(jobs._export.worker_dir.name) / 'request.json').read_text(encoding='utf8'))
    assert request['low_memory'] and not request['overwrite']
    finish()
    assert 'Existing files kept (1)' in jobs.export_status(), jobs.export_status()
    assert not jobs.export_details(), jobs.export_details()
    assert bpy.context.scene.as_pointer() == before and not bpy.data.filepath
    assert not jobs.failed_export_uids() and not (recovery._root() / key).exists()
    print('PASS independent Blender resumed the snapshot without opening it in the current project')


def rejects(action):
    try:
        action()
    except (ValueError, RuntimeError, OSError):
        return
    raise AssertionError('Unexpectedly allowed unsafe resume')


def run(base):
    data = gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes())
    original = []
    for i in range(8):
        path = base / str(i) / 'same.dng'
        path.parent.mkdir()
        path.write_bytes(data)
        photo, created = catalog.add_photo(bpy.context, path)
        assert created
        photo.selected = True
        original.append(path)
    lib = catalog.library(bpy.context)
    lib.overwrite_exports = True
    output = bpy.context.scene.render.image_settings
    output.file_format, output.color_depth = 'PNG', '16'
    target = base / 'out'
    start = bpy.ops.blender_raw.export_photos
    assert start(directory=str(target), keep_recovery=True, low_memory=True) == {'FINISHED'}
    job = jobs._export
    folder, key = job.checkpoint, job.checkpoint.name
    try:
        deadline = time.monotonic() + 120
        while not job.results and job.process.poll() is None:
            assert time.monotonic() < deadline
            jobs._poll_export()
            time.sleep(.01)
    finally:
        jobs.cancel_export()
    assert job.results and all(item['ok'] for item in job.results), jobs.export_details()
    assert len(job.results) <= 6 and folder.exists(), (len(job.results), folder)
    assert key in {row[0] for row in recovery.entries()}
    assert not list(target.glob('.photo-editor-*'))
    assert not list(folder.glob('pixels-*'))
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in target.glob('*.png')}
    assert before
    # A partial trailing event from a crash must not invalidate earlier progress.
    with job.report.open('ab') as stream:
        stream.write(b'{"name":"trunc\xe4')
    assert recovery._saved(folder).issuperset(r['path'] for r in job.results)
    with recovery.worker_lock(folder):
        rejects(lambda: jobs.resume_export(key))
        rejects(lambda: jobs.discard_export(key))
    rejects(lambda: jobs.discard_export('../' + key))
    rejects(lambda: jobs.resume_export(str(folder)))
    # Refuse to mix changed linked originals into the old batch.
    file = original[-1]
    # Keep the original intact. Rewriting its timestamp with os.utime can
    # lose nanoseconds on macOS and spuriously invalidate the restored input.
    signature = recovery._signature(file)
    saved = file.rename(file.with_suffix('.saved'))
    try:
        file.write_bytes(b'different input')
        assert recovery._signature(file) != signature
        rejects(lambda: jobs.resume_export(key))
    finally:
        saved.replace(file)
    assert recovery._signature(file) == signature
    assert not jobs.export_running()
    # An unrelated file appears after cancellation. Never replace it, even
    # though the original export explicitly allowed overwriting.
    conflict = target / 'same-8.png'
    assert not conflict.exists()
    conflict.write_bytes(b'keep this file')
    print('PASS interruption, worker locks, path guards and changed input rejection', flush=True)
    args = [bpy.app.binary_path, '-b', '--offline-mode', '--disable-autoexec', '--python-exit-code', '1',
            '-P', str(Path(__file__).resolve()), '--', '--resume', key]
    subprocess.run(args, check=True, timeout=240)
    assert not folder.exists()
    assert {p.name for p in target.iterdir()} == {'same.png', *(f'same-{i}.png' for i in range(2, 9))}
    assert all((p.read_bytes(), p.stat().st_mtime_ns) == state for p, state in before.items())
    assert conflict.read_bytes() == b'keep this file'
    reference = oiio.ImageBuf(str(target / 'same.png')).get_pixels(oiio.FLOAT)
    for i in range(2, 8):
        buf = oiio.ImageBuf(str(target / f'same-{i}.png'))
        assert buf.spec().format == oiio.UINT16
        np.testing.assert_array_equal(buf.get_pixels(oiio.FLOAT), reference)
    print('PASS original snapshot settings, collision protection and unchanged output pixels', flush=True)

    assert start(directory=str(base / 'crash'), keep_recovery=True) == {'FINISHED'}
    job = jobs._export
    job.process.kill()
    finish()
    assert 'stopped' in jobs.export_status() and job.checkpoint.exists()
    plan = job.checkpoint / 'plan.json'
    plan.write_bytes(plan.read_bytes()[:-1])
    rejects(lambda: jobs.resume_export(job.checkpoint.name))
    assert bpy.ops.blender_raw.discard_export(key=job.checkpoint.name) == {'FINISHED'}
    assert not job.checkpoint.exists()
    assert conflict.read_bytes() == b'keep this file' and file.read_bytes() == data
    print('PASS killed worker, corrupt plan rejection and explicit discard')

    # A fully reported batch can still have no successful output. Preserve
    # its snapshot for a retry even after the current project goes away.
    photo = lib.photos[-1]
    file.write_bytes(b'corrupt input')
    jobs.start_export(bpy.context, [photo], base / 'failed', keep_recovery=True)
    failed = jobs._export
    finish()
    assert len(failed.results) == 1 and not failed.results[0]['ok'], failed.results
    assert 'snapshot kept' in jobs.export_status() and failed.checkpoint.exists()
    jobs.discard_export(failed.checkpoint.name)
    file.write_bytes(data)
    tree = photo.scene.compositor_effects[0].node_group
    auxiliary = tree.nodes.new('CompositorNodeOutputFile')
    try:
        rejects(lambda: jobs.start_export(bpy.context, [photo], base / 'extra', keep_recovery=True))
    finally:
        tree.nodes.remove(auxiliary)
    assert not jobs.export_running()
    print('PASS failed batch keeps snapshot and custom File Output blocks recovery')


if '--resume' in sys.argv:
    resume(sys.argv[sys.argv.index('--resume') + 1])
else:
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
