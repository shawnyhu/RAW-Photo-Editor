# SPDX-License-Identifier: GPL-3.0-or-later
"""Benchmark complete installed six-card JPEG exports, including real film and Retouch.

blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed
Use --width 4242 --repeat 3 --icc for a 12 MP JPEG with an embedded RGB profile. The default 1536 x 1024 workload keeps
hosted software Vulkan runners practical. Time in the export worker includes
development, compositing, JPEG output and metadata, excluding Blender startup,
snapshot, Gallery previews, chart construction and verification. The first
export can compile shaders. Compare runs on the same host, not across systems.
--verify-float hashes the native RGBA result before EXR and JPEG encoding.
Time spent hashing is excluded from both reported durations.
--portraits processes distinct JPEGs with the repository's portrait fixture.
It requires a real skin mask and compares mask bytes before the film pass.
--raw-dng replaces the input JPEG with a generated Bayer DNG. Omit --icc.
--sequence varies the texture and processes separate JPEGs in the same session.
--check-cleanup asserts that only the original node groups survive each export.
Use --resources to log data-block counts and macOS process peak RSS after export.
Use --trace-setup to measure how much of Film startup still blocks the first render.
Use --trace-film-input for a separate diagnostic run with the input buffer,
settings digest and process CPU time across the native call.
--trace-stages separates Reader, Developer and the final Levels + file write.
The compositor may fuse operations, so capture_seconds includes the upstream
image operations (Retouch, Transform, etc.) and lossless intermediate I/O.
"""
from argparse import ArgumentParser
from contextlib import closing, contextmanager, ExitStack, nullcontext
import hashlib
import json
from pathlib import Path
import platform
import runpy
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, process_time
import tomllib
from unittest.mock import patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default import raw_photo_editor as addon
from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, crop_geometry, crop_node, film_bake, film_node, levels_node,
    native_effects as effects, retouch_node, spektrafilm_engine as engine, worker,
)


def make_chart(path, width, height, icc, portrait=None, offset=0):
    # Textured asymmetric ramp with a flat mid-gray patch for Eterna color drift.
    y, x = np.ogrid[:height, :width]
    level = 22 + 211 * x // width + (3*x + 5*y + offset) % 13 - 6
    pixels = np.empty((height, width, 3), dtype=np.uint8)
    pixels[..., 0] = level + 12
    pixels[..., 1] = level - 3
    pixels[..., 2] = level - 12
    pixels[height//3:2*height//3, width//3:2*width//3] = 128
    if portrait is not None:
        size = height // 2
        face = oiio.ImageBuf(str(Path(__file__).with_name('fixtures') / 'astronaut.png'))
        tile = oiio.ImageBufAlgo.resize(face, filtername='triangle', roi=oiio.ROI(0, size, 0, size))
        y0, x0 = height // 6 + (portrait * 37) % (height // 4), width // 24
        pixels[y0:y0+size, x0:x0+size] = tile.get_pixels(oiio.UINT8)
    if path.suffix == '.dng':
        runpy.run_path(str(Path(__file__).with_name('dng_chart.py')))['write'](path, pixels)
        return
    spec = oiio.ImageSpec(width, height, 3, oiio.UINT8)
    spec.attribute('CompressionQuality', 95)
    if icc:
        profile = runpy.run_path(str(Path(__file__).with_name('raster_pixels.py')))['profile_data'](False)
        spec.attribute('ICCProfile', oiio.TypeDesc(f'uint8[{len(profile)}]'), profile)
    with closing(oiio.ImageOutput.create(str(path))) as out:
        assert out.open(str(path), spec) and out.write_image(pixels), out.geterror()
    if icc:
        with closing(oiio.ImageInput.open(str(path))) as source:
            assert bytes(source.spec().getattribute('ICCProfile')) == profile


def setup(path):
    photo, _ = catalog.add_photo(bpy.context, path)
    scene = compositor.ensure_photo_scene(bpy.context, photo)
    with bpy.context.temp_override(scene=scene):
        assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
        stack = scene.compositor_effects
        assert [card.node_group[effects.KIND_TAG] for card in stack] == [
            compositor.READER_TYPE, compositor.DEVELOPER_TYPE, retouch_node.TYPE,
            crop_node.TYPE, film_node.FILM_TYPE, levels_node.TYPE]
        assert all(card.enable_for_render for card in stack)
        retouch, transform, film, levels = map(effects.effect_node, stack[2:])
        identity = getattr(options, 'identity', False)
        if not identity:
            effects.set_input_value(stack[1], 'Exposure', -.25)
            retouch.selection = 'AUTO'
            retouch.smoothing, retouch.texture = 8, 98
            transform.orientation = crop_geometry.ACTIONS['FLIP_X']
        film_node.apply_stock_defaults(film, 'fujifilm_eterna_250')
        film.grain_model = 'Production'  # Explicit on beta.3 for the same workload.
        film.grain = True
        levels.auto_level = True
        assert bool(retouch_node.enabled(retouch)) != identity and film_node.recipe(film)['grain_model'] == 1
    scene.render.compositor_device = 'CPU'
    scene.render.compositor_precision = 'FULL'
    settings = scene.render.image_settings
    settings.file_format, settings.color_mode, settings.quality = 'JPEG', 'RGB', 95
    return photo


def check_image(path, width, height, baseline):
    with closing(oiio.ImageInput.open(str(path))) as source:
        pixels = source.read_image(format=oiio.UINT8)
    assert pixels.shape == (height, width, 3), pixels.shape
    # The horizontal flip must move the bright end of the ramp to the left.
    contrast = pixels[:, :width//5].mean() - pixels[:, -width//5:].mean()
    middle = pixels[height*2//5:height*3//5, width*2//5:width*3//5]
    rgb = middle.mean(axis=(0, 1))
    if not baseline:
        assert (contrast < -50 if getattr(options, 'identity', False) else contrast > 50), contrast
        assert 30 < rgb.mean() < 225 and np.ptp(rgb) < 25, rgb
    return dict(gray_rgb=rgb.round(2).tolist(), contrast=round(float(contrast), 2),
                sha256=hashlib.sha256(pixels).hexdigest())


def _pressure():
    """macOS system-wide paging counters. Sample outside the timed export."""
    if sys.platform != 'darwin':
        return {}
    import re
    import subprocess
    out = subprocess.check_output(['/usr/bin/vm_stat'], text=True)
    page = int(re.search(r'page size of (\d+)', out)[1])
    counts = dict(re.findall(r'^([^:\n]+):\s*(\d+)', out, re.M))
    return {k: int(counts[k]) * page for k in ('Compressions', 'Decompressions', 'Swapins', 'Swapouts')
            if k in counts}


def _footprint():
    """Read the current process via the Darwin rusage_info_v2 ABI, not peak RSS."""
    import ctypes as ct
    import os
    fn = ct.CDLL('/usr/lib/libproc.dylib').proc_pid_rusage
    fn.argtypes = (ct.c_int, ct.c_int, ct.c_void_p)
    fields = (ct.c_uint64 * 32)()
    if fn(os.getpid(), 2, ct.byref(fields)) != 0:
        raise OSError("proc_pid_rusage failed")
    # 16-byte UUID, user, system, idle wakeups, interrupts, pageins, wired, RSS, footprint.
    return dict(rss=fields[8], footprint=fields[9], disk_read=fields[18], disk_write=fields[19])


@contextmanager
def stage_log(timings):
    """Observe the real worker calls. Do not disable nodes to infer their cost."""
    def measure(name, fn):
        def call(*args, **kwargs):
            start = perf_counter()
            output = fn(*args, **kwargs)
            timings[name] = round(perf_counter() - start, 5)
            return output
        return call

    prepared = film_bake.prepared

    @contextmanager
    def observe_output(*args, **kwargs):
        with prepared(*args, **kwargs) as has_film:
            start = perf_counter()
            yield has_film
            timings['levels_and_write_s'] = round(perf_counter() - start, 5)

    with ExitStack() as stack:
        for method, label in (('ensure_full', 'reader_s'), ('ensure_developer_full', 'developer_s')):
            stack.enter_context(patch.object(catalog, method, measure(label, getattr(catalog, method))))
        stack.enter_context(patch.object(film_bake, 'prepared', observe_output))
        yield


def export(folder, photo, index, batch):
    dest = folder / f'out-{index}.jpg'
    report = folder / f'report-{index}.jsonl'
    item = dict(name=photo.name, uid=photo.uid, path=str(dest))
    request = dict(items=[item], report=str(report), bindings={}, staging=str(folder), format_override='')
    process = film_bake._process
    render = engine.render_rgba
    timings = {}
    native = {}
    verify_seconds = 0
    trace = getattr(options, 'resources', False) and sys.platform == 'darwin'
    if trace:
        import resource
        start_pressure = _pressure()
        usage = resource.getrusage(resource.RUSAGE_SELF)
        begin = _footprint()
    capture = film_bake._capture

    def timed_capture(*args, **kwargs):
        start = perf_counter()
        result = capture(*args, **kwargs)
        native['capture_seconds'] = round(perf_counter() - start, 4)
        return result

    def timed_render(*values, **kwargs):
        nonlocal verify_seconds
        inspect = getattr(options, 'trace_film_input', False)
        if inspect:
            # The native engine can reuse its input. Inspect it before the call.
            begin_hash = perf_counter()
            pixels, = values
            assert pixels.dtype == np.float32 and pixels.flags.c_contiguous and pixels.shape[-1] == 4
            native['input_sha256'] = hashlib.sha256(pixels).hexdigest()
            settings = json.dumps(kwargs, sort_keys=True, allow_nan=False).encode()
            native['settings_sha256'] = hashlib.sha256(settings).hexdigest()
            verify_seconds += perf_counter() - begin_hash
        start = perf_counter()
        if trace:
            native['before_film'] = _footprint()['footprint']
            native['loaded_decodes'] = sum(image.has_data for image in bpy.data.images
                                           if image.get('photo_editor_decode_cache'))
            start = perf_counter()
        if getattr(options, 'trace_setup', False):
            finish = batch.finish_prepare

            def measure_wait():
                before = perf_counter()
                finish()
                native['film_setup_wait_s'] = round(perf_counter() - before, 6)

            monitor = patch.object(batch, 'finish_prepare', measure_wait)
        else:
            monitor = nullcontext()
        with monitor:
            if inspect:
                cpu_start = process_time()
            result = render(*values, **kwargs)
            if inspect:
                native['film_cpu_seconds'] = round(process_time() - cpu_start, 4)
        native['film_seconds'] = round(perf_counter() - start, 4)
        if sys.platform == 'darwin':
            mode = getattr(engine._library(), 'photo_film_last_memory_mode', None)
            native['metal_mode'] = mode() if mode else None
            if trace:
                import ctypes as ct
                for key in ('scratch_saved_bytes', 'scratch_allocated_bytes'):
                    getter = getattr(engine._library(), 'photo_film_last_' + key, None)
                    if getter:
                        getter.restype = ct.c_uint64
                        native[key] = getter()
                # Native wall time and Metal timestamps can diverge when the
                # queue is busy. Zero GPU time means no timestamps available.
                for key in ('command_ms', 'gpu_ms', 'setup_ms'):
                    getter = getattr(engine._library(), 'photo_film_last_' + key, None)
                    if getter:
                        getter.restype = ct.c_double
                        native['metal_' + key] = round(getter(), 4)
                native['after_film'] = _footprint()['footprint']
        if options.verify_float:
            start = perf_counter()
            assert result.dtype == np.float32 and result.shape[-1] == 4
            native['film_sha256'] = hashlib.sha256(result).hexdigest()
            verify_seconds += perf_counter() - start
        return result

    def timed_process(scene, root, node, *args, **kwargs):
        nonlocal verify_seconds
        previous = verify_seconds
        start = perf_counter()
        result = process(scene, root, node, *args, **kwargs)
        timings[node.bl_idname] = round(perf_counter() - start - (verify_seconds - previous), 4)
        if node.bl_idname == retouch_node.TYPE:
            native['empty_mask_skipped'] = result is False
            if options.portraits:
                start = perf_counter()
                with closing(oiio.ImageInput.open(str(args[2]))) as mask:
                    assert mask.spec().get_int_attribute('retouch:faces', 0) > 0
                    values = mask.read_image(format=oiio.HALF)
                assert np.any(values[..., 1])
                native['mask_sha256'] = hashlib.sha256(values).hexdigest()
                verify_seconds += perf_counter() - start
        else:
            native['memory_result'] = isinstance(result, bpy.types.Image)
        return result

    # Time the actual production paths. The film pass includes capturing the
    # upstream compositor result. No preview buffers or mocked pixels are used.
    before = batch.created + batch.reused
    stages = stage_log(native) if getattr(options, 'trace_stages', False) else nullcontext()
    with (stages, patch.object(film_bake, '_process', timed_process),
          patch.object(film_bake, '_capture', timed_capture),
          patch.object(engine, 'render_rgba', timed_render)):
        start = perf_counter()
        worker._export_items(request, addon, batch)
        elapsed = perf_counter() - start
    if trace:
        end = _footprint()
        end_usage = resource.getrusage(resource.RUSAGE_SELF)
        native.update(after_export=end['footprint'], rss=end['rss'],
                      disk_read=end['disk_read'] - begin['disk_read'],
                      disk_write=end['disk_write'] - begin['disk_write'],
                      cpu_seconds=round(end_usage.ru_utime - usage.ru_utime
                                        + end_usage.ru_stime - usage.ru_stime, 4),
                      faults=end_usage.ru_majflt - usage.ru_majflt,
                      loaded_after=sum(image.has_data for image in bpy.data.images
                                       if image.get('photo_editor_decode_cache')))
        native.update({k: v - start_pressure[k] for k, v in _pressure().items()})
    result = json.loads(report.read_text(encoding='utf-8').splitlines()[-1])
    assert result.get('ok'), result
    expected = [] if getattr(options, 'identity', False) else [retouch_node.TYPE]
    assert list(timings) == [*expected, film_node.FILM_TYPE], timings
    assert batch.created + batch.reused == before + 1
    assert 'film_seconds' in native
    return dest, dict(seconds=round(elapsed - verify_seconds, 4), retouch_mask=timings.get(retouch_node.TYPE, 0.),
                      capture_and_film=timings[film_node.FILM_TYPE], **native)


def benchmark(folder, width, repeat, icc):
    height = round(width * 2 / 3)
    uids = []
    for i in range(repeat if options.portraits or options.sequence else 1):
        source = folder / (f'chart-{i}.dng' if options.raw_dng else f'chart-{i}.jpg')
        make_chart(source, width, height, icc, i if options.portraits else None, i if options.sequence else 0)
        uids.append(setup(source).uid)
    version = tomllib.loads(Path(addon.__file__).with_name('blender_manifest.toml').read_text(
        encoding='utf-8'))['version']
    runs = []
    original_groups = {tree.session_uid for tree in bpy.data.node_groups}
    image_count = None
    with engine.export_session() as batch:
        for index in range(repeat):
            photo = catalog.lookup_photo(bpy.context.scene, uids[index % len(uids)])
            path, timing = export(folder, photo, index, batch)
            if options.check_cleanup:
                assert {tree.session_uid for tree in bpy.data.node_groups} == original_groups
                if len(uids) == 1 and image_count is not None:
                    assert len(bpy.data.images) == image_count, (len(bpy.data.images), image_count)
                image_count = len(bpy.data.images)
            if options.resources:
                peak = None
                if sys.platform == 'darwin':
                    import resource
                    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                timing.update(peak_rss_bytes=peak, images=len(bpy.data.images),
                              groups=len(bpy.data.node_groups), scenes=len(bpy.data.scenes),
                              scratch_exr=len(list(folder.rglob('*.exr'))))
            # beta.3 has the known Eterna channel error. Report its measurements
            # without treating it as a passing candidate or a pixel reference.
            stats = check_image(path, width, height, version == '1.4.0-beta.3')
            runs.append(timing | stats)
            print('JPEG_WORKFLOW_RUN', index + 1, json.dumps(runs[-1]), flush=True)
    seconds = [run['seconds'] for run in runs]
    result = dict(version=version, blender=bpy.app.version_string, system=platform.system(),
                  machine=platform.machine(), width=width, height=height, quality=95, icc=icc,
                  portraits=options.portraits, sequence=options.sequence, raw_dng=options.raw_dng,
                  film='fujifilm_eterna_250', grain='Production', runs=runs,
                  median_seconds=median(seconds), warm_median_seconds=median(seconds[1:]) if repeat > 1 else None)
    print('JPEG_WORKFLOW_RESULT', json.dumps(result), flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--installed', action='store_true')
    parser.add_argument('--icc', action='store_true')
    parser.add_argument('--raw-dng', action='store_true')
    parser.add_argument('--verify-float', action='store_true')
    parser.add_argument('--resources', action='store_true')
    parser.add_argument('--trace-setup', action='store_true')
    parser.add_argument('--trace-stages', action='store_true')
    parser.add_argument('--trace-film-input', action='store_true')
    parser.add_argument('--sequence', action='store_true')
    parser.add_argument('--identity', action='store_true', help='Leave the first four cards at neutral settings')
    parser.add_argument('--portraits', action='store_true')
    parser.add_argument('--check-cleanup', action='store_true',
                        help='Check that repeated exports retain no private worker graphs or stale photo images')
    parser.add_argument('--width', type=int, default=1536)
    parser.add_argument('--repeat', type=int, default=3)
    options = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    if options.identity and options.portraits:
        parser.error('--identity and --portraits select different stacks')
    assert options.width >= 192 and options.repeat >= 1
    assert not options.raw_dng or (not options.icc and not options.width % 2 and not round(options.width * 2 / 3) % 2)
    assert bpy.app.background and not catalog.library(bpy.context).photos
    assert not engine.backend_error(), engine.backend_error()
    with TemporaryDirectory(prefix='jpg-six-') as root:
        with patch.object(catalog, 'cache_dir', return_value=Path(root)):
            benchmark(Path(root), options.width, options.repeat, options.icc)
