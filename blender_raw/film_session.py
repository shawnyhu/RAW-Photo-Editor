# SPDX-License-Identifier: GPL-3.0-or-later
"""One serial, short-lived Blender child for interactive Lite scans.

Only filenames cross the process boundary. The parent owns both the session
folder and each request's scratch directory, including on native crashes.
"""
from hashlib import file_digest
import json
from pathlib import Path
from shutil import disk_usage
import time
import traceback


def publish(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data), encoding='utf-8')
    temporary.replace(path)


class _Superseded(Exception):
    """A direct scan was retired outside the native device call."""


def claim_native(work):
    # Parent and renderer each attempt this exactly once per private
    # request. Exclusive creation decides whether the scan may be skipped.
    try:
        (work / 'native-claim').touch(exist_ok=False)
    except FileExistsError:
        return False
    return True


# Only the warm, speculative full scan can receive a deadline. The parent
# and its Blender child share the system monotonic clock. Reading the input
# and calculating the reuse signature count toward this window.
SWITCH_WINDOW = .55


def _submit(work, *, claim=True, claim_after=0.):
    try:
        if claim:
            if claim_after:
                deadline = min(time.monotonic() + SWITCH_WINDOW, claim_after)
                while (remaining := deadline - time.monotonic()) > 0:
                    if (work / 'native-claim').is_file():
                        raise _Superseded
                    time.sleep(min(.012, remaining))
            if not claim_native(work):
                raise _Superseded
        elif (work / 'native-claim').is_file():
            raise _Superseded
    except OSError:
        pass  # An unavailable optimization must not fail a normal render.


def discard_output(work):
    """Request cancellation only after the worker has left the device."""
    if not (work / 'native-finished').is_file():
        return False
    (work / 'discard-output').touch()
    return True


def _output_check(work, *, ready=False):
    """The host owns the job directory until done.json or process exit."""
    try:
        if ready:
            (work / 'native-finished').touch()
        elif (work / 'discard-output').is_file():
            raise _Superseded
    except OSError:
        pass  # Do not fail a scan if the optional signal is unavailable.


def file_stamp(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def _new_file_digest(stream, size):
    # Only the just-closed private output is immutable here. Never mmap an
    # existing cache entry: eviction or truncation can race its verification.
    # Read-only pages come from the file cache without another frame buffer.
    import mmap
    if __package__:
        from . import film_reuse
    else:
        import film_reuse
    if film_reuse._pixel_provider():
        try:
            with mmap.mmap(stream.fileno(), size, access=mmap.ACCESS_READ) as pages:
                import numpy as np
                return film_reuse._pixel_digest(np.frombuffer(pages, dtype='u1'))
        except (BufferError, MemoryError, OverflowError, OSError, ValueError):
            stream.seek(0)
    return file_digest(stream, 'sha256').hexdigest()


def _checked_digest(path, *, private=False):
    before = file_stamp(path)
    with path.open('rb') as stream:
        if private and (1 << 20) <= before[2] < 2**32:
            digest = _new_file_digest(stream, before[2])
        else:
            digest = file_digest(stream, 'sha256').hexdigest()
    if before != file_stamp(path):
        raise OSError('Preview changed during verification')
    return digest, before


def verify_result(path, cache, *, scope=None, receipt=None):
    """Do all full-file reads on the rendering process, before signalling done."""
    digest, stamp = _checked_digest(path, private=True)
    dest = Path(cache) / (digest + '.exr')
    existing = None
    try:
        if dest.is_file() and dest.stat().st_size == stamp[2]:
            other, prior = _checked_digest(dest)
            if other == digest:
                existing = prior
    except FileNotFoundError:
        pass  # A cache entry can be evicted independently of the scan.
    publish(path.with_suffix('.verified'), dict(key=digest, stamp=stamp, existing=existing, scope=scope,
                                                receipt=receipt))


def _capture(req, path, load):
    import bpy
    from importlib import import_module

    package = load(req)
    bake = import_module('.film_bake', package.__name__)
    tree = bpy.data.node_groups[req['tree']]
    bake.preview(bpy.data.scenes[req['scene']], tree, tree.nodes[req['node']], path,
                 capture_only=True, mask_hints=req.get('mask_hints'))


# The worker is about to enter a long, non-interruptible native scan.
# Offer one more crop to the already initialized renderer. Closing an
# empty directory and moving a request into it are mutually exclusive.
_PAN_WINDOW = .32
_DRAW_LIMIT = .70


def offer_pan(slot, request):
    temporary = slot.with_suffix('.pan-tmp')
    try:
        temporary.write_text(json.dumps(request), encoding='utf-8')
        temporary.replace(slot / 'pan.json')
        return True
    except FileNotFoundError:
        return False  # Deadline won the race. The normal pan worker can run.
    finally:
        temporary.unlink(missing_ok=True)


def _take_pan(slot):
    request = slot / 'pan.json'
    # The parent removes the first array on the first timer tick after
    # drawing it. Do not spend the user's pan window loading that array
    # or uploading a texture. A hidden area must not block the full scan.
    first = slot.with_suffix('.npy')
    # During the Reader composite Blender may take seconds to even
    # submit next.json. Keep this idle worker available, without adding
    # a second grace period once actual work reaches either inbox.
    full = slot.parent / 'next.json'
    detail = slot.parent / 'detail.json'
    start = time.monotonic()
    until = start + _DRAW_LIMIT
    drawn = False
    while slot.is_dir() and not request.is_file():
        now = time.monotonic()
        if not drawn and (not first.is_file() or now >= until):
            drawn = True
            until = now + _PAN_WINDOW
        if now >= until:
            if full.is_file() or detail.is_file() or now - start >= 15.:
                break
            time.sleep(.03)
        else:
            time.sleep(.01)
    try:
        slot.rmdir()
        return
    except FileNotFoundError:
        return
    except OSError:
        # Check again in case the move succeeded between is_file and rmdir.
        if not request.is_file():
            raise
    try:
        return json.loads(request.read_text(encoding='utf-8'))
    finally:
        request.unlink()
        slot.rmdir()


def _display_pixels(pixels, plan, levels):
    import numpy as np
    if __package__:
        from . import film_tile, levels_math
    else:
        import film_tile
        import levels_math

    alpha = pixels[..., 3]
    if not (alpha == 1).all():
        return False  # A translucent pixel would double-composite its background.
    if levels:
        rgb = pixels[..., :3]
        if tuple(levels) == levels_math.even_points(levels[0], levels[-1]):
            # Each RGBA row is contiguous even in the bottom-up cropped
            # view. Work on complete rows so NumPy can vectorize the three
            # passes. Borrow R for A during the divide, avoiding overflow
            # of a synthetic sample in very narrow manual ranges.
            alpha[:] = pixels[..., 0]
            pixels -= levels[0]
            pixels /= levels[-1] - levels[0]
            np.clip(pixels, 0, 1, out=pixels)
            alpha.fill(1.)
        else:
            for y in range(0, len(rgb), 128):
                rgb[y:y+128] = levels_math.map_values(rgb[y:y+128], levels)
    # Feather only internal boundaries. The photo edges stay opaque.
    for axis, (lo, hi, extent) in enumerate(zip(plan['box'][:2], plan['box'][2:], plan['size'])):
        along = alpha.T if axis else alpha
        ramp = np.linspace(0, 1, min(film_tile.FEATHER, along.shape[1]), dtype=np.float32)
        if lo:
            along[:, :len(ramp)] *= ramp
        if hi < extent:
            along[:, -len(ramp):] *= ramp[::-1]
    return True


def _publish_region(request, pixels, bounds):
    """A late zoom can read this native scan before the EXR and Viewer finish."""
    import re
    from tempfile import NamedTemporaryFile
    import numpy as np
    if __package__:
        from . import levels_math
    else:
        import levels_math

    # A newer pan may replace this request. Its unique output name prevents
    # the parent from displaying an earlier crop at the new coordinates.
    with request.open('rb') as stream:
        data = stream.read(4097)
    if len(data) > 4096:
        return
    req = json.loads(data)
    name = req['name']
    height, width, _ = pixels.shape
    if (not re.fullmatch(r'region-[0-9a-f]{32}', name) or req['size'] != [width, height]
            or width * height > 24_000_000 or pixels.dtype != np.float32):
        return
    x, y, right, top = req['box']
    if (not all(type(v) is int for v in req['box'])
            or not (0 <= x < right <= width and 0 <= y < top <= height)
            or (right - x) * (top - y) > 3_000_000):
        return
    area = (right - x) * (top - y)
    # Leave space for the complete float EXR and compression overhead.
    if area >= width * height or disk_usage(request.parent).free < pixels.nbytes + area * 16 + (64 << 20):
        return
    levels = req['levels']
    if levels == 'auto':
        if not bounds:
            return  # No scope. Never meter the crop or reuse the Fit endpoints.
        limits = levels_math.auto_points(*bounds)
        levels = levels_math.even_points(*limits) if limits else None
    elif levels is not None:
        levels = levels_math.validate_handles(levels)

    # The EXR and scope own the top-down float scan. Always copy the region,
    # even a contiguous single row: Levels and feathering operate in place.
    visible = pixels[height-top:height-y, x:right][::-1].copy()
    if not _display_pixels(visible, req, levels):
        return
    tmp = NamedTemporaryFile(dir=request.parent, delete=False)
    try:
        with tmp:
            np.save(tmp, visible, allow_pickle=False)
        Path(tmp.name).replace(request.with_name(name + '.npy'))
        return area
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _detail(folder, req, session):
    import OpenImageIO as oiio
    import film_tile
    import levels_math

    # The parent may have switched photos while the previous detail was in
    # flight. Bound its scratch space even during a long sequence of switches.
    for stale in (*folder.glob('detail-*.npy'), *folder.glob('detail-*.failed')):
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            pass
    plan = req['plan']
    session.prepare(preview=True)
    levels = req['levels']
    if levels == 'auto':
        # The provisional display uses the last full field of view. Measuring
        # inside the tile would change the black and white points on every pan.
        previous = oiio.ImageInput.open(req['previous'])
        if not previous:
            raise OSError(oiio.geterror())
        try:
            spec = previous.spec()
            channels = tuple(spec.channelnames)
            if channels == ('R', 'G', 'B'):
                import film_backend
                if spec.get_int_attribute(film_backend._OPAQUE_SCAN, 0) != 1:
                    return
            elif channels != ('R', 'G', 'B', 'A'):
                return
            # A wheel zoom can arrive from an 8192 px tier. Keep at most one
            # 128-row strip while finding the exact whole-frame endpoints.
            low, high = float('inf'), float('-inf')
            end = spec.y + spec.height
            for y in range(spec.y, end, 128):
                pixels = previous.read_scanlines(0, 0, y, min(end, y + 128), spec.z, 0, len(channels), oiio.FLOAT)
                if pixels is None or (len(channels) == 4 and not (pixels[..., 3] == 1).all()):
                    return
                # This decoded strip is disposable. Duplicating an RGB
                # value preserves the extrema and allows contiguous
                # reductions without treating opaque alpha as white.
                if len(channels) == 4:
                    pixels[..., 3] = pixels[..., 0]
                low = min(low, float(pixels.min()))
                high = max(high, float(pixels.max()))
                del pixels
            bounds = levels_math.auto_points(low, high)
            levels = levels_math.even_points(*bounds) if bounds else None
        finally:
            previous.close()
    # Map the visible subarray before the single atomic write. Never publish
    # an unadjusted intermediate file or keep an mmap open across the handoff.
    if film_tile.render(plan, req['source'], req['exposure'], folder / (req['name'] + '.npy'),
                        prepare=lambda pixels: _display_pixels(pixels, plan, levels)):
        return levels or ()


def _try_detail(folder, req, session):
    levels = None
    try:
        levels = _detail(folder, req, session)
        return levels
    finally:
        # A skipped translucent tile or a failed pass must not strand the
        # pending request and prevent another pan for the rest of the scan.
        if levels is None:
            (folder / (req['name'] + '.failed')).touch()


def _source_id(req):
    if __package__:
        from .film_backend import source_id
    else:
        from film_backend import source_id
    return source_id(req.get('source'))


def _serve_details(folder, req, session):
    slot = folder / (req['name'] + '.slot')
    source = _source_id(req) if slot.is_dir() else None
    rows = {}
    if source:
        req = dict(req, plan=dict(req['plan'], _retain=rows))
    try:
        levels = _try_detail(folder, req, session)
        if levels is None or not slot.is_dir():
            return
        pan = _take_pan(slot)
        if pan:
            if rows and source == _source_id(pan) and pan['plan']['size'] == req['plan']['size']:
                pan['plan']['_reuse'] = rows
            else:
                rows.clear()
            # Both belong to this single zoom and reference the same
            # immutable fit scan. Avoid rereading its EXR for every pan.
            if pan['levels'] == req['levels'] == 'auto' and pan['previous'] == req['previous']:
                pan['levels'] = levels
            _try_detail(folder, pan, session)
    finally:
        rows.clear()
        try:
            slot.rmdir()
        except FileNotFoundError:
            pass


def serve(folder, load):
    # Standalone imports in worker.py keep the final pass independent of the
    # registered snapshot package and its own export/render contexts.
    import film_backend
    import spektrafilm_engine as engine

    inbox = folder / 'next.json'
    detail = folder / 'detail.json'
    preparation = folder / 'prepare-detail'
    capture = folder / 'input.exr'
    token = None
    draft_cache = {}
    last = time.monotonic()
    responsive_until = 0.
    with engine.preview_session() as session:
        # Parent normally reaps this worker first. Bound idle lifetime even if
        # the UI crashes or exits without running the extension's unregister.
        while folder.is_dir() and time.monotonic() - last < 60:
            # The parent publishes the first detail before the full request.
            # Observe the inbox first so the two arrivals cannot race us
            # into a long full scan between checking the two paths.
            full_ready = inbox.is_file()
            if preparation.is_file():
                try:
                    preparation.unlink()
                    if not full_ready:
                        # No pixel data or Blender state comes from this hint.
                        # The detail pass joins the same setup before rendering.
                        session.prepare(preview=True)
                        # Poll faster only while awaiting the hinted zoom.
                        responsive_until = time.monotonic() + 1.5
                except OSError:
                    pass
            if detail.is_file():
                responsive_until = 0.
                req = json.loads(detail.read_text(encoding='utf-8'))
                detail.unlink()
                try:
                    _serve_details(folder, req, session)
                except Exception:
                    traceback.print_exc()
                    session.reset()
                last = time.monotonic()
                full_ready = inbox.is_file()
            if not full_ready:
                time.sleep(.006 if time.monotonic() < responsive_until else .03)
                continue
            responsive_until = 0.
            req = json.loads(inbox.read_text(encoding='utf-8'))
            inbox.unlink()
            work = Path(req['folder'])
            started = time.monotonic()
            try:
                direct = req.get('native_scan') and 'source' in req and not req['draft']
                if direct:
                    def submit(claim):
                        _submit(work, claim=claim, claim_after=req.get('claim_after', 0.))
                    submit(False)
                session.prepare(preview=True)
                if 'snapshot' in req:
                    token = None
                    draft_cache.clear()  # Recapture can overwrite the same input.exr.
                    _capture(req, capture, load)
                    token = req['input_token']
                if 'source' not in req and (not token or req['input_token'] != token):
                    raise RuntimeError('The film input changed during capture')
                timings = {} if req.get('measure') else None
                receipt = dict(uid=req['native_scan']) if req.get('native_scan') and not req['draft'] else None
                scope = {} if req.get('levels_scope') and not req['draft'] else None
                size = film_backend.process(req.get('source', capture), work / 'result.exr', req['recipe'],
                                            raw_exposure=req.get('exposure'), draft=req['draft'],
                                            temporary=req['draft'], interactive=True,
                                            draft_cache=draft_cache if req['draft'] else None, timings=timings,
                                            scope=scope, receipt=receipt,
                                            exchange_budget=req.get('exchange_budget', 0),
                                            region=(work / 'region.json') if direct else None,
                                            before_render=submit if direct else None,
                                            output_check=(lambda **kw: _output_check(work, **kw)) if direct else None)
                if not req['draft'] and req.get('verify_cache'):
                    if timings is not None:
                        verifying = time.monotonic()
                    verify_result(work / 'result.exr', req['verify_cache'], scope=scope and scope.get('digest'),
                                  receipt=receipt)
                    if timings is not None:
                        timings['verify_s'] = time.monotonic() - verifying
                        timings['file_bytes'] = (work / 'result.exr').stat().st_size
                result = dict(size=size, captured=token, created=session.created, reused=session.reused)
                if direct:
                    result['scan_seconds'] = time.monotonic() - started
                if timings is not None:
                    result['timings'] = timings
            except _Superseded:
                # The direct scan never modified the captured upstream input.
                # Acknowledge only after any private EXR writer has closed.
                result = dict(superseded=True)
            except Exception as exc:
                traceback.print_exc()
                session.reset()
                draft_cache.clear()
                token = None
                result = dict(error=str(exc) or 'Could not render the film preview')
            publish(work / 'done.json', result)
            last = time.monotonic()
