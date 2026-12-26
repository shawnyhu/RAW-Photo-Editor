# SPDX-License-Identifier: GPL-3.0-or-later
"""Time JPEG Gallery imports using an installed copy and a private disk cache.

blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_preview_benchmark.py -- a.jpg b.jpg
Use the same input order for each run. The measurements exclude Viewer drawing.
Pass -- --render a.jpg b.jpg to time full-size development, rendering and JPEG
output inside the running Blender worker, excluding startup and snapshot time.
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch
import sys

import bpy
import OpenImageIO as oiio
from bl_ext.user_default import raw_photo_editor
from bl_ext.user_default.raw_photo_editor import catalog, jobs


def settle(ready):
    deadline = monotonic() + 300
    while True:
        wait = jobs.tick()
        if ready():
            return monotonic()
        if monotonic() > deadline:
            raise TimeoutError('JPEG preview queue did not settle')
        sleep(wait)


def benchmark(paths):
    assert len({p.parent for p in paths}) == 1, 'Choose JPEGs in one directory'
    with patch.object(jobs, '_start', wraps=jobs._start) as starts:
        start = monotonic()
        assert bpy.ops.blender_raw.import_photos(
            directory=str(paths[0].parent), files=[{'name': p.name} for p in paths]) == {'FINISHED'}
        imported = monotonic()
        photos = catalog.library(bpy.context).photos
        assert len(photos) == len(paths)
        ready = settle(lambda: not (jobs._thumbnails or jobs._active))
        assert all(p.thumbnail_path for p in photos), 'At least one thumbnail failed'
        print(f'{len(paths)} photos. Import {imported-start:.3f}s, '
              f'thumbnails {ready-imported:.3f}s, workers {starts.call_count}', flush=True)
        for phase in ('cold', 'revisit'):
            for index, photo in enumerate(list(photos)[:4]):
                start = monotonic()
                assert bpy.ops.blender_raw.open_photo(uid=photo.uid) == {'FINISHED'}
                ready = settle(lambda: not jobs.developing(photo.uid))
                assert photo.image and not photo.error, photo.error
                print(f'{phase} {index+1} {tuple(photo.image.size)} {ready-start:.3f}s', flush=True)


def render(paths, folder):
    from bl_ext.user_default.raw_photo_editor import compositor, spektrafilm_engine, worker
    items = []
    for i, path in enumerate(paths):
        photo, _ = catalog.add_photo(bpy.context, path)
        scene = compositor.ensure_photo_scene(bpy.context, photo)
        scene.render.compositor_device = 'CPU'
        settings = scene.render.image_settings
        settings.file_format, settings.color_mode, settings.quality = 'JPEG', 'RGB', 95
        items.append(dict(name=path.name, uid=photo.uid, path=str(folder/f'output-{i}.jpg')))
    with spektrafilm_engine.export_session() as batch:
        for i, item in enumerate(items):
            report = folder/f'report-{i}.jsonl'
            request = dict(items=[item], report=str(report), bindings={}, staging=str(folder), format_override='')
            start = monotonic()
            worker._export_items(request, raw_photo_editor, batch)
            duration = monotonic() - start
            result = json.loads(report.read_text(encoding='utf-8').splitlines()[-1])
            assert result.get('ok'), result
            with closing(oiio.ImageInput.open(item['path'])) as reader:
                pixels = reader.read_image(format=oiio.UINT8)
            print(f'Export {i+1} {pixels.shape} {duration:.3f}s RGB {hashlib.sha256(pixels).hexdigest()}', flush=True)


assert bpy.app.background and not catalog.library(bpy.context).photos, 'Start with an empty Gallery'
args = sys.argv[sys.argv.index('--')+1:]
render_only = args[:1] == ['--render']
paths = [Path(p).resolve(strict=True) for p in (args[1:] if render_only else args)]
assert paths and all(p.suffix.lower() in {'.jpg', '.jpeg', '.jpe', '.jfif'} for p in paths)
with TemporaryDirectory(prefix='photo-jpeg-benchmark-') as scratch:
    with patch.object(catalog, 'cache_dir', return_value=Path(scratch)):
        try:
            if render_only:
                render(paths, Path(scratch))
            else:
                benchmark(paths)
        finally:
            jobs.stop_previews()
