# SPDX-License-Identifier: GPL-3.0-or-later
"""Real-window regression for automatic photo preview resolution.

With the extension installed and enabled, run
blender --offline-mode --enable-event-simulate --window-geometry 20 20 1200 850 \
    --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/pass-marker
Only a local Linux build without a Film backend may append --skip-film.
Use --baseline with the 1.4.2-beta.1 extension for the manual Full/Proxy comparison.
Use --detail on the tiled build and --reference on beta.3 to time drawn 1:1 detail.
Use --pan-grain for repeated pans with full-density Production grain, or
--grain-reference on the earlier whole-frame-only grain path.
Add --hold-full to --pan-grain for a separate cache check that defers binding
the full result. Do not use that run for timings.
Add --trace-pan to --pan-grain to diagnose worker scheduling separately from timing.
Add --raw-dng to --pan-grain to import a 3600×2400 Bayer DNG and exercise
LibRaw at both resolutions. This also works with --trace-pan or --charts.
Use --detail --early-zoom to zoom as soon as Fit is navigable during a Film scan.
Use --reader-zoom for 1:1 at the first timer after native refinement starts
(deferred full scan or full Reader binding). --reader-switch
zooms at that same instant, then switches on the next tick. --serial-reader
keeps a deliberate post-composite race window for the separate region
and learned-budget regressions. Do not use it to time first previews.
Use --zoom-in-flight to measure the first visible 1:1 detail when the automatic
full scan is already rendering. It accepts a verified detail tile, a crop from
the in-flight full scan or the native Viewer. Add --region-only to disallow
a second renderer and require a visible full-scan crop and stable handoff
before recording the same full-resolution hashes as --six-stages, or use
--region-switch to switch while that verified crop is still visible.
The latter tracks worker identity, dispatch and binding times from keypress,
then hashes the next photo's settled Fit buffers after the timed observation.
With --raw-dng the outgoing image is DNG and the next image is still blue.jpg.
--region-controls disables the Levels card during live compositing and checks
that no old region is drawn again. --region-fit returns to Fit during the scan
and verifies that the pending write was withdrawn. These diagnostics change the cold-start budget. Keep them separate from normal timings.
Use --learn-scan to run the same zoom after settling a different photo. It
checks the new decision against the first worker's actual service time.
Add --trace-gaps to --learn-scan, --reader-zoom or --six-stages to record
timer intervals, viewport operations, test pixel reads and full-frame checks.
With --six-stages or --learn-scan, add --trace-passive to delay pixel checks
until after the timer stops. The six-stage probe uses the matching POST_PIXEL
draw and View2D framing in place of querying the Viewer's buffer dimensions.
Add --trace-stalls to a passive trace to compare main-thread CPU time with
an external observer. On Mac this samples the native stack after a long gap.
Use only in a separate diagnostic run, outside the latency comparisons.
Use --native-large with --six-stages --trace-passive --trace-gaps --trace-draw
for a 6048×4032 JPEG and the full-size Reader cache loading times.
Add --large-zoom to request actual pixels as soon as Fit is visible.
Use --large-guard instead to trace idle resource decisions for up to 15 s
and simulate the same explicit zoom only if automatic promotion has not started.
Add --large-reserve to cap reported headroom at 3 GiB for a controlled pair.
The cap can only reduce measured headroom. No real memory is allocated.
With --large-reserve add --during-read to zoom on the first tick after
the idle JPEG read starts, or --early-control to zoom after one second
at Fit on builds without disk preparation.
Add --large-pan with --during-read to measure four real Image Editor
pans shortly after the full Film request has been submitted.
Use --large-roundtrip instead to toggle Fit and 1:1 again during the native pass.
With --large-reserve and the 15 s Fit dwell, add --large-late to defer the
first staged tile load for up to 2.65 s. PERF_LARGE_LATE times start at
the original tile request. A release time of -1 means no later load check.
PERF_LARGE_HANDOFF reports explicit large zooms in seconds from selection.
Busy counts sample COMPOSITE between the first tile and the host observing
the Film result. The scan subset starts no earlier than Film submission.
Use --auto-full to wait at Fit for native pixels and navigate with Down and Up.
Use --auto-look instead to time the first composited six-effect Fit and the
native result separately, including another warm Down/Up pair.
Use --reuse-export for a six-card native scan, verified export and uncached
32-bit EXR reference, optionally with --raw-dng. Use --reuse-edits in its
place to also change Levels, then change exposure with the old scan held.
Use --six-stages for just the initial Fit and native result. Repeat in fresh
processes with --six-stages --omit-grain and --six-stages --omit-film to
isolate grain and Film costs while leaving Auto Level active.
Use --edit-look to switch stocks while the first full Film pass is in flight.
When the Reader still holds Fit, require the new stock at Fit before native.
Use --auto-takeover to zoom during the idle full decode. This holds one poll
for deterministic input, so do not use that pass for timings.
Use --auto-switch to change images while the automatic full read is pending.
Add --raw-dng to an automatic test for a Bayer DNG as the first photo.
Add --default-stack to an automatic test to keep just the two default effects.
Use --browse alone for repeated six-effect Viewer arrow-key transitions.
Use --pinned alone for 1:1 transitions and cache reuse with all six effects.
Use --pinned-detail alone to check the first visible crop on the second photo.
Use --pinned-paint alone to distinguish successive frames by stripe direction.
Use --pinned-reuse alone to require the correct cached crop on every warm
redraw until native composition completes. Do not use this run for timing.
Use --pinned-rapid alone to alternate warm arrows without waiting for the
previous composition, checking active crops and the final native result.
Use --pinned-sequence to browse five distinct photos and reverse direction
to check which visible areas were evicted on the way out.
Use --pinned-large to revisit two 6048 x 4032 frames at 1:1 and check the
cached pixels against a separate readback of the final native Viewer.
With --trace-gaps, --trace-draw records elapsed wall time between Image
Editor callbacks without reading pixels or synchronizing the GPU.
Use --camera-source /local/photo width height on its own for passive Fit and
native timing with a private fixture. Supply the oriented decoded dimensions.
Use --pinned-follow to enable the pin after settling, then move to a new detail.
Use --rapid-switch on an adaptive build to switch photos mid-decode instead.
Use -b with a fresh directory instead of a marker and --charts to save the
same JPEGs for an external comparison. Add --pan-grain for the second target.
Use --charts --pan-grain --oriented for distinct targets in external recordings.
"""
from contextlib import closing, ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, crop_node, edited_preview, film_node, film_preview, gallery, jobs,
    levels_node, native_effects, preview_guard, retouch_node, spektrafilm_engine,
)

args = sys.argv[sys.argv.index('--') + 1:]
marker = Path(args[0])
trace_stalls = '--trace-stalls' in args
if trace_stalls:
    args.remove('--trace-stalls')
    assert '--trace-passive' in args and '--trace-gaps' in args
measure_pan = '--measure-pan' in args
if measure_pan:
    args.remove('--measure-pan')
    assert '--reader-zoom' in args
# Optional local camera fixture. Copy to a private test folder. Keep the input
# path out of gallery names and never include a user's photo in an archive.
camera_source = None
if args[1:2] == ['--camera-source']:
    assert len(args) == 5, 'Use --camera-source /path/to/photo width height'
    camera_source = Path(args[2]).resolve(strict=True)
    camera_size = int(args[3]), int(args[4])
    assert camera_source.is_file() and min(camera_size) > 0 and max(camera_size) > 1024
    args[1:] = ['--six-stages', '--trace-gaps', '--trace-passive']
native_large = '--native-large' in args
large_guard = '--large-guard' in args
large_reserve = '--large-reserve' in args
during_read = '--during-read' in args
large_roundtrip = '--large-roundtrip' in args
if large_roundtrip:
    assert during_read and '--large-pan' not in args
    args.remove('--large-roundtrip')
large_pan = '--large-pan' in args
if large_pan:
    assert during_read
    args.remove('--large-pan')
early_control = '--early-control' in args
large_late = '--large-late' in args
if large_late:
    assert large_reserve and not (during_read or early_control)
    args.remove('--large-late')
if during_read or early_control:
    assert large_reserve and during_read != early_control
    args.remove('--during-read' if during_read else '--early-control')
if large_reserve:
    assert large_guard
    args.remove('--large-reserve')
if large_guard:
    assert native_large and '--large-zoom' not in args
    args.remove('--large-guard')
large_zoom = '--large-zoom' in args
if large_zoom:
    assert native_large
    args.remove('--large-zoom')
if native_large:
    args.remove('--native-large')
    assert not camera_source and sorted(args[1:]) == [
        '--six-stages', '--trace-draw', '--trace-gaps', '--trace-passive']
# In passive traces a ready token is a state transition, not proof of a
# visible pixel. Keep framebuffer inspection and verify both float buffers
# outside the timed loop. Ordinary runs still check each transition.
trace_boundaries = '--trace-draw' in args
if trace_boundaries:
    args.remove('--trace-draw')
    assert '--trace-gaps' in args
serial_reader = '--serial-reader' in args
if serial_reader:
    args.remove('--serial-reader')
    assert '--learn-scan' in args or '--zoom-in-flight' in args
trace_passive = '--trace-passive' in args
if trace_passive:
    args.remove('--trace-passive')
    assert sorted(args[1:]) in (['--learn-scan', '--trace-gaps'], ['--six-stages', '--trace-gaps'],
                                ['--raw-dng', '--six-stages', '--trace-gaps'])
trace_gaps = '--trace-gaps' in args
if trace_gaps:
    args.remove('--trace-gaps')
    assert set(args[1:]) & {'--learn-scan', '--reader-zoom', '--six-stages'}
assert set(args[1:]) <= {'--skip-film', '--baseline', '--rapid-switch', '--detail', '--reference', '--pan-grain',
                         '--grain-reference', '--charts', '--hold-full', '--trace-pan', '--oriented', '--browse',
                         '--early-zoom', '--pinned', '--pinned-detail', '--pinned-paint', '--pinned-reuse',
                         '--pinned-rapid', '--pinned-sequence', '--pinned-large', '--pinned-follow', '--raw-dng',
                         '--auto-full', '--auto-takeover', '--auto-switch', '--auto-look', '--default-stack',
                         '--reuse-export', '--reuse-edits', '--six-stages', '--omit-grain', '--omit-film', '--edit-look',
                         '--large-fit', '--reader-zoom', '--reader-switch', '--zoom-in-flight', '--learn-scan', '--during-film', '--cancel-export',
                         '--region-only', '--region-switch', '--region-controls', '--region-fit'}
early = '--early-zoom' in args
assert not early or set(args[1:]) == {'--detail', '--early-zoom'}
pan_grain = '--pan-grain' in args
raw_dng = '--raw-dng' in args
takeover = '--auto-takeover' in args
auto_switch = '--auto-switch' in args
reuse_edits = '--reuse-edits' in args
reuse_export = '--reuse-export' in args or reuse_edits
six_stages = '--six-stages' in args or reuse_export
passive_six = trace_passive and six_stages
omit_grain = '--omit-grain' in args
omit_film = '--omit-film' in args
assert not (omit_grain or omit_film) or (six_stages and not (omit_grain and omit_film))
edit_look = '--edit-look' in args
learn_scan = '--learn-scan' in args
region_switch = '--region-switch' in args
region_controls = '--region-controls' in args
region_fit = '--region-fit' in args
force_region = '--region-only' in args or region_switch or region_controls or region_fit
if force_region:
    assert '--zoom-in-flight' in args
    assert len(set(args[1:]) - {'--raw-dng'}) == 2
reader_switch = '--reader-switch' in args
reader_zoom = '--reader-zoom' in args
zoom_in_flight = '--zoom-in-flight' in args or learn_scan or reader_zoom
during_film = '--during-film' in args or zoom_in_flight or reader_switch
cancel_export = '--cancel-export' in args
auto_look = ('--auto-look' in args or six_stages or edit_look or during_film
             or '--large-fit' in args or cancel_export)
automatic = takeover or auto_switch or auto_look or '--auto-full' in args
default_stack = '--default-stack' in args
assert not default_stack or (automatic and not auto_look)
if automatic:
    assert len(set(args[1:]) - {'--raw-dng', '--default-stack', '--omit-film', '--omit-grain',
                                '--region-only', '--region-switch', '--region-controls', '--region-fit'}) == 1
elif raw_dng:
    assert pan_grain and set(args[1:]) <= {'--pan-grain', '--raw-dng', '--trace-pan', '--charts'}
    assert not ('--charts' in args and '--trace-pan' in args)
red_name = 'red.dng' if raw_dng else 'red.jpg'
if camera_source:
    red_name = 'red' + camera_source.suffix.lower()
oriented = '--oriented' in args
assert not oriented or (pan_grain and '--charts' in args)
hold_full = '--hold-full' in args
trace = '--trace-pan' in args
assert not trace or (pan_grain and not hold_full)
assert not hold_full or pan_grain
grain = pan_grain or '--grain-reference' in args or automatic
browse = '--browse' in args
assert not browse or args[1:] == ['--browse']
pinned_detail = '--pinned-detail' in args
large = '--pinned-large' in args
follow = '--pinned-follow' in args
pinned_reuse = '--pinned-reuse' in args or large or follow
pinned_rapid = '--pinned-rapid' in args
sequence = '--pinned-sequence' in args
pinned_paint = '--pinned-paint' in args or pinned_reuse or pinned_rapid or sequence
pinned = '--pinned' in args or pinned_detail or pinned_paint
assert not pinned or len(args) == 2
detail = '--detail' in args or pan_grain
measure = detail or grain or '--reference' in args or '--charts' in args
skip_film = '--skip-film' in args
baseline = '--baseline' in args
rapid_switch = '--rapid-switch' in args
assert not (rapid_switch and baseline)
assert not skip_film or (sys.platform == 'linux' and spektrafilm_engine.backend_error())
assert not marker.exists(), f'Use a fresh marker path: {marker}'
WIDTH, HEIGHT = (1920, 1280) if pinned else (3600, 2400)
if native_large:
    WIDTH, HEIGHT = 6048, 4032
if camera_source:
    WIDTH, HEIGHT = camera_size
if '--large-fit' in args:
    WIDTH, HEIGHT = 4320, 2880
if edit_look or reuse_export:
    WIDTH, HEIGHT = 2304, 1536
if large:
    WIDTH, HEIGHT = 6048, 4032
    from bl_ext.user_default.raw_photo_editor import focus_cache, focus_memory
    large_reads = []
    read_crop = focus_cache._read_crop

    def track_read(*params):
        start = monotonic()
        result = read_crop(*params)
        large_reads.append(round(monotonic()-start, 4))
        print('LARGE_READ', params[1], result.shape, result.nbytes, 's', large_reads[-1], flush=True)
        print('LARGE_BOUNDS', params[2], flush=True)
        return result

    focus_cache._read_crop = track_read


def chart(path, blue, *, pin=pinned_paint, period=4):
    width, height = (1920, 1280) if pin and not large else (WIDTH, HEIGHT)
    # A broad colored center survives film, Auto Level and all preview scales.
    rgb = np.empty((height, width, 3), np.uint8)
    rgb[..., 0] = np.linspace(130, 255, width, dtype=np.uint8)
    rgb[..., 1] = np.linspace(0, 160, height, dtype=np.uint8)[:, None]
    rgb[..., 2] = 40
    if pin:
        # Horizontal on red, vertical on blue. Do not count the departing
        # photograph just because the old view is already sharp and at 1:1.
        x = np.arange(int(width*.52), int(width*.68))
        y = np.arange(int(height*.52), int(height*.70))
        stripes = np.where((x if blue else y[:, None]) % period < period//2, 25, 230)
        rgb[y[0]:y[-1]+1, x[0]:x[-1]+1] = stripes[..., None]
    elif (measure and not blue) or (pinned_detail and blue) or automatic:
        # Two-pixel line pairs around the panned inspection point. The 1:1
        # framebuffer must resolve them before we report a visible detail.
        x = np.arange(int(width*.52), int(width*.68))
        rgb[int(height*.52):int(height*.70), x, :] = np.where(x % 4 < 2, 25, 230)[:, None]
        if grain:
            if oriented:
                # The screen recorder must tell a newly resolved pan from
                # the original target returning after a temporary overlay.
                y = np.arange(int(height*.52), int(height*.70))
                rgb[y, int(width*.18):int(width*.45), :] = np.where(y % 4 < 2, 25, 230)[:, None, None]
            else:
                x = np.arange(int(width*.18), int(width*.45))
                rgb[int(height*.52):int(height*.70), x, :] = np.where(x % 4 < 2, 25, 230)[:, None]
    if blue:
        rgb = rgb[..., ::-1].copy()
    if path.suffix == '.dng':
        import runpy
        runpy.run_path(str(Path(__file__).with_name('dng_chart.py')))['write'](path, rgb)
        return
    with closing(oiio.ImageOutput.create(str(path))) as output:
        assert output.open(str(path), oiio.ImageSpec(width, height, 3, oiio.UINT8))
        assert output.write_image(rgb)


def reader_size(image):
    """Read the verified dimensions without making Blender decode a deferred Reader."""
    if hasattr(catalog, 'preview_size'):
        return tuple(catalog.preview_size(image))
    return tuple(image.size)


def check_raw(photo, stage):
    from bl_ext.user_default.raw_photo_editor import adaptive_preview, raw_backend
    developer = native_effects.effect_node(photo.scene.compositor_effects[1])
    limit = adaptive_preview.bound_limit(photo)
    assert bool(limit) == (stage == 'fit')
    req = catalog.request(photo, 'preview', developer, preview_limit=limit)
    settings = req['settings']
    assert req['key'] == photo.decode_key and settings['camera_input'] == 'AUTO'
    assert (settings['white_balance'], settings['look'], developer.auto_exposure) == ('CAMERA', 'NONE', 'AS_SHOT')
    profile, _, edge = raw_backend.decode_metadata(req['output'], include_source_edge=True)
    assert profile == 'Embedded DNG calibration', profile
    assert not limit or edge == WIDTH
    print('PREVIEW_RAW', stage, (WIDTH, HEIGHT), reader_size(photo.image), profile, flush=True)


def workflow(photo):
    scene = photo.scene
    kinds = [compositor.READER_TYPE, compositor.DEVELOPER_TYPE, retouch_node.TYPE,
             crop_node.TYPE, film_node.FILM_TYPE, levels_node.TYPE]
    if default_stack:
        assert [native_effects.effect_node(e).bl_idname for e in scene.compositor_effects] == kinds[:2]
        return
    with bpy.context.temp_override(scene=scene):
        if skip_film:
            # Avoid benchmarking the software OpenGL emulation on Linux CI.
            scene.render.compositor_device = 'CPU'
            kinds.remove(film_node.FILM_TYPE)
            for kind in kinds[2:]:
                assert bpy.ops.blender_raw.add_native_effect(kind=kind) == {'FINISHED'}
        else:
            assert bpy.ops.blender_raw.add_photo_workflow() == {'FINISHED'}
    nodes = [native_effects.effect_node(effect) for effect in scene.compositor_effects]
    assert [node.bl_idname for node in nodes] == kinds
    if not skip_film:
        if grain:
            film_node.apply_stock_defaults(nodes[4], 'fujifilm_eterna_250')
            nodes[4].grain = not omit_grain
        nodes[4].live_preview = True
        if six_stages or force_region:
            # Bypass only the preview. Pausing Film could retain a previous scan.
            scene.compositor_effects[4].enable_for_preview = not omit_film
            assert all(e.enable_for_preview == (i != 4 or not omit_film)
                       for i, e in enumerate(scene.compositor_effects))
            assert scene.compositor_effects[4].enable_for_render and nodes[5].auto_level


def view(region):
    # Measure the actual drawn field of view independently of the add-on.
    x0, y0 = region.view2d.region_to_view(0, 0)
    x1, y1 = region.view2d.region_to_view(region.width, region.height)
    return np.array([(x0+x1)/2, (y0+y1)/2, region.width/(x1-x0), region.height/(y1-y0)])


def check_fit(frame, region):
    assert np.allclose(frame[:2], .5, atol=.01), frame
    fill = max(frame[2]/region.width, frame[3]/region.height)
    # Older builds can fit the temporary 1920x1080 Viewer before the photo arrives.
    if not baseline:
        assert .90 <= fill <= 1.01, (frame, fill)


def ready(photo, size):
    if photo.status != 'Ready' or jobs.developing(photo.uid) or edited_preview._fit_requests:
        return False
    for effect in photo.scene.compositor_effects:
        if omit_film and not effect.enable_for_preview:
            continue
        node = native_effects.effect_node(effect)
        if node.bl_idname not in {film_node.FILM_TYPE, retouch_node.TYPE}:
            continue
        status, message = film_preview.preview_status(node)
        assert status != 'ERROR', message
        image = film_preview._result_image(node)
        if (node.bl_idname == retouch_node.TYPE and status == 'IDLE' and image is None
                and node.status == getattr(film_preview, '_DEFERRED', None)):
            continue
        if status != 'READY' or not image or tuple(image.size) != size:
            return False
    return True


def current_token(photo):
    token = edited_preview._finished or edited_preview._settled
    return (bool(token) and token[:2] == (photo.scene.as_pointer(), photo.uid)
            and token[-1] == photo.decode_key and token == edited_preview._signature(photo.scene))


def matching_draw(photo, viewer, region, start):
    # Keep the exact completion object. A later composite of the same grade
    # needs its own draw, even when both signatures compare equal.
    token = edited_preview._finished or edited_preview._settled
    return bool(viewer and passive_draw and passive_draw[0] >= start and token
                and passive_draw[1] is token and passive_draw[2] == viewer.session_uid
                and token[:2] == (photo.scene.as_pointer(), photo.uid) and token[-1] == photo.decode_key
                and np.allclose(passive_draw[3], view(region), rtol=0, atol=.001))


def read_sample(image, start, count):
    assert not trace_passive
    if not trace_gaps:
        return image.pixels[start:start+count]
    begin = monotonic()
    try:
        return image.pixels[start:start+count]
    finally:
        trace_spans.append((begin, monotonic(), 'probe_read'))


def pixel(viewer, size):
    i = 4 * ((size[1]//2)*size[0] + size[0]//2)
    return tuple(read_sample(viewer, i, 4))


def matches(photo, rgba):
    r, _, b, a = rgba
    return a > .9 and (b-r if photo.name.endswith('blue.jpg') else r-b) > .01


def frame_digests(photo, viewer, *, size=None, event='PERF_FRAME'):
    """Only read both float buffers after the timed observation is complete."""
    begin = monotonic()
    from hashlib import sha256
    size = size or (WIDTH, HEIGHT)
    film = native_effects.effect_node(photo.scene.compositor_effects[4])
    scan = film_preview._result_image(film)
    for label, item in (('film', scan), ('viewer', viewer)):
        assert tuple(item.size) == size, tuple(item.size)
        pixels = np.empty(size[0] * size[1] * 4, np.float32)
        item.pixels.foreach_get(pixels)
        assert np.isfinite(pixels).all()
        if event == 'PERF_PASSIVE_FRAME' and label == 'viewer':
            center = pixels.reshape(size[1], size[0], 4)[size[1]//2, size[0]//2]
            if camera_source:
                assert np.ptp(pixels[::4]) > .001, 'Missing detail in the completed Viewer'
            else:
                assert matches(photo, center), center
        print(event, label, sha256(pixels).hexdigest(), flush=True)
        del pixels
    if large_guard and event == 'PERF_PASSIVE_FRAME':
        # Do not perturb the latency measurements. After both full-frame
        # checks, exercise a real pixel consumer of the shared Reader ID.
        original = photo.image
        reader, developer = [native_effects.effect_node(photo.scene.compositor_effects[i]) for i in (0, 1)]
        assert reader.node_tree.nodes['Decoded Image'].image == original
        assert developer.node_tree.nodes['As Shot RAW'].image == original
        assert developer.node_tree.nodes['Developed RAW'].image == original
        from bl_ext.user_default.raw_photo_editor import native_preview
        effects = photo.scene.compositor_effects
        cards = [native_effects.effect_node(e) for e in effects]
        assert all(e.enable_for_render and e.enable_for_preview for e in effects)
        assert not any(n.mute for n in cards)
        bypass = ''.join(str(int(native_preview.output(n).mute)) for n in cards)
        assert bypass in {'000000', '110000'}, bypass
        if bypass == '110000':
            # Change only the ordinary Scene Effect switch. The next graph
            # update must wake both groups without a plugin refresh call.
            assert not original.has_data
            effects[4].enable_for_preview = False
            bpy.context.view_layer.update()
            assert all(not native_preview.output(n).mute for n in cards)
            assert not effects[4].enable_for_preview and effects[4].enable_for_render
        print('PERF_LARGE_PROXY', bypass, flush=True)
        assert catalog.ensure_cache_pixels(original) and tuple(original.size) == size
        pixels = np.empty(size[0] * size[1] * 4, np.float32)
        original.pixels.foreach_get(pixels)
        assert np.isfinite(pixels).all() and np.ptp(pixels[::4]) > .001
        print('PERF_LARGE_ORIGINAL', sha256(pixels).hexdigest(), flush=True)
        del pixels
    if trace_gaps:
        trace_spans.append((begin, monotonic(), 'probe_digest'))


def observe_look(look, region, photo, viewer, size):
    """Require a completed Film scan. Passive diagnostics record readiness without sampling."""
    native = size == (WIDTH, HEIGHT)
    if ('native' if native else 'fit') in look:
        return
    scene = photo.scene
    token = edited_preview._finished or edited_preview._settled
    if (not token or token[:2] != (scene.as_pointer(), photo.uid) or token[-1] != photo.decode_key
            or viewer.type != 'COMPOSITING' or bpy.context.window.scene != scene or edited_preview.fitting(scene)):
        return
    film = native_effects.effect_node(scene.compositor_effects[4])
    scan = film_preview._result_image(film)
    draft = bool(scan and film_preview._DRAFT in scan)
    if omit_film:
        assert not scan and not scene.compositor_effects[4].enable_for_preview
        if not ready(photo, size):
            return
    elif not scan or tuple(scan.size) != size:
        return
    elif draft:
        if 'draft' in look:
            return
    else:
        if not ready(photo, size):
            return
        (signature, reusable), missing = film_preview._signature(film, scene)
        if (missing or not reusable or film.get(film_preview._stamp_key(film)) !=
                signature + ':' + str(scan.get('photo_editor_decode_cache'))):
            return
    frame = view(region)
    fill = max(frame[2] / region.width, frame[3] / region.height)
    scale_matches = abs(frame[2] - WIDTH) < 2 if native and look.get('large_zoom') else .90 <= fill <= 1.01
    if not (scale_matches and np.allclose(frame[:2], .5, atol=.01)):
        return
    if token != edited_preview._signature(scene):
        return
    rgba = None if trace_passive else pixel(viewer, size)
    if not trace_passive and not matches(photo, rgba):
        return
    elapsed = monotonic() - look['start']
    if region_switch and look['label'] == 'switch' and not draft and not native:
        look['fit_identity'] = (size, token, scan.session_uid, viewer.session_uid)
    stages = ['draft'] if draft else (['fit', 'native'] if native else ['fit'])
    for stage in stages:
        if stage not in look:
            look[stage] = elapsed
            prefix = 'PERF_READY_' if trace_passive else 'LOOK_'
            print(prefix + stage.upper(), look['label'], photo.name, f'{elapsed:.3f}s', size, rgba, flush=True)
            if passive_six:
                if native_large and stage == 'native':
                    look['native_draw'] = passive_draw[0]
                    if large_guard:
                        look['reader_draw'] = passive_draw[4:]
                print('PERF_PASSIVE_DRAW', stage, f'elapsed={passive_draw[0]-look["start"]:.6f}', flush=True)
    return rgba


def wait_frame(area, region, photo, stage, start, *, full=False, focus=None, allow_native_fit=False, look=None):
    global trace_phase
    trace_phase = stage
    stable = None
    previous = None
    first = None
    aligned = False
    busy_ticks = mismatches = 0
    last_pixel = None
    timeout = 100 if pinned_rapid and stage.startswith('pinned 2 ') else 240 if large else 480
    if camera_source and full:
        # Match the large-frame watchdog plus time for Reader, Fit and handoff.
        timeout = max(timeout, 120 + min(1200, WIDTH * HEIGHT / 24_000))
    last_diagnostic = -10.0
    while monotonic() - start < timeout:
        yield
        if large and monotonic() - start > last_diagnostic + 15:
            last_diagnostic = monotonic() - start
            print('LARGE_STATE', stage, round(last_diagnostic, 2), 'busy_ticks', busy_ticks,
                  'mismatches', mismatches, 'last_pixel', last_pixel, 'first', first,
                  'aligned', aligned, 'fit', bool(edited_preview._fit_requests), flush=True)
        if pinned_rapid and focus is not None:
            assert bpy.context.window_manager.windows[0].scene == photo.scene, stage
        assert not photo.error, photo.error
        if pinned_reuse and focus is not None and edited_preview._fit_requests:
            # Exercise repainting the same texture throughout a busy composite.
            area.tag_redraw()
        if preview_guard.busy():
            busy_ticks += 1
            stable = None
            continue
        viewer = area.spaces.active.image
        size = reader_size(photo.image) if photo.image else None
        if passive_six:
            matched = matching_draw(photo, viewer, region, start)
            displayed = 'drawn' if matched else None
        else:
            displayed = tuple(viewer.size) if viewer and viewer.has_data else None
            matched = size == displayed
        if (size, displayed) != previous:
            previous = size, displayed
            print(f'{stage} +{monotonic()-start:.3f}s Reader {size} Viewer {displayed}', flush=True)
        # The original can replace Fit between two 80 ms polls. Once the
        # completed Film, signature, framing and pixel (or matching passive
        # draw) have all passed, start watching the full frame immediately.
        # Keep the ordinary stability interval for native and ungraded views.
        # Reader navigation waits for its own in-flight trigger below. A
        # deferred scan can invalidate Ready before a second Fit sample,
        # leaving the test waiting for a frame it already verified.
        reader_fit = (reader_zoom or reader_switch) and stage in {'first fit', 'switch in flight'}
        awaiting_fit = bool((reader_fit or (stage == 'first fit' and not during_film))
                            and look and 'fit' not in look and size and size != (WIDTH, HEIGHT) and matched)
        sample = observe_look(look, region, photo, viewer, size) if look and size and matched else None
        if awaiting_fit and 'fit' in look:
            assert current_token(photo) and ready(photo, size)
            assert (trace_passive and matching_draw(photo, viewer, region, start)
                    or (not trace_passive and sample is not None and matches(photo, sample)))
            frame = view(region)
            check_fit(frame, region)
            print('FIT_VERIFIED', size, flush=True)
            return frame
        expected = size == (WIDTH, HEIGHT) if full else size and 0 < max(size) < WIDTH
        if allow_native_fit and not full and size == (WIDTH, HEIGHT):
            # A warm Viewer can keep its original pixels at the fitted zoom.
            # Require a completed native bind, never merely the right canvas.
            from bl_ext.user_default.raw_photo_editor import adaptive_preview
            expected = (not adaptive_preview.bound_limit(photo)
                        and photo.decode_key == catalog.request(photo, 'preview', preview_limit=0)['key'])
        if not expected or not matched:
            stable = None
            continue
        if trace_passive and (viewer.type != 'COMPOSITING' or not current_token(photo) or not ready(photo, size)):
            stable = None
            continue
        if first is None:
            # Keep the existing sample for timeout diagnostics. A second
            # Image.pixels slice can copy the entire 24 MP Viewer again.
            if not trace_passive:
                last_pixel = sample or pixel(viewer, size)
                if not matches(photo, last_pixel):
                    mismatches += 1
                    continue
            first = monotonic() - start
            print(f'{stage} first +{first:.3f}s {size}', flush=True)
            if full and (measure or automatic) and not trace_passive:
                # Native Viewer pixels and POST_PIXEL overlays can live in
                # separate framebuffers. Check the same line pairs directly
                # on the completed Viewer on both versions.
                col, row = round(WIDTH * .60), round(HEIGHT * .40)
                offset = 4 * (WIDTH * row + col)
                line = np.array(read_sample(viewer, offset, 192))[::4]
                contrast = float(np.mean(abs(line[2:] - line[:-2])))
                print(f'1:1 Viewer +{first:.3f}s line contrast {contrast:.4f}', flush=True)
                assert contrast > .16
            if baseline and stage in {'zoom', 'fit again'}:
                # Reproduce the native Image menu actions once Full/Proxy is visible.
                with bpy.context.temp_override(window=bpy.context.window, area=area, region=region):
                    if full:
                        assert bpy.ops.image.view_zoom_ratio(ratio=1.) == {'FINISHED'}
                        assert bpy.ops.image.view_pan(offset=(118, -79)) == {'FINISHED'}
                    else:
                        assert bpy.ops.image.view_all(fit_view=True) == {'FINISHED'}
                continue
        if focus is not None and not aligned and not edited_preview._fit_requests:
            # A full-size Viewer can precede the pending focus restore. Keep
            # its first pixel separate from the point the user is inspecting.
            frame = view(region)
            drift = max(abs(frame[:2] - focus[:2]) * frame[2:])
            if abs(frame[2] - WIDTH) < 2 and drift < 1. and matches(photo, pixel(viewer, size)):
                print(f'{stage} aligned +{monotonic()-start:.3f}s {drift:.4f} px', flush=True)
                aligned = True
        if early and stage == 'first fit':
            from bl_ext.user_default.raw_photo_editor import adaptive_preview
            if adaptive_preview._visible() == photo:
                frame = view(region)
                fill = max(frame[2]/region.width, frame[3]/region.height)
                if .90 <= fill <= 1.01 and np.allclose(frame[:2], .5, atol=.01):
                    node = native_effects.effect_node(photo.scene.compositor_effects[4])
                    print('PREVIEW_EARLY', film_preview.preview_status(node)[0], flush=True)
                    return frame
            continue
        if not ready(photo, size):
            stable = None
            continue
        frame = view(region)
        if stable is None or not np.allclose(stable[1], frame, atol=1e-5):
            stable = monotonic(), frame
        elif monotonic() - stable[0] >= (.08 if automatic and not full else .65):
            assert viewer.type == 'COMPOSITING' and bpy.context.window.scene == photo.scene
            # Check a rendered pixel so a stale canvas of the right dimensions cannot pass.
            rgba = None if trace_passive else pixel(viewer, size)
            if not trace_passive:
                assert matches(photo, rgba), (stage, rgba)
            assert focus is None or aligned, (stage, frame, focus)
            print(f'{stage} settled +{monotonic()-start:.3f}s {size} view {frame} RGBA {rgba}', flush=True)
            return frame
    pending = edited_preview._fit_requests.get(bpy.context.window.as_pointer())
    raise AssertionError((stage, 'preview timed out', previous, photo.status, stable, dict(
        busy_ticks=busy_ticks, mismatches=mismatches, last_pixel=last_pixel, first=first, aligned=aligned,
        active=bpy.context.window.scene == photo.scene, fitting=bool(pending),
        matching_decode=bool(pending and pending.decode_key == photo.decode_key))))


def correct_stripes(red, vertical):
    dx = float(np.mean(abs(red[:, 2:] - red[:, :-2])))
    dy = float(np.mean(abs(red[2:, :] - red[:-2, :])))
    along, across = (dy, dx) if vertical else (dx, dy)
    return along < .08 and across > .16


def visible_stripes(focus, vertical):
    import gpu
    region = bpy.context.region
    frame = view(region)
    if abs(frame[2] - WIDTH) > 2 or max(abs(frame[:2] - focus[:2]) * frame[2:]) >= 1.:
        return False
    pixels = gpu.state.active_framebuffer_get().read_color(
        region.width//2-16, region.height//2-16, 32, 32, 4, 0, 'FLOAT')
    return correct_stripes(np.array(pixels, dtype=np.float32).reshape(32, 32, 4)[..., 0], vertical)


def observe_switch(start, area, scene_id, focus, vertical, readings):
    if readings or bpy.context.area != area or bpy.context.scene.session_uid != scene_id:
        return
    if visible_stripes(focus, vertical):
        readings.append(monotonic() - start)


def observe_reuse(start, area, scene_id, focus, vertical, readings, decode_key, draws):
    from bl_ext.user_default.raw_photo_editor import focus_cache
    if bpy.context.area != area or bpy.context.scene.session_uid != scene_id:
        return
    active = focus_cache.active()
    if decode_key is None:
        # A first visit may show a freshly calculated tile, never a cached crop.
        draws.append(not active)
        observe_switch(start, area, scene_id, focus, vertical, readings)
        return
    request = edited_preview._fit_requests.get(bpy.context.window.as_pointer())
    # _post marks this Reader complete before the Fit timer consumes the request.
    pending = request and request.scene_id == scene_id and request.decode_key != decode_key
    if not pending and not active:
        return  # The native Viewer can use a separate framebuffer.
    # Check every redraw, including any last overlay between _post and Fit.
    # Record failures for the timer since Blender swallows draw exceptions.
    draws.append(False)
    draws[-1] = active and visible_stripes(focus, vertical)
    if pending and draws[-1] and not readings:
        readings.append(monotonic() - start)


def observe_rapid(area, focus, directions, draws):
    from bl_ext.user_default.raw_photo_editor import focus_cache
    if bpy.context.area != area or not focus_cache.active():
        return
    # Manual input can skip intermediate images. Validate what the selected
    # scene actually draws, independently of the last queued key.
    scene_id = bpy.context.scene.session_uid
    draws.append(False)
    draws[-1] = scene_id in directions and visible_stripes(focus, directions[scene_id])


def observe_detail(start, area, readings, target=None, sources=None):
    import gpu
    if bpy.context.area != area or readings:
        return
    region = bpy.context.region
    frame = view(region)
    if abs(frame[2] - WIDTH) > 2:
        return
    if target and max(abs(frame[:2] - target) * (WIDTH, HEIGHT)) >= 3:
        return
    source = 'viewer'
    if detail or pinned_detail or (zoom_in_flight and tuple(area.spaces.active.image.size) != (WIDTH, HEIGHT)):
        from bl_ext.user_default.raw_photo_editor import viewport_tile
        tile = viewport_tile._detail
        if not tile or not tile.drawn:
            return
        if target:
            x, y = frame[:2] * (WIDTH, HEIGHT)
            if not any(t.texture is not None and t.box[0] <= x-24 < x+24 <= t.box[2]
                       and t.box[1] <= y-2 < y+2 <= t.box[3] for t in tile.tiles):
                return
        assert tile.size == (WIDTH, HEIGHT) and tuple(area.spaces.active.image.size) != tile.size
        source = 'region' if getattr(tile, 'region_folder', None) else 'tile'
    elif tuple(area.spaces.active.image.size) != (WIDTH, HEIGHT):
        return
    pixels = gpu.state.active_framebuffer_get().read_color(
        region.width//2-24, region.height//2-2, 48, 4, 4, 0, 'FLOAT')
    red = np.array(pixels, dtype=np.float32).reshape(4, 48, 4)[..., 0]
    contrast = float(np.mean(abs(red[:, 2:] - red[:, :-2])))
    if contrast > .16:
        readings.append(monotonic() - start)
        if sources is not None:
            sources.append(source)
        print(f'1:1 drawn +{readings[0]:.3f}s line contrast {contrast:.4f}', flush=True)


def trace_worker():
    """Install before the first Fit so that the shared renderer records its timings."""
    from unittest.mock import patch
    launch = jobs._start

    def start(req, *args, **kwargs):
        if req.get('mode') != 'film_session':
            return launch(req, *args, **kwargs)
        req = dict(req, trace_worker=str(jobs._worker), trace_path=str(Path(scratch.name) / 'worker.trace'))
        with patch.object(jobs, '_worker', str(Path(__file__).with_name('trace_pan_worker.py').resolve())):
            return launch(req, *args, **kwargs)

    jobs._start = start


def trace_pan(start):
    """Trace both processes separately from latency comparisons."""
    from contextlib import ExitStack
    from time import time
    from unittest.mock import patch
    from bl_ext.user_default.raw_photo_editor import viewport_tile as tile
    stack = ExitStack()
    from bl_ext.user_default.raw_photo_editor import adaptive_preview as adaptive
    load, pan, request = tile.load, tile._pan, tile._request
    launch, poll, bind = jobs._start, adaptive._poll, catalog.apply_image
    offered = tile.film_session.offer_pan
    previous = None
    events = []
    if adaptive._worker and adaptive._worker.started >= start:
        # A zero-debounce decode can start before the first timer yield.
        events.append((round(adaptive._worker.started-start, 4), 'launch', 'preview', 'timer'))

    def mark(kind, *args):
        events.append((round(monotonic()-start, 4), kind, *args))

    def launch_decoder(req, *args, **options):
        mark('launch', req['mode'])
        return launch(req, *args, **options)

    def poll_decoder(now):
        done = poll(now)
        if done:
            mark('decode complete')
        return done

    def bind_reader(*args, **options):
        mark('bind reader')
        result = bind(*args, **options)
        mark('bound reader')
        return result

    def submit(*args):
        staged = getattr(tile, 'staged', lambda: False)()
        original = tile._detail
        mark('request', 'staged' if len(args) > 2 else 'bound')
        request(*args)
        if staged and tile._detail is original:
            mark('adopted')
        else:
            mark('sent')

    def receive():
        nonlocal previous
        state = tile._detail
        if state and state.pending:
            path = state.pending.path
            ready = path.is_file()
            if ready:
                mark('file ready', 'age_ms', round((time()-path.stat().st_mtime)*1000, 2))
            load()
            if ready:
                mark('load complete', 'slot', bool(state.slot and state.slot.is_dir()))
        else:
            load()
        if state and state.tiles and len(state.tiles) == 1:
            sample = (state.drawn, bool(state.slot and state.slot.is_dir()), bool(state.demand),
                      bool(state.pending), preview_guard.busy())
            if previous != sample:
                mark('drawn/slot/demand/pending/busy', *sample)
                previous = sample

    def dispatch(state, now, **options):
        if state.tiles and len(state.tiles) == 1 and state.demand and not state.pending:
            mark('pan timer', 'due_in_ms', round((state.due - now)*1000, 2),
                 'slot', bool(state.slot and state.slot.is_dir()))
        pan(state, now, **options)
        if state.worker and state.pending and len(events) < 100 and not any(e[1]=='secondary' for e in events):
            mark('secondary')

    def offer(*args):
        accepted = offered(*args)
        mark('offer', accepted, 'busy', preview_guard.busy())
        return accepted

    def report():
        path = Path(scratch.name) / 'worker.trace'
        for line in path.read_text(encoding='utf-8').splitlines():
            name, begin, end = line.split()
            if float(end) >= start:
                events.append((round(float(begin)-start, 4), 'worker', name, 'ms',
                               round((float(end)-float(begin))*1000, 2)))
        for event in sorted(events, key=lambda event: event[0]):
            print('PAN_TRACE', *event, flush=True)

    stack.callback(report)
    for owner, name, wrapped in ((jobs, '_start', launch_decoder), (adaptive, '_poll', poll_decoder),
                                  (catalog, 'apply_image', bind_reader),
                                  (tile, '_request', submit), (tile, 'load', receive),
                                  (tile, '_pan', dispatch), (tile.film_session, 'offer_pan', offer)):
        stack.enter_context(patch.object(owner, name, wrapped))
    return stack


def inspect_pans(window, area, region, start, readings, expected):
    from bl_ext.user_default.raw_photo_editor import viewport_tile
    while not readings:
        assert monotonic() - start < 150, 'First grain detail did not resolve'
        yield
    state = viewport_tile._detail
    assert state and state.recipe['grain'] and state.recipe['grain_model'] == 1
    initial = view(region)
    # An immediate pan after zoom can already have settled two textures.
    # Follow the one that painted the target, not an earlier off-centre request.
    x, y = initial[:2] * (WIDTH, HEIGHT)
    original = next(t for t in reversed(state.tiles) if t.texture is not None
                    and t.box[0] <= x-24 < x+24 <= t.box[2] and t.box[1] <= y-2 < y+2 <= t.box[3])
    texture = original.texture
    before = {id(t) for t in state.tiles}
    assert len(before) in (1, 2) and len({t.box for t in state.tiles}) == len(before)
    original_boxes = [t.box for t in state.tiles]
    print('PAN_INITIAL', original_boxes, 'visible', original.box, flush=True)
    used_viewer = False
    for step, target in enumerate((initial[0] - .30, initial[0])):
        expected[:] = [target, initial[1]]
        width = area.spaces.active.image.size[0]
        offset = round((target - view(region)[0]) * width)
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.image.view_pan(offset=(offset, 0)) == {'FINISHED'}
        started = monotonic()
        if trace:
            print('PAN_TRACE', round(started-start, 4), 'moved', step, flush=True)
        readings.clear()
        while not readings:
            yield
            assert monotonic() - started < 120, 'Pan timed out'
            if viewport_tile._detail is state:
                continue
            assert not hold_full, 'Lost tiles while full scan binding was held'
            # A native scan may win the race. Verify the live pan and the
            # actual two-pixel pattern at the new center before accepting it.
            if preview_guard.busy():
                continue
            image = area.spaces.active.image
            frame = view(region)
            if (not image or tuple(image.size) != (WIDTH, HEIGHT)
                    or abs(frame[2] - WIDTH) >= 2 or abs(frame[0] - target)*WIDTH >= 3):
                continue
            assert abs(frame[1] - initial[1])*HEIGHT < 3
            row, col = round(frame[1]*HEIGHT), round(frame[0]*WIDTH)
            pos = 4 * (row*WIDTH + col - 24)
            red = np.array(read_sample(image, pos, 192))[::4]
            contrast = float(np.mean(abs(red[2:] - red[:-2])))
            if contrast > .16:
                readings.append(monotonic() - start)
                used_viewer = True
                print('PAN_GRAIN Viewer at', frame[:2], 'contrast', contrast, flush=True)
        if not used_viewer:
            current = {id(t) for t in state.tiles}
            assert original.texture is texture and id(original) in current
            if step == 0:
                assert before < current and len(current) == len(before) + 1, (original_boxes, state.tiles)
                after_pan = current
            else:
                assert current == after_pan, 'Return triggered another tile'
            assert len({t.box for t in state.tiles}) == len(current)
        print('PAN_WORKER', step, 'secondary' if state.worker else 'shared', flush=True)
        print('PAN_PAINT', step, 'visible_s', round(readings[0] - (started - start), 4),
              'source', 'viewer' if used_viewer else 'tile', flush=True)
        print('PAN_GRAIN', step, 'visible_s', round(monotonic()-started, 4),
              'source', 'viewer' if used_viewer else 'tile',
              'boxes', [t.box for t in state.tiles], flush=True)
    if used_viewer:
        print('PASS native Viewer preserves panned 1:1 detail and return', flush=True)
        return
    assert state.pending is None and original.texture is not None
    print('PASS Production grain pan and return reuse the first texture', flush=True)


def check_sequence(window, area, region, point, reference, photos):
    import gpu
    from bl_ext.user_default.raw_photo_editor import focus_cache

    def recognizable(sample):
        # Both orientation and wavelength identify the specific photo.
        line = sample if i % 2 else sample.T
        period = 4 + 2*i
        def delta(n):
            return np.mean(abs(line[:, n:] - line[:, :-n]))
        return delta(period) < .08 and delta(period//2) > .16

    def observe():
        if bpy.context.area == area and focus_cache.active():
            draws.append(False)
            block = gpu.state.active_framebuffer_get().read_color(
                region.width//2-16, region.height//2-16, 32, 32, 4, 0, 'FLOAT')
            draws[-1] = (bpy.context.scene == target.scene and
                         recognizable(np.array(block, dtype=np.float32).reshape(32, 32, 4)[..., 0]))

    first = focus_cache._entries[photos[0].scene.session_uid]
    capacity = min(4, focus_cache._MAX_BYTES // first.pixels.nbytes)
    assert capacity >= 2
    del first
    for step, i in enumerate((1, 2, 3, 4, 3, 2, 1, 0)):
        target = photos[i]
        draws = []
        expect = target.scene.session_uid in focus_cache._entries
        assert expect == (step >= 4 and i >= 5 - capacity), (i, capacity, expect)
        probe = bpy.types.SpaceImageEditor.draw_handler_add(observe, (), 'WINDOW', 'POST_PIXEL')
        try:
            start = monotonic()
            for value in ('PRESS', 'RELEASE'):
                window.event_simulate(type='RIGHT_ARROW' if step < 4 else 'LEFT_ARROW', value=value, **point)
            while window.scene != target.scene:
                assert monotonic()-start < 10.
                yield
            frame = yield from wait_frame(area, region, target, target.name, start, full=True, focus=reference)
        finally:
            bpy.types.SpaceImageEditor.draw_handler_remove(probe, 'WINDOW')
        assert bool(draws) == expect and all(draws), (i, expect, draws)
        assert max(abs(frame[:2]-reference[:2])*frame[2:]) < 1.
        x, y = map(round, frame[:2]*(WIDTH, HEIGHT))
        pixels = area.spaces.active.image.pixels
        sample = np.array([pixels[4*(j*WIDTH+x-16):4*(j*WIDTH+x+16)][::4] for j in range(y-16, y+16)])
        assert recognizable(sample), target.name
        assert len(focus_cache._entries) == min(step + 2, capacity)
        print('SEQUENCE', target.name, 'draws', len(draws), 'resident', len(focus_cache._entries), flush=True)
    print('PASS five-photo sequence, reverse direction and eviction', flush=True)


def interrupt_export(window, red, blue, folder, select):
    """Use a real six-card render, give the UI several turns, then cancel."""
    directory = folder / 'exports'
    select(red)
    yield
    jobs.start_export(bpy.context, [red, blue], directory, fmt='JPEG')
    job = jobs._export
    deadline = monotonic() + 180.
    while 'Rendering' not in jobs.export_status():
        assert jobs.export_running() and monotonic() < deadline, (jobs.export_status(), jobs.export_details())
        yield
    start = select(blue)
    while window.scene != blue.scene:
        assert monotonic() - start < 6.
        yield
    for _ in range(3):
        yield
    assert jobs.export_running() and job.process.poll() is None
    start = monotonic()
    assert bpy.ops.blender_raw.cancel_export() == {'FINISHED'}
    returned = monotonic()
    while jobs.export_running():
        assert monotonic() - start < 15., jobs.export_status()
        yield
    assert 'cancelled' in jobs.export_status() and job.process.poll() is not None, jobs.export_status()
    assert not Path(job.worker_dir.name).exists()
    assert window.scene == blue.scene and all(p.suffix.lower() == '.jpg' for p in directory.iterdir())
    print('PASS export interrupted after navigation', jobs.export_status(),
          f'operator_ms={(returned-start)*1000:.2f}', f'cleanup_s={monotonic()-start:.3f}', flush=True)


def deferred_native(job, photo, key):
    """A full scan can start while the visible Reader still holds Fit."""
    return (getattr(job, 'deferred', None) is not None and job.key == key
            and job.owner_scene == photo.scene.session_uid and not job.draft
            and not job.cancelled and not job.retire_at and not job.switch_requested
            and job.scan is not None and tuple(job.scan.size) == (WIDTH, HEIGHT))


def navigate_during_film(window, area, region, red, blue, look, patches):
    global trace_phase
    trace_phase = 'waiting-scan'
    point = dict(x=region.x + region.width//2, y=region.y + region.height//2)
    window.event_simulate(type='MOUSEMOVE', value='NOTHING', **point)
    film = native_effects.effect_node(red.scene.compositor_effects[4])
    key = film_preview._key(film)
    deadline = monotonic() + 180.
    while True:
        yield
        job = film_preview._job
        deferred = deferred_native(job, red, key) and not job.done.exists()
        if (reader_zoom or reader_switch) and (deferred or (
                red.image and red.image.has_data and reader_size(red.image) == (WIDTH, HEIGHT))):
            print('PERF_READER_ZOOM', f'elapsed={monotonic()-look["start"]:.5f}',
                  f'busy={preview_guard.busy()}', f'running={bool(job and not job.done.exists())}', flush=True)
            break
        if (job and job.key == key and not job.draft and (deferred or reader_size(red.image) == (WIDTH, HEIGHT))
                and not job.done.exists() and (not zoom_in_flight or not preview_guard.busy())):
            break
        assert monotonic() < deadline, ('No native scan in flight', film.status)
    if region_switch:
        from unittest.mock import patch
        blue_key = film_preview._key(native_effects.effect_node(blue.scene.compositor_effects[4]))
        old_process = job.process
        kill = old_process.kill
        killed = False

        def record_kill():
            nonlocal killed
            killed = True
            return kill()

        patches.enter_context(patch.object(old_process, 'kill', record_kill))
    trace_phase = 'zoom'
    start = monotonic()
    with bpy.context.temp_override(window=window, area=area, region=region):
        assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
        assert bpy.ops.image.view_pan(offset=(118, -79)) == {'FINISHED'}
    yield
    frame = view(region)
    assert abs(frame[2]-WIDTH) < 2 and np.max(abs(frame[:2]-.5)) > .01, frame
    response = monotonic() - start
    if zoom_in_flight:
        from bl_ext.user_default.raw_photo_editor import viewport_tile
        if region_fit:
            request = job.done.with_name('region.json')
            while not request.is_file():
                assert monotonic() - start < 20 and film_preview._job is job and not job.done.exists()
                yield
            assert viewport_tile.active() and viewport_tile._detail.pending
            back = monotonic()
            with bpy.context.temp_override(window=window, area=area, region=region):
                assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
            while viewport_tile.active():
                assert monotonic() - back < 4
                yield
            assert not request.exists() and film_preview._job is job and not job.done.exists()
            print('PERF_WITHDRAW', f'fit_s={monotonic()-back:.5f}', flush=True)
            final = yield from wait_frame(area, region, red, 'return to fit', start, full=True, look=look)
            check_fit(final, region)
            frame_digests(red, area.spaces.active.image)
            return
        paints, sources = [], []
        target = tuple(frame[:2])
        probe = bpy.types.SpaceImageEditor.draw_handler_add(
            observe_detail, (start, area, paints, target, sources), 'WINDOW', 'POST_PIXEL')
        area.tag_redraw()
        try:
            while not paints:
                yield
                assert monotonic() - start < 240, (film.status, view(region), target)
                if paints or preview_guard.busy():
                    continue
                # POST_PIXEL can expose only the overlay. As in the grain pan
                # probe, measure the native Viewer separately at the actual
                # inspection point when the whole frame wins the race.
                image = area.spaces.active.image
                current = view(region)
                if (not image or image.type != 'COMPOSITING' or tuple(image.size) != (WIDTH, HEIGHT)
                        or abs(current[2]-WIDTH) >= 2 or max(abs(current[:2]-target) * (WIDTH, HEIGHT)) >= 3
                        or not ready(red, (WIDTH, HEIGHT))):
                    continue
                if trace_passive:
                    if current_token(red):
                        paints.append(monotonic() - start)
                        sources.append('viewer_ready')
                    continue
                col, row = np.rint(current[:2] * (WIDTH, HEIGHT)).astype(int)
                pos = int(4 * (row * WIDTH + col - 24))
                line = np.array(read_sample(image, pos, 192))[::4]
                contrast = float(np.mean(abs(line[2:] - line[:-2])))
                if contrast > .16:
                    paints.append(monotonic() - start)
                    sources.append('viewer_pixels')
                    print('1:1 native inspection contrast', contrast, flush=True)
            if sources[0] == 'viewer_ready':
                print('PERF_ZOOM_READY', f'ready_s={paints[0]:.5f}', flush=True)
            else:
                print('PERF_ZOOM', f'drawn_s={paints[0]:.5f}', f'source={sources[0]}', flush=True)
        finally:
            bpy.types.SpaceImageEditor.draw_handler_remove(probe, 'WINDOW')
        if measure_pan:
            # Measure the same four reversible movements as the 24 MP Mac trace.
            # The idle disk-only Reader used by that trace is macOS-specific.
            origin = monotonic()
            yield from pan_during_large_scan(window, area, region, red, look['start'],
                                             [origin], [dict(submitted=origin)])
        if force_region:
            assert sources == ['region'], ('Expected visible crop from native scan', sources)
        if region_switch:
            overlay = viewport_tile._detail
            assert overlay and overlay.drawn and overlay.region_folder and not overlay.invalidated()
            del overlay
            assert tuple(area.spaces.active.image.size) != (WIDTH, HEIGHT), 'Missed mid-overlay switch'
            print('PERF_REGION_SWITCH', f'paint_to_key_s={monotonic() - start - paints[0]:.5f}', flush=True)
        else:
            final = yield from wait_frame(area, region, red, 'zoom handoff', start, full=True, look=look)
            drift = max(abs(final[:2] - target) * (WIDTH, HEIGHT))
            assert abs(final[2] - WIDTH) < 2 and drift < 3 and not viewport_tile.active(), (final, drift)
            print('PERF_HANDOFF', f'drift_px={drift:.4f}', flush=True)
            if force_region or reader_zoom:
                if raw_dng:
                    check_raw(red, 'full')
                frame_digests(red, area.spaces.active.image)
    trace_phase = 'key'
    if trace_gaps:
        from bl_ext.user_default.raw_photo_editor import focus_cache
        old_scan = film_preview._result_image(native_effects.effect_node(blue.scene.compositor_effects[4]))
        print('PERF_RETURN', f'reader={bool(blue.image and blue.image.has_data)}',
              f'film={bool(old_scan and old_scan.has_data)}', f'fit={blue.scene.session_uid in focus_cache._fits}',
              flush=True)
        del old_scan
    switched = monotonic()
    pending = bool(job and not job.done.exists() and film_preview._job is job)
    look.clear()
    look.update(label='switch', start=switched)
    if trace_gaps:
        import json
        from unittest.mock import patch
        draw = focus_cache.draw_texture_2d
        timings = {}
        position = focus_cache._position
        show = focus_cache.show_fit

        def record_show(*a, **kw):
            value = show(*a, **kw)
            state = focus_cache._overlay
            timings['offered_s'] = monotonic() - switched
            timings['deferred'] = int(bool(state and getattr(state.request, 'activate_by', 0.)))
            return value

        def record_position(*a, **kw):
            value = position(*a, **kw)
            if value is not None and 'position_s' not in timings:
                timings['position_s'] = monotonic() - switched
                timings['composite'] = int(bpy.app.is_job_running('COMPOSITE'))
            return value

        def record_draw(*a, **kw):
            entered = monotonic()
            value = draw(*a, **kw)
            if 'cache_draw' not in look:
                assert bpy.context.scene == blue.scene and focus_cache._overlay.fit
                look['cache_draw'] = monotonic() - switched
                timings['draw_s'] = entered - switched
            return value
        patches.enter_context(patch.object(focus_cache, 'show_fit', record_show))
        patches.enter_context(patch.object(focus_cache, '_position', record_position))
        patches.enter_context(patch.object(focus_cache, 'draw_texture_2d', record_draw))
    if region_switch:
        look['blue_key'] = blue_key
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type='DOWN_ARROW', value=value, **point)
    while window.scene != blue.scene:
        assert monotonic() - switched < 6, 'Photo navigation timed out'
        yield
    elapsed = monotonic() - switched
    if region_switch:
        assert not viewport_tile.active(), 'Old crop survived the scene switch'
    print('RESPONSIVE', f'zoom_pan={response:.3f}', f'scene_switch={elapsed:.3f}',
          f'still_rendering_at_keypress={pending}', flush=True)
    yield from wait_frame(area, region, blue, 'switch in flight', switched, look=look, allow_native_fit=learn_scan)
    assert window.scene == blue.scene and look['fit'] > 0
    if trace_passive:
        global returned_frame
        trace_phase = 'returned idle'
        until = monotonic() + 1.15
        while monotonic() < until:
            yield
        viewer = area.spaces.active.image
        assert window.scene == blue.scene and not preview_guard.busy() and current_token(blue)
        assert ready(blue, (WIDTH, HEIGHT)) and viewer.type == 'COMPOSITING'
        returned_frame = blue, viewer
    if trace_gaps:
        print('PERF_RETURN_PAINT', look.get('cache_draw', 'none'), flush=True)
        if 'cache_draw' in look:
            assert 0 < timings['offered_s'] <= timings['position_s'] <= timings['draw_s'] <= look['cache_draw']
            print('PERF_RETURN_STAGES', json.dumps(timings), flush=True)
        # These can overlap. Keep all calls, including the short ones that
        # cannot appear in the list of long heartbeat intervals.
        for path in ('open_photo', '_set_dimensions', '_read_small', 'reuse_thumbnail'):
            calls = [b-a for a, b, name in trace_spans if a >= switched and name == path]
            print('PERF_RETURN_COST', path, len(calls), f'{sum(calls)*1000:.3f}', flush=True)
    if zoom_in_flight:
        assert not viewport_tile.active(), 'Old detail survived navigation'
        if region_switch:
            process, started, submitted = look['fit_request']
            bound_image, binding, bound = look['fit_binding']
            assert switched <= started <= submitted <= binding <= bound <= switched + look['fit']
            print('PERF_REGION_WORKER', f'prev_pid={old_process.pid}', f'next_pid={process.pid}',
                  f'same_process={old_process is process}', f'killed={killed}', f'cancelled={job.cancelled}',
                  f'start_s={started-switched:.5f}', f'submit_s={submitted-switched:.5f}',
                  f'bind_s={binding-switched:.5f}', f'bound_s={bound-switched:.5f}', flush=True)
            # No yield between checking the settled Fit and reading both buffers.
            # A pending native upgrade must never substitute another image here.
            viewer = area.spaces.active.image
            size = reader_size(blue.image)
            scan = film_preview._result_image(native_effects.effect_node(blue.scene.compositor_effects[4]))
            assert not preview_guard.busy() and max(size) < WIDTH and scan.session_uid == bound_image
            assert look['fit_identity'] == (size, edited_preview._signature(blue.scene), scan.session_uid, viewer.session_uid)
            print('PERF_SWITCH_SIZE', f'width={size[0]}', f'height={size[1]}', flush=True)
            frame_digests(blue, viewer, size=size, event='PERF_SWITCH_FRAME')
    else:
        print('PERF_SWITCH', f'claimed={bool(getattr(job, "retire_at", 0))}',
              f'killed={bool(job and job.cancelled)}', flush=True)
    print('PASS 1:1, pan and switch during native Film', flush=True)


def change_look(photo, area, region, look):
    # Change a stock as soon as the automatic full pass has started. The
    # reference version may hold the old frame until two scans complete.
    film = native_effects.effect_node(photo.scene.compositor_effects[4])
    key = film_preview._key(film)
    deadline = monotonic() + 90.
    while True:
        yield
        old = film_preview._job
        if (old and old.key == key and not old.draft and (reader_size(photo.image) == (WIDTH, HEIGHT)
                or (deferred_native(old, photo, key) and not old.done.exists()))
                and not preview_guard.busy()):
            break
        assert monotonic() < deadline, ('Full scan did not start', film.status)
    deferred = deferred_native(old, photo, key)
    if deferred:
        fit_size = reader_size(photo.image)
        fit_key = photo.decode_key
        previous = film_preview._result_image(film)['photo_editor_decode_cache']
        assert max(fit_size) < WIDTH and film.film != 'kodak_portra_400'
    look.clear()
    look.update(label='stock', start=monotonic())
    film.film = 'kodak_portra_400'
    assert film.film == film.preset_film == 'kodak_portra_400' and film.grain
    end = look['start'] + 300
    while monotonic() < end:
        yield
        if preview_guard.busy():
            continue
        assert film_preview.preview_status(film)[0] != 'ERROR', film.status
        viewer = area.spaces.active.image
        size = tuple(viewer.size)
        if deferred and size == fit_size and photo.decode_key == fit_key and 'fit' not in look:
            # observe_look checks the current Film signature, completed
            # composite, framing and pixels. An old, held Fit cannot count.
            scan = film_preview._result_image(film)
            if (scan and scan.get('photo_editor_decode_cache') not in (None, previous)
                    and film.film == 'kodak_portra_400' and reader_size(photo.image) == size):
                observe_look(look, region, photo, viewer, size)
        if size != (WIDTH, HEIGHT):
            continue
        observe_look(look, region, photo, viewer, (WIDTH, HEIGHT))
        if 'native' in look:
            break
    assert 'native' in look, look
    if deferred:
        # A native frame can also satisfy 'fit' in observe_look. Require
        # an earlier, independently verified frame on the original Reader.
        assert 0. < look['fit'] < look['native'], look
    if hasattr(film_preview, '_quick'):
        if film_node._software_vulkan(spektrafilm_engine.backend_info().vulkan_device):
            if not deferred:
                assert 0. < look.get('draft', 0.) < look['native'], look
        else:
            assert not old.cancelled and 'draft' not in look, look
    scan = film_preview._result_image(film)
    assert film_preview._DRAFT not in scan and scan.get('photo_editor_decode_cache')
    assert film.film == 'kodak_portra_400' and film.grain
    feedback = look['fit'] if deferred else look.get('draft', look['native'])
    print('LOOK_EDIT', 'cancelled', old.cancelled, 'feedback', round(feedback, 3),
          'final', round(look['native'], 3), flush=True)
    print('PASS changing Film while native detail is in flight', flush=True)


def compare_exports(photo):
    from hashlib import sha256
    from unittest.mock import patch
    from bl_ext.user_default.raw_photo_editor import film_reuse

    assert photo.uid in film_reuse.offers(), (photo.name, photo.image.get('photo_editor_preview_limit'))
    settings = photo.scene.render.image_settings
    settings.file_format, settings.color_mode, settings.color_depth = 'OPEN_EXR', 'RGBA', '32'
    digests = []
    with TemporaryDirectory() as tmp:
        offers = film_reuse.offers()
        for index in range(6 if reuse_edits else 2):
            if index == 2:
                # A downstream change must survive reuse. Check the updated
                # pixels against a fresh scan with the same manual endpoints.
                levels = native_effects.effect_node(photo.scene.compositor_effects[5])
                levels.auto_level = False
                levels_node.apply_points(levels, .1, .8)
                yield
            if index == 4:
                # Hold a real scan and deliberately offer the original receipt
                # even though the current operator would normally invalidate it.
                effects = photo.scene.compositor_effects
                native_effects.effect_node(effects[4]).live_preview = False
                native_effects.set_input_value(effects[1], 'Exposure', 1./3.)
                yield
            reuse = index in (0, 2)
            folder = Path(tmp) / str(index)
            start = monotonic()
            with patch.object(film_reuse, 'offers', return_value=offers if index % 2 == 0 else {}):
                jobs.start_export(bpy.context, [photo], folder)
            job = jobs._export
            while jobs.export_running():
                assert monotonic() - start < 270., jobs.export_status()
                yield
            elapsed = monotonic() - start
            assert len(job.results) == 1 and job.results[0].get('ok'), (job.results, jobs.export_details())
            assert job.results[0].get('film_reused', False) == reuse, (job.results, film_reuse.offers())
            with closing(oiio.ImageInput.open(job.results[0]['path'])) as reader:
                spec = reader.spec()
                assert spec.format == oiio.FLOAT and tuple(spec.channelnames) == ('R', 'G', 'B', 'A')
                pixels = reader.read_image(format=oiio.FLOAT)
            assert pixels.shape == (HEIGHT, WIDTH, 4) and np.ptp(pixels[..., 0]) > .1
            digests.append(sha256(pixels).hexdigest())
            del pixels
            print('SCAN_EXPORT', photo.name, reuse, round(elapsed, 4), digests[-1], flush=True)
    assert digests[0] == digests[1], digests
    if reuse_edits:
        assert digests[2] == digests[3] and digests[0] != digests[2], digests
        assert digests[4] == digests[5] and digests[2] != digests[4], digests
        print('PASS Levels reapplied and held scan rejected after EV change, references exact', flush=True)
    print('PASS full-resolution Film reuse matches fresh RGBA export', flush=True)


def compare_film_scope(scene):
    from unittest.mock import patch
    from bl_ext.user_default.raw_photo_editor import film_scope
    node = native_effects.effect_node(scene.compositor_effects[5])
    film = native_effects.effect_node(scene.compositor_effects[4])
    image = film_preview._result_image(film)
    measured = film_scope.lookup(image)
    assert measured is not None, (image, list(film_scope._recent))
    start = monotonic()
    actual = levels_node.capture(scene, node)
    cached = monotonic() - start
    assert actual is measured
    with patch.object(film_scope, 'lookup', return_value=None):
        start = monotonic()
        reference = levels_node.capture(scene, node)
        elapsed = monotonic() - start
    assert (actual.low, actual.high, actual.count) == (reference.low, reference.high, reference.count)
    assert actual.rgb.tobytes() == reference.rgb.tobytes()
    print('SCOPE', tuple(image.size), 'readback_s', round(elapsed, 6), 'lookup_s', round(cached, 6),
          'payload_bytes', actual.rgb.nbytes, flush=True)


def toggle_during_large_scan(window, area, region, photo, start, tiles, scans):
    """Wait for native-claim to distinguish an active device call from a queued request."""
    from bl_ext.user_default.raw_photo_editor import viewport_tile

    def toggle():
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}

    while monotonic() - start < 120:
        job = film_preview._job
        if (tiles and scans and job and id(job) == scans[0]['job'] and job.deferred
                and (job.done.parent / 'native-claim').exists() and not job.done.exists()):
            break
        yield
    else:
        raise AssertionError('No live scan at the first visible detail')
    original = viewport_tile._detail
    assert original and original.drawn and original.prebind and job.deferred.painted
    assert abs(view(region)[2] - WIDTH) < 2
    away = monotonic()
    toggle()
    while view(region)[2] > region.width * 1.05 or monotonic() - away < .35:
        assert monotonic() - away < 5., 'Expected a fitted view'
        yield
    check_fit(view(region), region)
    assert photo.scene == window.scene and not job.done.exists()
    held = viewport_tile._detail is original and original.unconfirmed
    returned = monotonic()
    toggle()
    invoked = monotonic()
    while abs(view(region)[2] - WIDTH) >= 2.:
        assert monotonic() - returned < 5., 'Expected 1:1 after fitting'
        yield
    return (away, returned, invoked, monotonic(), held, id(original))


def pan_during_large_scan(window, area, region, photo, start, tiles, scans):
    """Separate timer lateness, operator time and the first matching drawn movement."""
    deadline = start + 240
    while not tiles or not scans:
        assert monotonic() < deadline, 'Expected a visible tile and a full Film scan'
        yield
    scan = scans[0]
    origin = view(region)
    assert abs(origin[2] - WIDTH) < 2., origin
    movement = []
    fired = None

    def painted():
        if (fired is None or movement or bpy.context.window != window or bpy.context.area != area
                or bpy.context.region != region or bpy.context.scene != photo.scene):
            return
        frame = view(region)
        shift = float((frame[0] - previous[0]) * WIDTH)
        if abs(frame[2] - WIDTH) < 2 and abs(shift) >= 4:
            movement.append((monotonic(), shift))

    handle = bpy.types.SpaceImageEditor.draw_handler_add(painted, (), 'WINDOW', 'POST_PIXEL')
    try:
        # Compare one cache hit pair and one movement beyond the 48 px
        # feather. Identical events on both builds, no texture readback.
        for step, offset in enumerate((12, -12, 128, -128)):
            due = max(tiles[0], scan['submitted']) + .35 + step * .55
            while monotonic() < due:
                yield
            previous = view(region)
            movement.clear()
            with bpy.context.temp_override(window=window, area=area, region=region):
                busy = bpy.app.is_job_running('COMPOSITE')
                fired = monotonic()
                active = 'ready' not in scan
                if measure_pan:
                    running = film_preview._job
                    active = bool(running and not running.done.exists())
                assert bpy.ops.image.view_pan(offset=(offset, 0)) == {'FINISHED'}
                returned = monotonic()
            while not movement:
                assert monotonic() - fired < 30., ('Pan not drawn', step, previous, view(region))
                yield
            draw, dx = movement[0]
            print('PERF_LARGE_PAN', f'step={step}', f'busy={int(busy)}', f'active={int(active)}',
                  f'due_s={due-start:.6f}', f'sent_s={fired-start:.6f}', f'draw_s={draw-start:.6f}',
                  f'operator_ms={(returned-fired)*1000:.3f}', f'input_ms={(draw-fired)*1000:.3f}',
                  f'total_ms={(draw-due)*1000:.3f}', f'dx={dx:.3f}', flush=True)
            fired = None
            yield
        assert max(abs(view(region)[:2] - origin[:2]) * (WIDTH, HEIGHT)) < 3., (origin, view(region))
    finally:
        bpy.types.SpaceImageEditor.draw_handler_remove(handle, 'WINDOW')


def report_return_latency(request, invoked, painted, scan, frames):
    """Separate the Z operator, Python timers and visible redraws without adding a GPU fence."""
    from bisect import bisect_left

    def ms(t, origin):
        return round((t - origin) * 1000, 3) if t is not None else -1.

    def next_beat(origin):
        idx = bisect_left(beats, origin)
        return ms(beats[idx], origin) if idx < len(beats) else -1.

    def first_view(origin):
        return next(((ms(t, origin), resident) for t, resident in frames if t >= origin), (-1., -1))

    ready = scan['ready']
    pre, _ = first_view(request)
    after, resident = first_view(ready)
    poll = next((b for a, b, k in trace_spans if k == '_poll_job' and a <= scan['finished'] <= b), None)
    print('PERF_LARGE_REDRAW', f'operator_ms={ms(invoked, request)}', f'pre_ms={pre}',
          f'paint_ms={ms(painted, request)}', f'timer_ms={next_beat(request)}',
          f'ready_poll_ms={ms(poll, ready)}', f'ready_pre_ms={after}', f'ready_resident={resident}',
          f'ready_timer_ms={next_beat(ready)}', flush=True)


def delay_first_tile(patches, viewport_tile):
    """Simulate late collection without changing the worker or the paint deadline."""
    from unittest.mock import patch
    load = viewport_tile.load
    started = None
    stats = dict(held=0, ready=0, last_s=-1., release_s=-1.)

    def check():
        nonlocal started
        detail = viewport_tile._detail
        if detail and started is None and detail.staged and detail.pending and not detail.first_paint:
            started = detail.started
        if detail and detail.started == started and stats['release_s'] < 0:
            elapsed = monotonic() - started
            if detail.staged and detail.pending and not detail.first_paint and elapsed < 2.65:
                stats['held'] += 1
                stats['ready'] += int(detail.pending.path.is_file())
                stats['last_s'] = elapsed
                return
            # A build may hand off to the ordinary Reader at 2.5 s. Stop
            # delaying the moment it drops staged, even before 2.65 s.
            stats['release_s'] = elapsed
        return load()

    patches.enter_context(patch.object(viewport_tile, 'load', check))
    return stats


def report_large_handoff(start, first_tile, binds, scans, viewer):
    """Use only existing callbacks. Missing timestamps are -1, never a fake zero."""
    from bisect import bisect_left

    def elapsed(t):
        return f'{t-start:.6f}' if t is not None else '-1'

    # A retry must be visible in the counts. Pair the final request with
    # its own completion, even when an earlier deferred scan was discarded.
    scan = scans[-1] if scans else {}
    tile = first_tile[0] if first_tile else None
    binding, bound = binds[0] if binds else (None, None)
    submitted, ready = scan.get('submitted'), scan.get('ready')
    first = bisect_left(beats, tile) if tile is not None else len(beats)
    last = bisect_left(beats, ready) if ready is not None else first
    active = max(first, bisect_left(beats, submitted)) if submitted is not None else last
    samples = trace_states[first:last]
    during_scan = trace_states[active:last]
    if large_pan and ready is not None:
        # Compare publication time with the first opportunity to run a
        # timer and the next viewport paint, including native Blender work.
        def delay(stamps):
            i = bisect_left(stamps, ready)
            return (stamps[i] - ready) * 1000. if i < len(stamps) else -1.

        print('PERF_LARGE_RESUME', f'timer_ms={delay(beats):.3f}',
              f'paint_ms={delay(scan.get("paints", ())):.3f}', flush=True)
    print('PERF_LARGE_HANDOFF', f'binds={len(binds)}', f'submits={len(scans)}',
          f'deferred={scan.get("deferred", -1)}', f'tile_s={elapsed(tile)}',
          f'reader_bind_s={elapsed(binding)}', f'reader_bound_s={elapsed(bound)}',
          f'film_submit_s={elapsed(scan.get("submit"))}', f'film_submitted_s={elapsed(submitted)}',
          f'film_ready_s={elapsed(ready)}', f'film_finished_s={elapsed(scan.get("finished"))}',
          f'viewer_s={elapsed(viewer)}', f'samples={len(samples)}', f'busy={sum(b for _, b in samples)}',
          f'scan_samples={len(during_scan)}', f'scan_busy={sum(b for _, b in during_scan)}', flush=True)


def check_automatic(window, area, region, red, blue, select):
    """Check the native Viewer and every full Reader launch, including revisits."""
    from unittest.mock import patch
    from bl_ext.user_default.raw_photo_editor import adaptive_preview as engine

    space = area.spaces.active
    space.show_region_ui = space.show_region_toolbar = False
    while any(r.type in {'UI', 'TOOLS'} and r.width > 2 and r.height > 2 for r in area.regions):
        yield
    yield
    native = {p.uid: catalog.request(p, 'preview', preview_limit=0)['key'] for p in (red, blue)}
    launches = []
    launch, poll = jobs._start, engine._poll
    hold = takeover or auto_switch
    look = {} if auto_look else None

    services, decisions = [], []
    cold_starts, region_draws, finished_scans = [], [], []
    changes, stale_draws = [], []
    large_binds, large_scans = [], []
    reader_states = {}

    def trace_worker_pipelines(patches):
        # Distinguish the time spent binding a Reader from the time until
        # Film dispatch. Capture the end of the call before logging.
        apply, refine = catalog.apply_image, engine._refine
        receive = film_preview.film_scope.receive

        def apply_reader(photo, req, **kw):
            start = monotonic()
            result = apply(photo, req, **kw)
            end = monotonic()
            if photo.uid in native and req['key'] == native[photo.uid]:
                if native_large and photo.uid == red.uid:
                    large_binds.append((start, end))
                    if large_guard:
                        reader_states['bound'] = int(photo.image.has_data)
                print('PERF_BIND', look['label'], f'start={start-look["start"]:.6f}',
                      f'end={end-look["start"]:.6f}', flush=True)
            return result

        def refine_photo(photo, limit, *args, **kw):
            global intermediate
            start = monotonic()
            before = photo.decode_key
            previous = film_preview._job
            result = refine(photo, limit, *args, **kw)
            end = monotonic()
            job = film_preview._job
            if not limit and before != photo.decode_key and photo.decode_key == native.get(photo.uid):
                launched = bool(job and job.scan and job.owner_scene == photo.scene.session_uid)
                print('PERF_REFINE', look['label'], f'start={start-look["start"]:.6f}',
                      f'end={end-look["start"]:.6f}', f'launched={launched}', flush=True)
            elif (not limit and before == photo.decode_key and previous is not job
                  and getattr(job, 'deferred', None) is not None):
                film = native_effects.effect_node(photo.scene.compositor_effects[4])
                assert deferred_native(job, photo, film_preview._key(film)) and before != native[photo.uid]
                print('PERF_DEFER', look['label'], f'start={start-look["start"]:.6f}',
                      f'end={end-look["start"]:.6f}', flush=True)
            else:
                return result
            if (six_stages or reader_zoom) and not omit_film and look['label'] == 'first' and intermediate is None:
                intermediate = []
            return result

        def receive_scope(*args, **kw):
            start = monotonic()
            result = receive(*args, **kw)
            print('PERF_SCOPE', look['label'], f'ms={(monotonic()-start)*1000:.4f}', flush=True)
            return result

        patches.enter_context(patch.object(catalog, 'apply_image', apply_reader))
        patches.enter_context(patch.object(engine, '_refine', refine_photo))
        patches.enter_context(patch.object(film_preview.film_scope, 'receive', receive_scope))
        import json
        publish, complete = film_preview.film_session.publish, film_preview._complete

        def measure(path, request):
            if path.name == 'region.json' and reader_zoom:
                print('PERF_REGION_OFFER', look['label'], f'busy={preview_guard.busy()}', flush=True)
            if path.name == 'next.json':
                request = dict(request, measure=True)
            return publish(path, request)

        def result(job, active):
            if job.interactive and not job.cancelled and job.done.is_file():
                if large_scans and large_scans[-1]['job'] == id(job):
                    # Host observation of done.json, before validation and
                    # any deferred Reader bind. This is not GPU end time.
                    large_scans[-1]['ready'] = monotonic()
                record = json.loads(job.done.read_text(encoding='utf-8'))
                if learn_scan and job.scan and look['label'] == 'seed':
                    services.append(record['scan_seconds'])
                if 'timings' in record:
                    if region_fit and tuple(record['size']) == (WIDTH, HEIGHT):
                        finished_scans.append('region_pixels' in record['timings'])
                    label = 'retiring' if 'blue_key' in look and job.key != look['blue_key'] else look['label']
                    print('PERF_PASS', label, 'draft' if job.draft else 'scan',
                          json.dumps(dict(size=record['size'], created=record['created'], reused=record['reused'], **record['timings'])), flush=True)
            return complete(job, active)

        patches.enter_context(patch.object(film_preview.film_session, 'publish', measure))
        patches.enter_context(patch.object(film_preview, '_complete', result))

        if zoom_in_flight:
            from bl_ext.user_default.raw_photo_editor import viewport_tile
            if force_region:
                from bl_ext.user_default.raw_photo_editor import film_timing
                window_estimate = film_timing.Scan.window
                draw_texture = viewport_tile.draw_texture_2d

                def conservative(scan, now, pixels):
                    remaining, budget = window_estimate(scan, now, pixels)
                    return remaining, max(remaining + 1., budget)

                if region_controls:
                    def change_controls():
                        current = viewport_tile._detail
                        if changes:
                            if not current or monotonic() - changes[0] > 1.5:
                                return None
                            area.tag_redraw()
                            return .032
                        if not (current and current.region_bound and current.drawn and preview_guard.busy()):
                            return .016
                        assert window.scene == red.scene
                        levels = red.scene.compositor_effects[-1]
                        assert levels.enable_for_preview
                        levels.enable_for_preview = False
                        changes.append(monotonic())
                        area.tag_redraw()
                        return .032

                    def remove_monitor():
                        if bpy.app.timers.is_registered(change_controls):
                            bpy.app.timers.unregister(change_controls)

                    bpy.app.timers.register(change_controls, first_interval=.1)
                    patches.callback(remove_monitor)

                def trace_draw(*args, **kwargs):
                    # A draw callback exception is not propagated to this test's timer.
                    current = viewport_tile._detail
                    if current and current.region_folder:
                        if changes:
                            stale_draws.append(monotonic() - changes[0])
                        region_draws.append((current.view.key[0], bpy.context.scene.session_uid))
                    return draw_texture(*args, **kwargs)

                patches.enter_context(patch.object(film_timing.Scan, 'window', conservative))
                patches.enter_context(patch.object(viewport_tile, 'draw_texture_2d', trace_draw))
            if hasattr(viewport_tile, '_start_cold'):
                start_cold = viewport_tile._start_cold

                def timed_cold(detail, plan, job, now, **kwargs):
                    launched = start_cold(detail, plan, job, now, **kwargs)
                    if kwargs.get('initial') and job and job.scan:
                        x, y, right, top = plan['padded']
                        remaining, budget = job.scan.window(now, (right-x) * (top-y))
                        if learn_scan:
                            decisions.append((now - job.scan.started, remaining))
                        print('PERF_PRIORITY', f'remaining_s={remaining:.4f}', f'budget_s={budget:.4f}',
                              f'launched={launched}', flush=True)
                    return launched

                patches.enter_context(patch.object(viewport_tile, '_start_cold', timed_cold))

    def instrument(name, node_index):
        original = getattr(film_preview, name)

        def timed(*args, **kwargs):
            global intermediate
            samples = None
            if (name == '_finish' and intermediate is not None and not args[0].draft
                    and args[node_index].bl_idname == film_node.FILM_TYPE and red.decode_key == native[red.uid]):
                samples, intermediate = intermediate, None
            started = monotonic()
            result = original(*args, **kwargs)
            finished = monotonic()
            if samples is not None:
                print('PERF_INTERMEDIATE', f'samples={len(samples)}', f'busy={sum(samples)}', flush=True)
            if args[node_index].bl_idname == film_node.FILM_TYPE:
                label = look['label']
                if native_large and name == '_start' and result and not result.draft:
                    # A deferred request leaves the scene at Fit resolution
                    # until publication. Use the actual request dimensions.
                    pending = kwargs.get('deferred') or getattr(result, 'deferred', None)
                    size = pending.size if pending else getattr(getattr(result, 'scan', None), 'size', None)
                    if size is None:
                        render = args[1].render
                        size = render.resolution_x, render.resolution_y
                    if tuple(size) == (WIDTH, HEIGHT):
                        large_scans.append(dict(job=id(result), submit=started, submitted=finished,
                                                deferred=int(pending is not None)))
                elif name == '_finish' and large_scans and large_scans[-1]['job'] == id(args[0]):
                    large_scans[-1]['finished'] = finished
                    if large_guard and red.decode_key == native[red.uid]:
                        reader_states['film'] = int(red.image.has_data)
                if 'blue_key' in look:
                    # The superseded scan can finish after the keypress.
                    if film_preview._key(args[node_index]) != look['blue_key']:
                        label = 'retiring'
                    elif 'fit_binding' not in look:
                        if name == '_start' and result and not result.draft:
                            look['fit_request'] = (result.process, started, finished)
                        elif name == '_bind_result':
                            look['fit_binding'] = (result.session_uid, started, finished)
                # _finish includes _bind_result. These intervals are nested.
                print('PERF_FILM', label, name, 'draft' if kwargs.get('draft') else 'scan',
                      f'start={started-look["start"]:.4f}', f'end={finished-look["start"]:.4f}',
                      f'duration={finished-started:.4f}', flush=True)
            return result

        return patch.object(film_preview, name, timed)

    def start_job(req, *args, **kwargs):
        if req.get('mode') == 'preview' and req['key'] in native.values():
            launches.append(req['key'])
            if auto_look:
                elapsed = monotonic() - look['start']
                print('PERF_READER', look['label'], 'decode', round(elapsed, 4), flush=True)
                if req.get('idle_jpeg_pixels'):
                    look['disk_started'] = elapsed
                    print('PERF_LARGE_DISK', f'pixels={req["idle_jpeg_pixels"]}', f'elapsed={elapsed:.6f}', flush=True)
                elif look['label'] == 'first' and req.get('idle_original'):
                    print('PERF_OVERLAP', f'elapsed={elapsed:.4f}', flush=True)
                if req.get('reader_budget'):
                    print('PERF_READER_BUDGET', look['label'], req['reader_budget'], flush=True)
        if req.get('mode') == 'film_session' and (kwargs.get('blender') or req.get('direct_only')):
            print('PERF_SESSION', 'direct' if req.get('direct_only') else 'blender',
                  f"elapsed={monotonic()-look['start']:.5f}" if look and 'start' in look else 'untracked', flush=True)
        elif zoom_in_flight and req.get('mode') == 'film_session' and not kwargs.get('blender'):
            cold_starts.append(look['label'])
            print('PERF_COLD_PROCESS', look['label'], flush=True)
        return launch(req, *args, **kwargs)

    def waiting():
        work = engine._worker
        return work and work.uid == red.uid and work.destination.stem == native[red.uid] and not work.cancelled

    def poll_job(now):
        if hold and waiting():
            return False
        work = engine._worker
        before = getattr(film_preview, '_exchange_bytes', 0)
        finished = poll(now)
        if (finished and large_guard and 'disk_started' in look and engine._fresh
                and engine._fresh == (work.intent, work.destination)):
            print('PERF_LARGE_DISK_READY', f'elapsed={monotonic()-look["start"]:.6f}', flush=True)
        if finished and getattr(work, 'reader_budget', 0):
            count = film_preview._exchange_bytes - before
            if count:
                assert not work.cancelled and 0 < count <= work.reader_budget
                print('PERF_READER_PLAIN', look['label'] if auto_look else 'untracked', count, flush=True)
        return finished

    def settled_fit(photo, start, label, initial, *, refitted=False):
        frame = yield from wait_frame(area, region, photo, label, start, full=True, look=look)
        if auto_look:
            assert 0 < look['fit'] <= look['native'], look
        check_fit(frame, region)
        # A fresh Blender view_all on a cached native image uses different
        # fit margins than on a proxy. An in-place upgrade must stay still.
        np.testing.assert_allclose(frame[2:], initial[2:], rtol=.02 if refitted else .002)
        assert max(abs(frame[:2]-initial[:2])*frame[2:]) < 1., (initial, frame)
        # Stay untouched beyond the normal 1.8 s zoom-out delay. A hidden
        # downshift followed by another full bind must fail this test.
        deadline = monotonic() + 2.6
        while monotonic() < deadline:
            assert photo.decode_key == native[photo.uid] and not engine.bound_limit(photo)
            assert reader_size(photo.image) == (WIDTH, HEIGHT)
            if not passive_six:
                assert tuple(space.image.size) == (WIDTH, HEIGHT)
            assert window.scene == photo.scene and not jobs.developing(photo.uid)
            np.testing.assert_allclose(view(region), frame, atol=.001)
            yield
        assert ready(photo, (WIDTH, HEIGHT))
        print('AUTO_FULL', label, 'native Fit retained', photo.name, flush=True)

    with patch.object(jobs, '_start', start_job), patch.object(engine, '_poll', poll_job), ExitStack() as patches:
        if auto_look:
            assert not bpy.context.window_manager.blender_raw_keep_focus
            look.update(label='first', start=monotonic())
            if trace_gaps:
                trace_preview(patches, area, region, red, native[red.uid], reader_states)
            trace_worker_pipelines(patches)
            if serial_reader:
                print('PERF_SERIAL_READER', flush=True)
                if hasattr(film_preview, 'start_native_fit'):
                    patches.enter_context(patch.object(film_preview, 'start_native_fit', lambda *_: None))
                if hasattr(film_preview, 'defer_native_fit'):
                    patches.enter_context(patch.object(film_preview, 'defer_native_fit', lambda *a, **kw: False))
            for name, index in (('_start', 2), ('_finish', 1), ('_bind_result', 0)):
                patches.enter_context(instrument(name, index))
            bpy.app.timers.register(heartbeat, first_interval=.02)
        if learn_scan:
            look.update(label='seed', start=select(blue))
            yield from wait_frame(area, region, blue, 'training scan', look['start'], full=True, look=look)
            assert len(services) == 1 and services[0] > 0 and 'native' in look, (services, look)
            print('PERF_TRAINING', services[0], flush=True)
            look.clear()
            look.update(label='first', start=monotonic())
        if large_guard:
            from shutil import disk_usage
            from bl_ext.user_default.raw_photo_editor import viewer_resolution
            check_space = viewer_resolution._enough_space
            memory = viewer_resolution.focus_memory
            system_free = memory.available
            if large_reserve:
                patches.enter_context(patch.object(memory, 'available', lambda: min(system_free(), 3 << 30)))
            available = memory.available

            def trace_space(size, edge):
                readings = []

                def record_memory():
                    readings.append(available())
                    return readings[-1]

                with patch.object(memory, 'available', record_memory):
                    decision = check_space(size, edge)
                print('PERF_LARGE_GUARD', f'available={readings[-1]}', f'capped={int(large_reserve)}',
                      f'free={disk_usage(catalog.cache_dir()).free}', f'allowed={int(decision)}',
                      f'elapsed={monotonic()-start:.6f}', flush=True)
                return decision

            patches.enter_context(patch.object(viewer_resolution, '_enough_space', trace_space))
        start = select(red)
        if auto_look:
            look['start'] = start
        initial = yield from wait_frame(area, region, red, 'first fit', start, look=look)
        check_fit(initial, region)
        if auto_look:
            assert 'fit' in look and 'native' not in look, look
        if raw_dng:
            check_raw(red, 'fit')
        if during_film:
            yield from navigate_during_film(window, area, region, red, blue, look, patches)
            if force_region:
                if region_controls:
                    assert changes and not red.scene.compositor_effects[-1].enable_for_preview, 'No live edit'
                    assert not stale_draws, stale_draws
                    print('PERF_CONTROL', f'live_edits={len(changes)}', f'stale_draws={len(stale_draws)}', flush=True)
                assert not cold_starts, cold_starts
                if region_fit:
                    assert not region_draws and finished_scans == [False], (region_draws, finished_scans)
                    print('PASS cancelled crop, original scan finished once without region output', flush=True)
                    return
                assert set(region_draws) == {(red.scene.session_uid, red.scene.session_uid)}, region_draws
                print('PASS native scan crop without a second renderer', len(region_draws), 'draws', flush=True)
            if learn_scan:
                assert len(decisions) == 1, decisions
                elapsed, remaining = decisions[0]
                assert remaining == max(0., services[0] - elapsed), (services, decisions)
                print('PASS previous full scan determined second zoom budget', services, decisions, flush=True)
            return
        if edit_look:
            yield from change_look(red, area, region, look)
            assert launches == [native[red.uid]], launches
            return
        if large_guard:
            deadline = monotonic() + 15.
            # A disk-only read never authorizes binding. Keep waiting for
            # actual demand, even if the exact EXR is already on disk.
            def promoting():
                return bool(launches and ('disk_started' not in look or not engine.bound_limit(red)))

            while not promoting() and monotonic() < deadline:
                if during_read and 'disk_started' in look:
                    break
                if early_control and monotonic() - start - look['fit'] >= 1.:
                    break
                yield
            if during_read:
                assert waiting() and 'disk_started' in look, (launches, look)
            if early_control:
                assert not launches, launches
            automatic_full = promoting()
            print('PERF_LARGE_AUTOMATIC', int(automatic_full), flush=True)
            if large_late:
                assert not automatic_full, 'Expected a deliberate zoom after the 15 s dwell'
        if hold:
            deadline = monotonic() + 90.
            while not waiting():
                assert monotonic() < deadline, ('No automatic full Reader', launches, red.decode_key)
                yield
            assert engine.bound_limit(red)
            if auto_switch:
                old = engine._worker
                original_key = red.decode_key
                start = select(blue)
                hold = False
                assert old.cancelled
                yield from settled_fit(blue, start, 'switch while refining', initial, refitted=True)
                assert red.decode_key == original_key and not old.destination.exists()
                assert launches == [native[red.uid], native[blue.uid]], launches
                yield from settled_fit(red, select(red), 'return after cancellation', initial, refitted=True)
                assert launches == [native[red.uid], native[blue.uid], native[red.uid]], launches
                print('PASS cancelled automatic read discarded before returning to original', flush=True)
                return
        elif large_zoom or (large_guard and not automatic_full):
            look['large_zoom'] = True
            from shutil import disk_usage
            from bl_ext.user_default.raw_photo_editor import focus_memory, viewer_resolution, viewport_tile
            first_tile = []
            roundtrip_paints = []
            draw = viewport_tile.draw_texture_2d

            def record_zoom_tile(*a, **kw):
                result = draw(*a, **kw)
                if bpy.context.area == area and bpy.context.region == region and bpy.context.scene == red.scene:
                    if not first_tile:
                        first_tile.append(monotonic())
                    if large_roundtrip:
                        roundtrip_paints.append((monotonic(), id(viewport_tile._detail)))
                return result

            patches.enter_context(patch.object(viewport_tile, 'draw_texture_2d', record_zoom_tile))
            if large_late:
                late = delay_first_tile(patches, viewport_tile)
            print('PERF_LARGE_REQUEST', f'available={focus_memory.available()}',
                  f'free={disk_usage(catalog.cache_dir()).free}',
                  f'idle_space={int(viewer_resolution._enough_space(reader_size(red.image), WIDTH))}',
                  f'elapsed={monotonic()-start:.6f}', flush=True)
            with bpy.context.temp_override(window=window, area=area, region=region):
                assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
            if during_read:
                assert waiting(), 'Zoom cancelled a matching native read'
            if large_roundtrip:
                trip = yield from toggle_during_large_scan(window, area, region, red, start, first_tile, large_scans)
            if large_pan:
                def track_area_paint():
                    if (large_scans and bpy.context.window == window and bpy.context.area == area
                            and bpy.context.region == region and bpy.context.scene == red.scene):
                        large_scans[-1].setdefault('paints', []).append(monotonic())

                handle = bpy.types.SpaceImageEditor.draw_handler_add(track_area_paint, (), 'WINDOW', 'POST_PIXEL')
                patches.callback(bpy.types.SpaceImageEditor.draw_handler_remove, handle, 'WINDOW')
                yield from pan_during_large_scan(window, area, region, red, start, first_tile, large_scans)
            after = yield from wait_frame(area, region, red, 'large actual pixels', start, full=True, look=look)
            if early_control or during_read:
                assert launches == [native[red.uid]], launches
            if first_tile:
                print('PERF_LARGE_TILE', f'elapsed={first_tile[0]-start:.6f}', flush=True)
            if large_late:
                print('PERF_LARGE_LATE', f'held={late["held"]}', f'ready={late["ready"]}',
                      f'last_s={late["last_s"]:.6f}', f'release_s={late["release_s"]:.6f}', flush=True)
            if large_roundtrip:
                away, returned, invoked, restored, held, detail_id = trip
                paint = next((t for t, uid in roundtrip_paints if t > returned and uid == detail_id), None)
                if trace_boundaries:
                    report_return_latency(returned, invoked, paint, large_scans[-1], reader_states['frames'])
                print('PERF_LARGE_RETURN', f'fit_s={away-start:.6f}', f'request_s={returned-start:.6f}',
                      f'zoom_s={restored-start:.6f}', f'held={int(held)}',
                      f'tile_s={paint-start if paint is not None else -1:.6f}',
                      f'first_submit_s={large_scans[0]["submit"]-start:.6f}', flush=True)
            report_large_handoff(start, first_tile, large_binds, large_scans, look.get('native_draw'))
            assert abs(after[2] - WIDTH) < 2 and max(abs(after[:2]-initial[:2])*after[2:]) < 3., (initial, after)
            assert 0 < look['fit'] < look['native'] and red.decode_key == native[red.uid]
        else:
            yield from settled_fit(red, start, 'first automatic', initial)
        assert launches == [native[red.uid]], launches
        if six_stages:
            if trace_passive:
                global returned_frame
                assert current_token(red) and ready(red, (WIDTH, HEIGHT))
                assert space.image.type == 'COMPOSITING' and matching_draw(red, space.image, region, start)
                if large_guard:
                    assert red.decode_key == native[red.uid]
                    reader_states['pre'], reader_states['post'] = look['reader_draw']
                    reader_states['after'] = int(red.image.has_data)
                    fields = ('cached', 'bound', 'film', 'pre', 'post', 'after')
                    print('PERF_LARGE_READER', *(f'{k}={reader_states.get(k, -1)}' for k in fields), flush=True)
                returned_frame = red, space.image
                print('PASS six-card Fit to native readiness without pixel readback', flush=True)
                return
            if not omit_film and hasattr(film_preview, 'film_scope'):
                compare_film_scope(red.scene)
            if reuse_export:
                yield from compare_exports(red)
            if raw_dng:
                check_raw(red, 'full')
            mode = 'omit-film' if omit_film else 'omit-grain' if omit_grain else 'all'
            print('STAGE_RESULT', mode, red.name, f'fit={look["fit"]:.3f}', f'native={look["native"]:.3f}',
                  flush=True)
            if not reuse_export and not omit_film:
                frame_digests(red, space.image)
            print('PASS six-card Fit and native resolution', mode, flush=True)
            return
        start = monotonic()
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
            assert bpy.ops.image.view_pan(offset=(118, -79)) == {'FINISHED'}
        yield
        before = view(region)
        assert abs(before[2] - WIDTH) < 2 and np.max(abs(before[:2] - .5)) > .01, before
        hold = False
        after = yield from wait_frame(area, region, red, 'automatic 1:1', start, full=True)
        assert abs(after[2] - WIDTH) < 2 and max(abs(after[:2]-before[:2])*after[2:]) < 3., (before, after)
        assert red.decode_key == native[red.uid] and launches == [native[red.uid]], launches
        if raw_dng:
            check_raw(red, 'full')
        if takeover:
            print('PASS automatic full Reader takeover at 1:1, one decode and stable focus', flush=True)
            return
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
        yield
        check_fit(view(region), region)
        point = dict(x=region.x + region.width//2, y=region.y + region.height//2)
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', **point)
        yield
        frames = [p.scene.frame_current for p in (red, blue)]
        steps = (('DOWN_ARROW', blue), ('UP_ARROW', red))
        for i, (key, target) in enumerate(steps * (2 if auto_look else 1)):
            start = monotonic()
            if auto_look:
                look.clear()
                look.update(label=('fresh' if i == 0 else 'warm') + str(i+1), start=start)
            for value in ('PRESS', 'RELEASE'):
                window.event_simulate(type=key, value=value, **point)
            while window.scene != target.scene:
                assert monotonic() - start < 10, ('Navigation failed', key)
                yield
            assert frames == [p.scene.frame_current for p in (red, blue)]
            yield from settled_fit(target, start, key, initial, refitted=True)
            assert launches == [native[red.uid], native[blue.uid]], launches
    print('PASS full-resolution Fit, 1:1 and Down/Up with a single full decode per photo', flush=True)


def check(folder):
    assert not bpy.app.background
    if camera_source:
        from bl_ext.user_default.raw_photo_editor import viewer_resolution
        from shutil import disk_usage
        # A camera run writes a full Reader and Film cache in addition to the
        # working copy. Detect insufficient space before starting the clock.
        margin = camera_source.stat().st_size + WIDTH * HEIGHT * 32
        assert disk_usage(folder).free > margin + (1 << 30) + WIDTH * HEIGHT * 48, (
            'Free space for the temporary camera copy, decoded planes and idle refinement')
        assert viewer_resolution._enough_space(camera_size, max(camera_size)), (
            'Insufficient memory or cache space for automatic full-size refinement')
    bpy.context.preferences.view.show_splash = False
    window = bpy.context.window_manager.windows[0]
    window.event_simulate(type='ESC', value='PRESS')
    window.event_simulate(type='ESC', value='RELEASE')
    yield
    assert bpy.ops.wm.read_homefile(filepath=str(gallery._WORKSPACE_TEMPLATE),
                                    app_template='', load_ui=True, use_empty=True) == {'FINISHED'}
    yield
    window = bpy.context.window_manager.windows[0]
    deadline = monotonic() + 240
    while not window.workspace.get('blender_raw_workspace') or gallery._timers:
        assert monotonic() < deadline, 'Workspace did not open'
        yield
    left = next(a for a in window.screen.areas if a.ui_type == gallery.GALLERY_TYPE)
    area = next(a for a in window.screen.areas if a.type == 'IMAGE_EDITOR')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    gallery_region = next(r for r in left.regions if r.type == 'WINDOW')
    names = ('0red.jpg', '1blue.jpg', '2red.jpg', '3blue.jpg', '4red.jpg') if sequence else (red_name, 'blue.jpg')
    for index, name in enumerate(names):
        if camera_source and index == 0:
            from shutil import copyfile
            copyfile(camera_source, folder / name)
        else:
            chart(folder / name, name.endswith('blue.jpg'), period=4 + 2*index if sequence else 4)
        with bpy.context.temp_override(window=window, area=left, region=gallery_region):
            assert bpy.ops.blender_raw.import_photos(filepath=str(folder / name)) == {'FINISHED'}
    photos = list(catalog.library(bpy.context).photos)
    red, blue = photos[:2]
    for photo in photos:
        workflow(photo)

    def select(photo):
        start = monotonic()
        with bpy.context.temp_override(window=window, area=left, region=gallery_region):
            assert bpy.ops.blender_raw.open_photo(uid=photo.uid) == {'FINISHED'}
        return start

    if cancel_export:
        yield from interrupt_export(window, red, blue, folder, select)
        return
    if automatic:
        yield from check_automatic(window, area, region, red, blue, select)
        return

    if hold_full or pinned_rapid:
        # These diagnostics require a settled proxy before their explicit
        # zoom. Automatic refinement can now replace it before the 650 ms
        # stability check. Isolate only this fixture setup. --six-stages,
        # --during-film and --zoom-in-flight exercise unmodified refinement.
        from unittest.mock import patch
        from bl_ext.user_default.raw_photo_editor import viewer_resolution
        with patch.object(viewer_resolution, '_enough_space', return_value=False):
            initial = yield from wait_frame(area, region, red, 'first fit', select(red))
        assert max(reader_size(red.image)) < WIDTH
        print('PASS diagnostic Fit held until explicit zoom', flush=True)
    else:
        # A fitted native frame can supersede the proxy inside the
        # stability interval. The history test needs a verified Fit at
        # either resolution before it starts the first zoom.
        initial = yield from wait_frame(area, region, red, 'first fit', select(red),
                                        allow_native_fit=pinned_paint)
    check_fit(initial, region)
    if raw_dng:
        check_raw(red, 'fit')
    print('PREVIEW_DEVICE', red.scene.render.compositor_device, flush=True)
    if not skip_film:
        mask = native_effects.effect_node(red.scene.compositor_effects[2])
        print('PREVIEW_MASK', film_preview.preview_status(mask)[0], mask.status, flush=True)
        del mask
    if browse or pinned:
        # Keep keystrokes over exposed photo pixels. Use actual window
        # events so an accidental timeline shortcut fails the same test.
        space = area.spaces.active
        space.show_region_ui = space.show_region_toolbar = False
        while any(r.type in {'UI', 'TOOLS'} and r.width > 2 and r.height > 2 for r in area.regions):
            yield
        yield
        point = dict(x=region.x + region.width//2, y=region.y + region.height//2)
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', **point)
        yield
        frames = [p.scene.frame_current for p in (red, blue)]
        if pinned:
            bpy.context.window_manager.blender_raw_keep_focus = not follow
            start = monotonic()
            with bpy.context.temp_override(window=window, area=area, region=region):
                assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
                assert bpy.ops.image.view_pan(offset=(97, -58)) == {'FINISHED'}
            reference = yield from wait_frame(area, region, red, 'pinned initial', start, full=True)
            if follow:
                from bl_ext.user_default.raw_photo_editor import focus_cache
                assert not focus_cache._entries
                bpy.context.window_manager.blender_raw_keep_focus = True
                origin = None
                for movement in (0, 27):
                    if movement:
                        with bpy.context.temp_override(window=window, area=area, region=region):
                            assert bpy.ops.image.view_pan(offset=(movement, 0)) == {'FINISHED'}
                    deadline = monotonic() + 12.
                    while monotonic() < deadline:
                        yield
                        entry = focus_cache._entries.get(red.scene.session_uid)
                        if entry and entry.origin != origin:
                            origin = entry.origin
                            break
                    else:
                        raise AssertionError(('late pin or pan without composite', movement, origin))
                    reference = view(region)
                    assert np.allclose(reference[:2], entry.view.center, atol=1e-5)
                    print('PASS pinned follow', movement, origin, flush=True)
            assert np.max(abs(reference[:2] - .5)) > .05
            signatures = {red.uid: red.decode_key}
            if sequence:
                yield from check_sequence(window, area, region, point, reference, photos)
                return
        for i in range(2 if pinned_rapid else 4 if large else 6 if pinned else 12):
            target = red if i % 2 else blue
            key = 'LEFT_ARROW' if i % 2 else 'RIGHT_ARROW'
            start = monotonic()
            probe = None
            burst = pinned_rapid and i == 1
            if pinned_paint:
                readings = []
                callback = observe_switch
                params = (start, area, target.scene.session_uid, reference, target == blue, readings)
                if pinned_reuse:
                    draws = []
                    callback = observe_reuse
                    params += (signatures[target.uid] if i else None, draws)
                elif burst:
                    draws = []
                    callback = observe_rapid
                    params = (area, reference, {red.scene.session_uid: False, blue.scene.session_uid: True}, draws)
                probe = bpy.types.SpaceImageEditor.draw_handler_add(callback, params, 'WINDOW', 'POST_PIXEL')
            try:
                if burst:
                    # Start on the fully rendered blue image. Queue eight
                    # manual arrows one UI tick apart, then finish on red.
                    pending = 0
                    for arrow in ('LEFT_ARROW', 'RIGHT_ARROW') * 4:
                        expected = red if arrow == 'LEFT_ARROW' else blue
                        assert window.scene != expected.scene
                        for value in ('PRESS', 'RELEASE'):
                            window.event_simulate(type=arrow, value=value, **point)
                        deadline = monotonic() + 10.
                        while window.scene != expected.scene:
                            assert monotonic() < deadline, ('Arrow lost during burst', arrow)
                            yield
                        pending += int(edited_preview.fitting(window.scene))
                    assert pending and window.scene == blue.scene
                    start = monotonic()
                for value in ('PRESS', 'RELEASE'):
                    window.event_simulate(type=key, value=value, **point)
                while window.scene != target.scene:
                    assert monotonic() - start < 10, 'Arrow did not select the next photo'
                    yield
                assert frames == [p.scene.frame_current for p in (red, blue)]
                label = f'{"pinned" if pinned else "browse"} {i+1} {target.name}'
                if pinned_detail and i == 0:
                    readings = []
                    probe = bpy.types.SpaceImageEditor.draw_handler_add(
                        observe_detail, (start, area, readings), 'WINDOW', 'POST_PIXEL')
                frame = yield from wait_frame(area, region, target, label, start, full=pinned,
                                              focus=reference if pinned else None,
                                              allow_native_fit=browse and i > 0)
            finally:
                if probe is not None:
                    bpy.types.SpaceImageEditor.draw_handler_remove(probe, 'WINDOW')
            if pinned_paint:
                # Native Viewer content may not share the overlay framebuffer.
                # Always validate the final stripes. Never invent a draw time.
                x, y = map(round, frame[:2] * (WIDTH, HEIGHT))
                pixels = area.spaces.active.image.pixels
                if large:
                    from bl_ext.user_default.raw_photo_editor import focus_cache
                    entry = focus_cache._entries.get(target.scene.session_uid)
                    assert entry, (label, 'missing 24 MP crop', focus_memory.available())
                    # One independent readback in the test only. Slicing
                    # Image.pixels per row would make 32 copies of the frame.
                    data = np.empty(WIDTH*HEIGHT*4, dtype=np.float32)
                    pixels.foreach_get(data)
                    block = data.reshape(HEIGHT, WIDTH, 4)
                    sample = block[y-16:y+16, x-16:x+16, 0].copy()
                    u, v = entry.origin
                    h, w = entry.pixels.shape[:2]
                    assert u <= x-16 and x+16 <= u+w and v <= y-16 and y+16 <= v+h, (label, x, y, u, v, w, h)
                    assert max(abs(np.array(entry.view.center) - frame[:2]) * (WIDTH, HEIGHT)) < 1., label
                    assert np.array_equal(entry.pixels, block[v:v+h, u:u+w]), label
                    del block, data
                else:
                    sample = np.array([pixels[4*(j*WIDTH+x-16):4*(j*WIDTH+x+16)][::4] for j in range(y-16, y+16)])
                assert correct_stripes(sample, target == blue), label
                if not burst:
                    print('PINNED_PAINT', i+1, target.name, 'draw_s',
                          round(readings[0], 4) if readings else 'unobserved', flush=True)
            if pinned_reuse or burst:
                from bl_ext.user_default.raw_photo_editor import focus_cache
                assert draws and all(draws), (label, 'missing or incorrect pinned crop', draws)
                with bpy.context.temp_override(window=window, area=area, region=region):
                    assert not focus_cache.active(), (label, 'cached crop survived handoff')
                if burst:
                    assert frames == [p.scene.frame_current for p in (red, blue)]
                    print('PINNED_RAPID keys 9 pending', pending, 'checked_draws', len(draws), flush=True)
                else:
                    assert draws and (not i or readings), (label, 'no cached crop before native completion')
                    print('PINNED_REUSE', i+1, target.name, 'checked_draws', len(draws), flush=True)
            if pinned_detail and i == 0:
                # Only the target photo has line pairs. A stale source or a
                # matching canvas with the old pixels must never qualify.
                assert readings, 'No visible detail tile on the first pinned photo switch'
                offset = 4 * (round(frame[1] * HEIGHT) * WIDTH + round(frame[0] * WIDTH) - 24)
                line = np.array(area.spaces.active.image.pixels[offset:offset+192])[::4]
                assert np.mean(abs(line[2:] - line[:-2])) > .16
                print(f'PINNED_DETAIL blue.jpg tile_s {readings[0]:.3f}', flush=True)
            if pinned:
                drift = max(abs(frame[:2]-reference[:2])*frame[2:])
                print(f'pinned {i+1} error {drift:.4f} px', flush=True)
                assert abs(frame[2] - WIDTH) < 2 and drift < 1., (reference, frame)
                assert target.decode_key == signatures.setdefault(target.uid, target.decode_key)
            else:
                check_fit(frame, region)
            assert catalog.library(bpy.context).photos[catalog.library(bpy.context).active_index] == target
        if large:
            print('LARGE_CROPS float32 identical, readbacks', large_reads, flush=True)
            assert len(large_reads) == 2
        count = ('1 cold and 9 rapid pinned' if pinned_rapid else '4 large' if large
                 else '6 pinned' if pinned else '12 alternating')
        print('PASS', count, 'Viewer keypresses with all six effects', flush=True)
        return
    if rapid_switch:
        from bl_ext.user_default.raw_photo_editor import adaptive_preview
        fitted_key = red.decode_key
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
        deadline = monotonic() + 15
        while not adaptive_preview.running():
            assert monotonic() < deadline, 'No pending detail decode'
            yield
        switched = yield from wait_frame(area, region, blue, 'switch before full EXR arrives', select(blue))
        check_fit(switched, region)
        assert not adaptive_preview.running()
        assert red.decode_key == fitted_key and max(reader_size(red.image)) < WIDTH
        assert blue.decode_key != red.decode_key
        switched = yield from wait_frame(area, region, red, 'return after stale decode', select(red))
        check_fit(switched, region)
        assert red.decode_key == fitted_key
        print('PASS stale detail ignored on switch and return', flush=True)
        return
    start = monotonic()
    if baseline:
        catalog.library(bpy.context).preview_resolution = '100'
    else:
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
            assert bpy.ops.image.view_pan(offset=(118, -79)) == {'FINISHED'}
        yield
        before = view(region)
        assert abs(before[2] - WIDTH) < 2 and np.max(abs(before[:2] - .5)) > .01, before
        print('zoom target', before, flush=True)
    readings = []
    expected = list(before[:2]) if pan_grain else []
    if measure:
        probe = bpy.types.SpaceImageEditor.draw_handler_add(
            observe_detail, (start, area, readings, expected), 'WINDOW', 'POST_PIXEL')
    try:
        if hold_full:
            from unittest.mock import patch
            original_poll = film_preview._poll_job

            def defer_scan(job, active, now):
                if job and job.interactive and not job.cancelled:
                    return job
                return original_poll(job, active, now)

            print('PAN_GRAIN diagnostic only, full scan binding deferred', flush=True)
            with patch.object(film_preview, '_poll_job', defer_scan):
                yield from inspect_pans(window, area, region, start, readings, expected)
        elif trace:
            with trace_pan(start):
                yield from inspect_pans(window, area, region, start, readings, expected)
                from bl_ext.user_default.raw_photo_editor import viewport_tile
                deadline = monotonic() + 15.
                while getattr(viewport_tile, 'staged', lambda: False)():
                    assert monotonic() < deadline, 'Deferred Reader never resumed'
                    yield
        elif pan_grain:
            yield from inspect_pans(window, area, region, start, readings, expected)
        after = yield from wait_frame(area, region, red, 'zoom', start, full=True)
    finally:
        if measure:
            bpy.types.SpaceImageEditor.draw_handler_remove(probe, 'WINDOW')
    if measure and not readings and not detail:
        print('1:1 reference exposes detail through native Viewer only', flush=True)
    if detail:
        assert readings, 'No 1:1 line pairs resolved in the Image Editor overlay'
        from bl_ext.user_default.raw_photo_editor import viewport_tile
        assert viewport_tile._detail is None
        assert not any(film_preview._DRAFT in image for image in bpy.data.images)
        assert viewport_tile.direct_input(red.scene, native_effects.effect_node(red.scene.compositor_effects[4]))

    assert reader_size(red.image) == (WIDTH, HEIGHT)
    if raw_dng:
        check_raw(red, 'full')
    assert abs(after[2] - WIDTH) < 2 and np.max(abs(after[:2] - .5)) > .01, after
    if not baseline:
        np.testing.assert_allclose(after[2:], before[2:], rtol=.002)
        drift = max(abs(after[:2]-before[:2])*after[2:])
        print(f'1:1 focus drift {drift:.3f} px', flush=True)
        assert drift < 3., (before, after)

    if grain or early:
        return
    start = monotonic()
    if baseline:
        catalog.library(bpy.context).preview_resolution = 'PROXY'
    else:
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
    restored = yield from wait_frame(area, region, red, 'fit again', start, allow_native_fit=not baseline)
    check_fit(restored, region)
    if not baseline:
        np.testing.assert_allclose(restored[2:], initial[2:], rtol=.02)
    for photo in (blue, red):
        if detail:
            from bl_ext.user_default.raw_photo_editor import gallery_prefetch
            work = gallery_prefetch._work
            if work and photo.uid == work.uid:
                print('PREVIEW_PREFETCH', photo.name, 'retry', getattr(work, 'retry', False),
                      'returncode', work.process.returncode, 'staged',
                      (Path(work.folder.name) / 'preview.exr').is_file(), flush=True)
            else:
                print('PREVIEW_PREFETCH', photo.name, 'none', flush=True)
            del work
        returning = bool(photo.image) and not baseline
        switched = yield from wait_frame(area, region, photo, 'switch ' + photo.name, select(photo),
                                         allow_native_fit=returning)
        check_fit(switched, region)
    if not baseline and not skip_film:
        # A held scan has its own pixel domain. Navigation must continue,
        # without replacing sources behind the paused result or losing focus.
        from bl_ext.user_default.raw_photo_editor import adaptive_preview
        node = native_effects.effect_node(red.scene.compositor_effects[4])
        original_key = red.decode_key
        node.live_preview = False
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
        deadline = monotonic() + 1.0
        while monotonic() < deadline:
            yield
            assert red.decode_key == original_key and not adaptive_preview.running()
        assert abs(view(region)[2] - WIDTH) < 2
        with bpy.context.temp_override(window=window, area=area, region=region):
            assert bpy.ops.blender_raw.actual_pixels() == {'FINISHED'}
        yield
        check_fit(view(region), region)
        node.live_preview = True
        print('PASS paused Film holds Reader while Fit / 1:1 remains available', flush=True)
    print('PASS', 'manual baseline' if baseline else 'adaptive preview', 'panned 1:1, fit, gallery switching,',
          'Linux without Film' if skip_film else 'six live effects', flush=True)


# Measure dispatch intervals in the Blender UI loop, independently of
# when the test observes a completed render. Exclude setup and teardown.
beats = []
# Only sample between the first native Reader bind or deferral and Film commit.
intermediate = None


# Opt-in diagnostics for the multi-photo sequence. No extra pixel reads.
# Measure overlaps rather than subtracting probes from the overall maximum.
returned_frame = None
passive_draw = None
trace_phase = 'initial'
trace_spans = []
trace_states = []
geometry_times = []
size_reads = []
trace_draws = []


def trace_call(name, callback):
    def wrapped(*pos, **kw):
        start = monotonic()
        try:
            return callback(*pos, **kw)
        finally:
            end = monotonic()
            if passive_six and name == 'capture_views' and trace_phase == 'first automatic':
                geometry_times.append((end - start) * 1000)
            if name in ('open_photo', '_set_dimensions') or end - start >= .0001:
                trace_spans.append((start, end, name))
    return wrapped


def trace_overlay(patches, region, photo):
    """Measure real draw intervals independently of the overlay's requested cadence."""
    from unittest.mock import patch
    from bl_ext.user_default import raw_photo_editor as editor
    import json
    hud = getattr(editor, 'preview_progress', None)
    if not hud:
        return
    paint = hud._paint
    caption = getattr(hud, "_caption", None)
    captions = []
    history = []
    stages = []
    renders = []
    uploads = []

    def observe(ctx, label, elapsed, counts):
        start = monotonic()
        result = paint(ctx, label, elapsed, counts)
        if (ctx.scene == photo.scene and (ctx.region == region or
                (ctx.region.type == 'HEADER' and region in list(ctx.area.regions)))):
            history.append((start, elapsed, monotonic() - start, ctx.region.type))
            if caption is None and (not stages or stages[-1] != (label, counts)):
                stages.append((label, counts))
        return result

    def observe_caption(ctx, label, elapsed, counts):
        result = caption(ctx, label, elapsed, counts)
        if ctx.region == region and ctx.scene == photo.scene:
            captions.append(elapsed)
            record = label, counts
            if not stages or stages[-1] != record:
                stages.append(record)
        return result

    tiles = hud.viewport_tile
    prioritize = tiles._priority_plan
    mosaic = tiles.viewport_texture.Mosaic
    draw = mosaic.draw

    def schedule(detail, plan, center):
        first = prioritize(detail, plan, center)
        renders.append((first['box'], plan['box']))
        return first

    def upload(self, *args, **kwargs):
        ready = self.ready
        result = draw(self, *args, **kwargs)
        if ready != self.ready:
            uploads.append((ready, self.ready, self.total))
        return result

    def report():
        # Restrict interval samples to consecutive draws of the same HUD session.
        gaps = [(b[0] - a[0])*1000 for a, b in zip(history, history[1:]) if b[1] > a[1]]
        print('PERF_OVERLAY', json.dumps(dict(
            draws=len(history), frames=len(gaps), stages=stages[:64], plans=renders[:16], uploads=uploads[:64],
            headers=sum(s[3] == 'HEADER' for s in history), captions=len(captions),
            max_ms=round(max(gaps), 3) if gaps else None,
            interval_ms=round(float(np.median(gaps)), 3) if gaps else None,
            p95_ms=round(float(np.percentile(gaps, 95)), 3) if gaps else None,
            paint_ms=round(float(np.median([s[2] for s in history]))*1000, 4) if history else None,
        )), flush=True)

    patches.enter_context(patch.object(hud, '_paint', observe))
    if caption:
        patches.enter_context(patch.object(hud, '_caption', observe_caption))
    patches.enter_context(patch.object(tiles, '_priority_plan', schedule))
    patches.enter_context(patch.object(mosaic, 'draw', upload))
    patches.callback(report)


def trace_preview(patches, area, region, photo, reader_key, reader_states):
    trace_overlay(patches, region, photo)
    from unittest.mock import patch
    from bl_ext.user_default.raw_photo_editor import adaptive_preview, focus_cache
    for owner, names in (
            (edited_preview, ('_read_small', '_signature')),
            (focus_cache, ('_fit_pixels', 'remember', 'show_fit', 'confirm_fit', '_position')),
            (catalog, ('_cached_image', 'apply_image')),
            (compositor, ('open_photo', '_set_dimensions')),
            (film_preview, ('_poll_job', '_bind_result')),
            (levels_node, ('capture',)),
            (jobs, ('open_preview', '_apply_reader')),
            (adaptive_preview, ('tick',)),
            (adaptive_preview.preview_view, ('capture_views', 'restore_views'))):
        for name in names:
            patches.enter_context(patch.object(owner, name, trace_call(name, getattr(owner, name))))

    if native_large:
        from bl_ext.user_default.raw_photo_editor import raw_backend
        cached_image = catalog._cached_image
        load_times = {}

        def measure_load(key, fn):
            def timed(*a, **kw):
                started = monotonic()
                result = fn(*a, **kw)
                load_times[key] = load_times.get(key, 0.) + (monotonic() - started) * 1000
                return result
            return timed

        def timed_cache(*params, **options):
            load_times.clear()
            begin = monotonic()
            image = cached_image(*params, **options)
            end = monotonic()
            if image is None:
                return image
            role = options.get('role', 'photo')
            if large_guard and role == 'photo':
                # Even asking for Image.size here would force the native EXR
                # into memory during the first cache lookup.
                full = image.get('photo_editor_decode_cache') == reader_key
                if full:
                    reader_states.setdefault('cached', int(image.has_data))
            else:
                full = tuple(image.size) == (WIDTH, HEIGHT)
            if full:
                print('PERF_LARGE_LOAD', role, f'ms={(end-begin)*1000:.4f}',
                      f'pixel_ms={load_times.get("pixel", 0.):.4f}',
                      f'metadata_ms={load_times.get("metadata", 0.):.4f}', flush=True)
            return image

        patches.enter_context(patch.object(catalog, 'ensure_cache_pixels',
                                           measure_load('pixel', catalog.ensure_cache_pixels)))
        patches.enter_context(patch.object(raw_backend, 'decode_metadata',
                                           measure_load('metadata', raw_backend.decode_metadata)))
        patches.enter_context(patch.object(catalog, '_cached_image', timed_cache))

    if hasattr(edited_preview, '_after_paint'):
        settle = edited_preview._after_paint

        def after_paint():
            ticket = focus_cache.prepared_draw
            begin = monotonic()
            interval = settle()
            if ticket and interval is None:
                print('PERF_PREPARED', trace_phase, f'painted={int(ticket.painted)}',
                      f'committed={int(edited_preview._settled is ticket.token)}',
                      f'seconds={monotonic()-begin:.5f}', flush=True)
            return interval

        patches.enter_context(patch.object(edited_preview, '_after_paint', after_paint))

    if passive_six and hasattr(adaptive_preview.preview_view, '_read_size'):
        read_size = adaptive_preview.preview_view._read_size

        def record_size(image):
            size = read_size(image)
            if trace_phase == 'first automatic':
                size_reads.append(size)
            return size

        patches.enter_context(patch.object(adaptive_preview.preview_view, '_read_size', record_size))

    # Measure only the selected Image Editor. Separate the draw engine
    # interval from later overlays. No device flush or framebuffer access.
    boundaries = {}

    def reader_resident():
        return int(photo.image.has_data) if photo.decode_key == reader_key and photo.image else -1

    if trace_boundaries:
        from bl_ext.user_default.raw_photo_editor import viewport_tile
        for owner, name in ((viewport_tile, '_matches_controls'), (viewport_tile, 'draw_texture_2d'),
                            (focus_cache, 'draw_texture_2d')):
            patches.enter_context(patch.object(owner, name, trace_call(name, getattr(owner, name))))

        def draw_boundary(stage):
            if bpy.context.area != area or bpy.context.region != region:
                return
            now = monotonic()
            if stage == 'PRE_VIEW':
                boundaries.clear()
                boundaries['start'] = now
                if large_guard:
                    boundaries['reader'] = reader_resident()
                    if large_roundtrip:
                        reader_states.setdefault('frames', []).append((now, boundaries['reader']))
            elif 'start' in boundaries:
                boundaries['post'] = now

        for stage in ('PRE_VIEW', 'POST_VIEW'):
            handle = bpy.types.SpaceImageEditor.draw_handler_add(draw_boundary, (stage,), 'WINDOW', stage)
            patches.callback(bpy.types.SpaceImageEditor.draw_handler_remove, handle, 'WINDOW')

    def paint():
        global passive_draw
        now = monotonic()
        trace_draws.append(now)
        reader_pre = boundaries.get('reader', -1)
        if trace_boundaries and bpy.context.area == area and bpy.context.region == region:
            if 'post' in boundaries:
                trace_spans.append((boundaries['start'], boundaries['post'], 'pre_to_post_view'))
                trace_spans.append((boundaries['post'], now, 'post_view_to_pixel'))
            boundaries.clear()
        if passive_six and bpy.context.area == area and bpy.context.region == region:
            viewer = area.spaces.active.image
            token = edited_preview._finished or edited_preview._settled
            passive_draw = None
            if viewer and token and token[0] == bpy.context.scene.as_pointer():
                passive_draw = now, token, viewer.session_uid, view(region)
                if large_guard:
                    # Keep these samples with the very draw accepted by
                    # matching_draw(), even if another paint occurs later.
                    passive_draw += (reader_pre, reader_resident())
    if hasattr(focus_cache, 'reuse_thumbnail'):
        reuse = focus_cache.reuse_thumbnail

        def record_reuse(*a, **kw):
            allowed = reuse(*a, **kw)
            print('PERF_GALLERY_REUSE', allowed, flush=True)
            return allowed

        patches.enter_context(patch.object(focus_cache, 'reuse_thumbnail', trace_call('reuse_thumbnail', record_reuse)))
    draw = bpy.types.SpaceImageEditor.draw_handler_add(paint, (), 'WINDOW', 'POST_PIXEL')
    patches.callback(bpy.types.SpaceImageEditor.draw_handler_remove, draw, 'WINDOW')


def trace_report():
    stop = monotonic()
    if passive_six:
        from bl_ext.user_default.raw_photo_editor import preview_view
        print('PERF_GEOMETRY', f'calls={len(geometry_times)}',
              f'max_ms={max(geometry_times, default=0.):.5f}',
              'fallback=' + (str(size_reads.count((WIDTH, HEIGHT))) if hasattr(preview_view, '_read_size') else 'NA'),
              flush=True)
    if trace_boundaries:
        for stage in ('pre_to_post_view', 'post_view_to_pixel'):
            ms = [(end - start)*1000 for start, end, kind in trace_spans if kind == stage]
            assert ms, f'No complete Image Editor draw for {stage}'
            print('PERF_DRAW', stage, f'count={len(ms)}', f'max_ms={max(ms):.3f}', flush=True)
    from bisect import bisect_left
    from collections import Counter
    import json
    measured = []
    for i, (a, b) in enumerate(zip(beats, beats[1:])):
        duration = (b-a)*1000
        if duration < 80:
            continue
        overlap = Counter()
        for begin, end, name in trace_spans:
            if end > a and begin < b:
                overlap[name] += (min(end, b)-max(begin, a))*1000
        phase, busy = trace_states[i]
        result = dict(start=round(a-beats[0], 4), gap_ms=round(duration, 2),
                      phase=phase, next=trace_states[i+1][0], busy=[busy, trace_states[i+1][1]],
                      paints=bisect_left(trace_draws, b)-bisect_left(trace_draws, a),
                      overlap_ms={name: round(ms, 2) for name, ms in overlap.items()})
        measured.append(result)
    measured.sort(key=lambda r: -r['gap_ms'])
    for row in measured[:24]:
        print('PERF_GAP', json.dumps(row), flush=True)
    other = [row['gap_ms'] for row in measured if 'probe_read' not in row['overlap_ms']]
    # Frame verification runs outside the preview measurement but can
    # still block a timer before the next simulated switch. Preserve raw gaps.
    unprobed = [row['gap_ms'] for row in measured
                if not {'probe_read', 'probe_digest'}.intersection(row['overlap_ms'])]
    checks = [(b-a)*1000 for a, b, kind in trace_spans if kind == 'probe_digest']
    reads = [(b-a)*1000 for a,b,kind in trace_spans if kind == 'probe_read']
    print('PERF_GAPS', json.dumps(dict(gaps_ge_80=len(measured), max_no_read_ms=max(other, default=0),
                                       max_no_probe_ms=max(unprobed, default=0), digest_count=len(checks),
                                       max_digest_ms=round(max(checks, default=0), 2),
                                       read_count=len(reads), max_read_ms=round(max(reads, default=0), 2),
                                       tail_ms=round((stop-beats[-1])*1000, 2))), flush=True)


def heartbeat():
    beats.append(monotonic())
    if trace_stalls:
        monitor.pulse(beats[-1])
    if trace_gaps or intermediate is not None:
        busy = bpy.app.is_job_running('COMPOSITE')
        if trace_gaps:
            trace_states.append((trace_phase, busy))
        if intermediate is not None:
            intermediate.append(busy)
    return .02


def tick():
    passed = False
    try:
        if trace_gaps:
            trace_call('test', next)(steps)
        else:
            next(steps)
        return .08
    except StopIteration:
        passed = True
    except BaseException:
        traceback.print_exc()
    try:
        if bpy.app.timers.is_registered(heartbeat):
            bpy.app.timers.unregister(heartbeat)
            if len(beats) > 1:
                if trace_gaps:
                    trace_report()
                gaps = np.diff(beats) * 1000
                print('HEARTBEAT', args[1:], len(gaps), f'p95_ms={np.percentile(gaps, 95):.1f}',
                      f'max_ms={max(gaps):.1f}', f'over_500ms={sum(gaps > 500)}', flush=True)
        if trace_stalls:
            monitor.finish(beats, trace_states)
        if passed and trace_passive:
            assert not any(kind in {'probe_read', 'probe_digest'} for _, _, kind in trace_spans)
            frame_digests(*returned_frame, event='PERF_PASSIVE_FRAME')
        film_preview._stop()
        jobs.stop_previews()
        # The interactive scheduler signals children without waiting. In
        # test teardown only, join them before removing the source photos
        # (Windows can still have the last JPEG open after termination).
        jobs._reap_workers(shutdown=True)
        scratch.cleanup()
        if passed:
            marker.write_text('PASS')
    finally:
        bpy.ops.wm.quit_blender()
    return None


if '--charts' in args:
    assert bpy.app.background and set(args[1:]) <= {'--charts', '--pan-grain', '--oriented', '--raw-dng'}
    marker.mkdir()
    chart(marker / red_name, False)
    chart(marker / 'blue.jpg', True)
    if oriented:
        (marker / 'pinned').mkdir()
        chart(marker / 'pinned' / 'red.jpg', False, pin=True)
        chart(marker / 'pinned' / 'blue.jpg', True, pin=True)
    print('Saved comparison photos to', marker, flush=True)
else:
    scratch = TemporaryDirectory(prefix='photo-preview-ui-')
    if trace_stalls:
        import runpy
        monitor = runpy.run_path(str(Path(__file__).with_name('trace_stalls.py')))['Monitor'](Path(scratch.name))
    if trace:
        trace_worker()
    steps = check(Path(scratch.name))
    bpy.app.timers.register(tick, first_interval=.85, persistent=True)
