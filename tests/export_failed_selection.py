# SPDX-License-Identifier: GPL-3.0-or-later
"""Retry failed Gallery photos manually from an installed ZIP, including duplicate names."""
from contextlib import ExitStack
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import Mock

import bpy

from bl_ext.user_default.raw_photo_editor import catalog, gallery, jobs, worker


select = bpy.ops.blender_raw.select_failed_exports


def selected():
    return {p.uid for p in catalog.library(bpy.context).photos if p.selected}


def export(directory):
    assert bpy.ops.blender_raw.export_photos(directory=str(directory)) == {'FINISHED'}
    assert not select.poll() and not jobs.failed_export_uids()
    deadline = time.monotonic() + 120
    try:
        while jobs.export_running():
            assert time.monotonic() < deadline, jobs.export_status()
            jobs._poll_export()
            time.sleep(.03)
    finally:
        jobs.cancel_export()


def run(folder):
    lib = catalog.library(bpy.context)
    data = gzip.decompress((Path(__file__).parent / 'fixtures/highlight-chart.dng.gz').read_bytes())
    sources = [folder / 'a' / 'same.dng', folder / 'b' / 'same.dng', folder / 'b' / 'other.dng']
    ids = []
    for i, path in enumerate(sources):
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        photo, created = catalog.add_photo(bpy.context, path)
        assert created
        photo.selected = True
        ids.append(photo.uid)
        if i:
            path.write_bytes(b'Broken input')
    assert not select.poll()
    bpy.context.scene.render.image_settings.file_format = 'PNG'
    dest = folder / 'exports'
    export(dest)
    assert jobs.export_status() == 'Export complete. 1 saved, 2 failed.', jobs.export_details()
    assert select.poll() and jobs.failed_export_uids() == set(ids[1:])
    assert selected() == set(ids)
    layout = Mock()
    gallery._export_ui(layout)
    assert layout.operator.call_args.args[0] == 'blender_raw.select_failed_exports'
    previous = dest / 'same.png'
    saved = previous.read_bytes()
    active = lib.active_index
    lib.query = 'no visible items'
    assert select() == {'CANCELLED'} and selected() == set(ids)
    lib.photos[1].tags = 'repair'
    lib.query = 'repair'
    lib.overwrite_exports = True
    assert select() == {'FINISHED'} and selected() == {ids[1]}
    assert lib.active_index == active and lib.query == 'repair' and lib.overwrite_exports
    lib.query = ''
    assert select() == {'FINISHED'} and selected() == set(ids[1:])
    assert not jobs.export_running() and list(dest.iterdir()) == [previous] and previous.read_bytes() == saved
    print('PASS failed selection uses photo IDs, respects filters, preserves settings and never writes files')

    # Re-export explicitly. Keep both is still controlled by the user's preference.
    lib.overwrite_exports = False
    for path in sources[1:]:
        path.write_bytes(data)
    export(dest)
    assert jobs.export_status() == 'Export complete. 2 saved, 0 failed.', jobs.export_details()
    assert not select.poll() and not jobs.failed_export_uids()
    assert {p.name for p in dest.iterdir()} == {'same.png', 'same-2.png', 'other.png'}
    assert previous.read_bytes() == saved
    print('PASS manual retry saves only the repaired originals and clears the earlier failures')

    # Do not classify metadata warnings or unfinished records as failures.
    report = folder / 'report.jsonl'
    worker._report_event(report, dict(uid=ids[0], name='same', ok=True, warning='Metadata skipped'))
    worker._report_event(report, dict(uid=ids[1], name='same', ok=False, error='Decode failed'))
    worker._report_event(report, dict(name='other', stage='Developing'))
    proc = Mock(returncode=1)
    proc.poll.side_effect = [None, 1]
    jobs._export = jobs._ExportJob(proc, Mock(), ExitStack(), report, 3)
    jobs.cancel_export()
    assert jobs.failed_export_uids() == {ids[1]}
    bpy.ops.ed.undo_push(message="Before selecting failed exports")
    assert select() == {'FINISHED'} and selected() == {ids[1]}
    # A background script has no UI event loop to push the operator's undo step.
    bpy.ops.ed.undo_push(message="Select failed exports")
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert selected() == set(ids[1:]) and jobs.failed_export_uids() == {ids[1]}
    lib = catalog.library(bpy.context)
    lib.photos.remove(1)
    for photo in lib.photos:
        photo.selected = photo.uid == ids[0]
    assert select() == {'CANCELLED'} and selected() == {ids[0]}

    # A saved copy shares photo IDs with the active project. Even a worker
    # finishing after that copy is opened must not change the new selection.
    project = str(folder / 'copy.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=project, copy=True) == {'FINISHED'}
    proc = Mock(returncode=0)
    proc.poll.side_effect = [None, 0]
    report = folder / 'previous.jsonl'
    worker._report_event(report, dict(uid=ids[2], name='other', ok=False, error='Earlier project'))
    jobs._export = jobs._ExportJob(proc, Mock(), ExitStack(), report, 1)
    assert bpy.ops.wm.open_mainfile(filepath=project) == {'FINISHED'}
    assert not jobs.failed_export_uids()
    jobs._poll_export()
    assert jobs.export_status().startswith("Previous project · Exporting")
    jobs._poll_export()
    assert jobs.export_status().startswith("Previous project · Export complete.")
    assert not select.poll() and selected() == {ids[0]}
    print('PASS interrupted batch, metadata warning, undo, deleted item and project switch isolation')


with TemporaryDirectory() as tmp:
    run(Path(tmp))
