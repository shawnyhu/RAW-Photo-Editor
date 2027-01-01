# SPDX-License-Identifier: GPL-3.0-or-later
"""Linear Rec.709 exchange with the native film renderer."""
import math
from pathlib import Path
from shutil import disk_usage
from time import monotonic

import numpy as np
import OpenImageIO as oiio


def _flip_rows(pixels):
    """Convert top-down EXR to Blender rows in place, with one small scratch strip."""
    height = len(pixels)
    half = height // 2
    rows = min(half, max(1, (1 << 20) // pixels.strides[0]))
    if not rows:
        return
    scratch = np.empty_like(pixels[:rows])
    for start in range(0, half, rows):
        end = min(start + rows, half)
        top = pixels[start:end]
        bottom = pixels[height - end:height - start]
        scratch[:len(top)] = top
        top[:] = bottom[::-1]
        bottom[:] = scratch[:len(top)][::-1]


def _opaque_image(pixels):
    """Give an isolated CPU compositor its transient float result, without an EXR."""
    import bpy

    height, width, _ = pixels.shape
    if not bpy.app.background or bpy.data.colorspace.working_space != 'Linear Rec.709':
        return None
    try:
        image = bpy.data.images.new('.Film Result', width, height, alpha=True, float_buffer=True)
    except (MemoryError, RuntimeError):
        return None
    keep = False
    try:
        # Every alpha is exactly one. Blender's default straight and premul
        # representations coincide. Reassigning properties reloads the buffer.
        if image.colorspace_settings.name != 'Linear Rec.709' or image.size[:] != (width, height):
            return None
        _flip_rows(pixels)
        image.pixels.foreach_set(pixels.ravel())
        image.update()
        keep = True
        return image
    finally:
        if not keep:
            bpy.data.images.remove(image)


def _window_strips(spec, first, count):
    """Yield local row intervals, limiting each full-width float32 read to 20 MiB."""
    capacity = (20 << 20) // (spec.width * spec.nchannels * 4)
    if not capacity:
        # Even a single scanline would exceed the optional preview budget.
        raise ValueError("Film preview scanline exceeds the temporary buffer limit")
    compression = spec.get_string_attribute('compression').partition(':')[0].lower()
    zipped = compression == 'zip'
    rows = min(capacity, 256 if zipped and spec.width >= 4096 else 128)
    start = 0
    while start < count:
        stop = min(start + rows, count)
        # ZIP chunks start at the data window's first row, even for negative
        # origins. Avoid inflating a shared chunk twice between reads. ZIPS
        # compresses a single row. Very wide panoramas may need sub-chunk reads.
        if zipped and rows >= 16 and stop < count:
            stop -= (first + stop - spec.y) % 16
        yield start, stop
        start = stop


_PAN_ROWS_LIMIT = 32 << 20


def _read_window(reader, spec, tile):
    """Read a padded, bottom-origin rectangle from a top-down Developer EXR."""
    left, bottom, right, top = tile['padded']
    if (tuple(tile['size']) != (spec.width, spec.height) or not 0 <= left < right <= spec.width
            or not 0 <= bottom < top <= spec.height):
        raise ValueError("Film preview window does not match the developed image")
    # Developer EXRs use scanline compression. Keep only the selected columns
    # and limit the temporary full-width strip even for panoramic photographs.
    pixels = np.empty((top-bottom, right-left, spec.nchannels), dtype=np.float32)
    first = spec.y + spec.height - top
    # The first visible crop has to decompress the entire width anyway.
    # Keep a bounded subset of those rows for the immediately following
    # horizontal pan. Neither exposure nor grain may mutate these samples.
    retain, reuse = tile.get('_retain'), tile.get('_reuse')
    spare = _PAN_ROWS_LIMIT
    for start, stop in _window_strips(spec, first, len(pixels)):
        key = first + start, first + stop
        rows = reuse.pop(key, None) if reuse else None
        if rows is None:
            rows = reader.read_scanlines(0, 0, *key, spec.z, 0, spec.nchannels, oiio.FLOAT)
            if rows is None:
                raise OSError(reader.geterror())
            if retain is not None and rows.nbytes <= spare:
                retain[key] = rows
                spare -= rows.nbytes
        pixels[start:stop] = rows[:, left:right]
        del rows
    if reuse:
        reuse.clear()  # Unmatched rows need not survive the next Film call.
    return pixels


def source_id(source):
    """Identify an immutable EXR while a preview worker uses its samples."""
    if not source:
        return None
    try:
        info = Path(source).stat()
    except OSError:
        return None
    return source, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


_OPAQUE_SCAN = 'PhotoEditor:OpaqueFilm'
_STRIP_BYTES = 16 << 20


def _rgb_rows(width):
    # Whole ZIP blocks. The optimized path is restricted to ordinary scanlines.
    return max(16, min(256, (_STRIP_BYTES // (width * 12)) // 16 * 16))


def _read_rgb(reader, spec, before_render=None):
    """Expand a three-channel scanline file directly into the Film input."""
    pixels = np.empty((spec.height, spec.width, 4), dtype=np.float32)
    rows = _rgb_rows(spec.width)
    for y in range(0, spec.height, rows):
        if y and before_render is not None:
            before_render(claim=False)
        stop = min(y + rows, spec.height)
        strip = reader.read_scanlines(0, 0, spec.y+y, spec.y+stop, spec.z, 0, 3, oiio.FLOAT)
        if strip is None:
            raise OSError(reader.geterror())
        pixels[y:stop, :, :3] = strip
        pixels[y:stop, :, 3] = 1.
        del strip
    return pixels


def _quick_exchange(path, width, height, budget):
    # Avoid a second decompression on Blender's UI thread. Keep normal ZIP
    # for small scans, very large images and constrained cache volumes.
    area = width * height
    if not 2_000_000 <= area <= 33_000_000 or width * 12 * 16 > _STRIP_BYTES:
        return False
    # One offset and one scanline header per row, plus a fixed header allowance.
    if area * 12 + height * 16 + 8192 > budget:
        return False
    try:
        return disk_usage(Path(path).parent).free >= (2 << 30) + area * 96
    except OSError:
        return False


def _validate_output(pixels, alpha, *, bounds=None):
    """Restore coverage and validate the native output before publishing anything."""
    # The preview worker can measure the opaque RGB range while validating.
    # Never allocate a frame-sized finiteness mask or reverse the whole scan.
    measure = (bounds is not None and alpha is None and pixels.shape[2] == 4
               and pixels.dtype == np.float32 and pixels.flags.c_contiguous)
    low, high = math.inf, -math.inf
    for y in range(0, len(pixels), 64):
        strip = pixels[y:y + 64]
        if alpha is not None:
            strip[..., :3] *= alpha[y:y + 64]
            strip[..., 3:4] = alpha[y:y + 64]
        elif strip.shape[2] == 4:
            strip[..., 3] = 1
        if not measure:
            if not np.isfinite(strip).all():
                raise RuntimeError("Spektrafilm returned invalid pixels")
            continue
        # min/max propagate NaNs, and either infinity appears at an endpoint.
        lo, hi = float(strip.min()), float(strip.max())
        if not math.isfinite(lo) or not math.isfinite(hi):
            raise RuntimeError("Spektrafilm returned invalid pixels")
        # Only a bound equal to 1 can have come from the alpha channel.
        if lo == 1.:
            lo = min(float(strip[..., i].min()) for i in range(3))
        if hi == 1.:
            hi = max(float(strip[..., i].max()) for i in range(3))
        low, high = min(low, lo), max(high, hi)
        if (lo == 0. or hi == 0.) and np.any(strip.view(np.uint32) == 0x80000000):
            # Preserve the legacy bottom-up reduction order for signed ties.
            measure = False
    if measure:
        bounds[:] = low, high


def _metal_scan(pixels, recipe, engine, timings, output_check):
    """One serial worker, one immutable source, one exact opaque result or a full retry."""
    batch = engine._batch.get()
    if not batch or not batch.preview:
        return None
    if __package__:
        from . import film_tile
    else:
        import film_tile
    height, width = pixels.shape[:2]
    bands = film_tile.metal_bands(recipe, (width, height))
    if not bands:
        return None
    out = np.empty_like(pixels)
    covered = 0
    totals = {}
    for top, bottom, first, stop in bands:
        if top and output_check:
            output_check()
        # _draft marks the native preview session only. Pixels are already
        # linear RGBA at original resolution and exposure has been applied.
        frame = engine.render_rgba(pixels[top:bottom], **recipe, _draft=True,
                                   _tile=(width, height, 0, top))
        if timings is not None:
            sample = {}
            engine.record_metal_timings(sample)
            for key, value in sample.items():
                if key.endswith('_ms'):
                    totals[key] = totals.get(key, 0.) + value
                else:
                    totals[key] = max(totals.get(key, 0), value)
        # MPS kernels can depend on phase. Never blend, publish, or cache
        # differing edges. A fallback consumes the untouched original input.
        if first < covered and not np.array_equal(
                out[first:covered].view(np.uint32), frame[first-top:covered-top].view(np.uint32)):
            if timings is not None:
                timings['band_fallback'] = True
            return None
        out[covered:stop] = frame[covered-top:stop-top]
        del frame
        covered = stop
    if timings is not None:
        timings.update(totals, band_count=len(bands),
                       band_pixels=sum(width * (b-a) for a, b, _, _ in bands),
                       band_peak_pixels=max(width * (b-a) for a, b, _, _ in bands))
    return out


def _render_pixels(source, recipe, *, raw_exposure, draft=False, tile=None, draft_cache=None, timings=None,
                   receipt=None, reuse=False, before_render=None, bounds=None, output_check=None):
    """Keep exposure, alpha handling and validation identical across Film passes."""
    if timings is not None:
        started = monotonic()
    recipe = dict(recipe)
    engine = recipe.pop('engine', 'lite')
    if engine != 'lite':
        raise ValueError(f"Unsupported film engine: {engine}")
    if __package__:
        from . import spektrafilm_engine
    else:
        import spektrafilm_engine

    # One serial preview worker owns one reduced, pre-exposure input. Never
    # use it for a detail crop, the settled scan or the export renderer.
    identity = source_id(source) if draft and tile is None and draft_cache is not None else None
    reader = oiio.ImageInput.open(str(source))
    if reader is None:
        raise OSError(f"Cannot open film input: {oiio.geterror()}")
    try:
        spec = reader.spec()
        if spec.deep or spec.depth != 1:
            raise ValueError("Expected a flat 2D film input")
        spektrafilm_engine.validate_dimensions(spec.width, spec.height)
        channels = tuple(spec.channelnames)
        if channels not in {("R", "G", "B"), ("R", "G", "B", "A")}:
            raise ValueError(f"Expected an RGB or RGBA film input, got {channels}")
        reduced = draft and max(spec.width, spec.height) > 640
        key = (identity, spec.width, spec.height, channels) if identity and reduced else None
        cached = draft_cache.get(key) if key else None
        if (receipt is not None and not draft and tile is None and len(channels) == 3
                and not spec.tile_width and spec.width * spec.height >= 2_000_000
                and spec.width * 12 * 16 <= _STRIP_BYTES):
            pixels = _read_rgb(reader, spec, before_render)
            if timings is not None:
                timings['rgb_strip_bytes'] = _rgb_rows(spec.width) * spec.width * 12
        elif cached is None:
            pixels = reader.read_image(format=oiio.FLOAT) if tile is None else _read_window(reader, spec, tile)
            if pixels is None:
                raise OSError(reader.geterror())
        else:
            pixels = cached.copy()  # EV and unpremultiplication modify the working array.
    finally:
        reader.close()

    if reduced and cached is None:
        # Downsample associated colors and coverage together before unpremultiplying.
        # The preview worker sends the original domain alongside this temporary file.
        scale = 640 / max(spec.width, spec.height)
        w, h = (max(1, round(x * scale)) for x in (spec.width, spec.height))
        result = oiio.ImageBufAlgo.resize(oiio.ImageBuf(pixels), filtername='triangle',
                                          roi=oiio.ROI(0, w, 0, h))
        if result.has_error:
            raise RuntimeError(result.geterror())
        pixels = result.get_pixels(oiio.FLOAT)
        del result
    if key:
        if source_id(source) != identity:
            draft_cache.clear()
            raise OSError('Film input changed while preparing the draft')
        if cached is None:
            draft_cache.clear()
            # At most 640 × 640 × 4 float32 channels, independent of sensor size.
            draft_cache[key] = pixels.copy()
    if reduced:
        recipe['_draft'] = True
    domain = spec.width, spec.height
    if raw_exposure:
        # Match the compositor Exposure node in the working space. Alpha is unchanged.
        pixels[..., :3] *= np.float32(2.0 ** raw_exposure)
    # Release the RGB input before the native call allocates its output. Keep
    # only coverage for transparent images, never a view into the source frame.
    # Check coverage in strips to avoid allocating a frame-sized boolean mask.
    rows = 64
    alpha = None
    if len(channels) == 3:
        if pixels.shape[-1] == 3:
            rgba = np.empty((*pixels.shape[:2], 4), dtype=np.float32)
            rgba[..., :3] = pixels
            rgba[..., 3] = 1
            pixels = rgba
            del rgba
    elif not all((pixels[y:y + rows, :, 3] == 1).all() for y in range(0, len(pixels), rows)):
        if tile is None and raw_exposure is not None and not np.any(pixels[..., 3]):
            raise ValueError('Decoded RAW film input is fully transparent')
        alpha = pixels[..., 3:4].copy()
        for y in range(0, len(pixels), rows):
            rgb = pixels[y:y + rows, :, :3]
            coverage = alpha[y:y + rows]
            np.divide(rgb, coverage, out=rgb, where=coverage != 0)
            rgb[coverage[..., 0] == 0] = 0
            pixels[y:y + rows, :, 3] = 1
        del rgb, coverage
    if timings is not None:
        native_start = monotonic()
        timings.update(input_s=native_start-started, draft_hit=cached is not None)
    result = None
    if not draft and tile is None and alpha is None and (receipt is not None or reuse):
        if __package__:
            from . import film_reuse
        else:
            import film_reuse
        if receipt is not None:
            if before_render is not None:
                before_render(claim=False)
            film_reuse.identify(receipt, pixels, recipe, spektrafilm_engine, timings)
        elif reuse:
            batch = spektrafilm_engine._batch.get()
            if batch and not batch.preview and batch.scans:
                result = film_reuse.read(batch.scans, pixels, recipe, spektrafilm_engine)
                if result is not None:
                    batch.scan_hits += 1
    if timings is not None and receipt is not None:
        identified = monotonic()
        timings['identify_s'] = identified - native_start
        native_start = identified
    if before_render is not None:
        before_render(claim=True)
    if (before_render is not None and receipt is not None and result is None
            and alpha is None and not draft and tile is None and not reuse
            and 16_000_000 < spec.width * spec.height <= 33_000_000):
        result = _metal_scan(pixels, recipe, spektrafilm_engine, timings, output_check)
    pixels = result if result is not None else spektrafilm_engine.render_rgba(pixels, **recipe)
    if timings is not None:
        timings['renderer_s'] = monotonic()-native_start
        if result is None:  # Reusing an EXR must not report a previous GPU command.
            spektrafilm_engine.record_metal_timings(timings)
    del result
    if len(channels) == 3 and raw_exposure is None:
        pixels = pixels[..., :3]
    _validate_output(pixels, alpha, bounds=bounds)
    return pixels, domain, alpha is None


def _write_scope(scope, destination, pixels, *, bounds=None, measured=None):
    if __package__:
        from . import film_scope
    else:
        import film_scope
    try:
        path = Path(destination).with_suffix('.rgb')
        if measured:
            scope['digest'] = film_scope.write_opaque(path, pixels, measured)
        else:
            scope['digest'] = film_scope.write(path, pixels, bounds=bounds)
    except (MemoryError, OSError, ValueError, OverflowError, RuntimeError):
        pass  # Optional. The host can always sample the loaded image.


def process(source, destination, recipe, *, temporary=False, raw_exposure=None, draft=False, memory=False,
            released_pixels=0, interactive=False, draft_cache=None, timings=None, scope=None,
            receipt=None, exchange_budget=0, before_render=None, region=None, output_check=None):
    """Return the file domain, or a caller-owned temporary Blender image when requested."""
    measured = [] if scope is not None and interactive and not temporary and not draft else None
    pixels, domain, opaque = _render_pixels(source, recipe, raw_exposure=raw_exposure, draft=draft,
                                            draft_cache=draft_cache, timings=timings,
                                            receipt=receipt if interactive and not temporary else None,
                                            reuse=memory and temporary and not interactive,
                                            before_render=before_render, bounds=measured, output_check=output_check)
    if output_check:
        # Announce this only after validated native pixels have returned.
        # The host can now retire the output without losing the GPU session.
        output_check(ready=True)
    height, width, count = pixels.shape
    if (region is not None and interactive and receipt is not None and not draft and not temporary
            and count == 4 and opaque):
        try:
            if region.is_file():
                if __package__:
                    from . import film_session
                else:
                    import film_session
                # Auto needs the exact whole-frame extrema, but does not need
                # to wait for histogram samples, their digest or the scope file.
                bounds = measured or []
                if not bounds and scope is not None:
                    _write_scope(scope, destination, pixels, bounds=bounds)
                    scope = None
                if timings is not None:
                    start = monotonic()
                area = film_session._publish_region(region, pixels, bounds)
                if timings is not None and area:
                    timings.update(region_pixels=area, region_s=monotonic() - start)
        except Exception:
            pass  # Optional, including a late pan or a disappearing work folder.
    if output_check:
        output_check()
    if timings is not None:
        writing = monotonic()
    # A large result may replace one released float decode of at least the
    # same dimensions in pixels. Never extend the allowance beyond 33 MP.
    limit = max(16_000_000, min(released_pixels, 33_000_000))
    if (memory and temporary and not draft and count == 4 and opaque
            and width * height <= limit):
        image = _opaque_image(pixels)
        if image is not None:
            return image

    # The native result is still straight float32 with A exactly 1. Only
    # verified opaque interactive scans may use implicit unit coverage.
    compact = (interactive and not temporary and not draft and receipt is not None
               and opaque and count == 4 and _quick_exchange(destination, width, height, exchange_budget))
    spec = oiio.ImageSpec(width, height, 3 if compact else count, oiio.FLOAT)
    spec.attribute("oiio:ColorSpace", "Linear Rec.709")
    if compact:
        spec.attribute(_OPAQUE_SCAN, 1)
        receipt['uncompressed_rgb'] = True
    spec.attribute("compression", "none" if temporary or compact else "zip:1" if interactive else "zip")
    writer = oiio.ImageOutput.create(str(destination))
    if writer is None or not writer.open(str(destination), spec):
        raise OSError(f"Cannot open film output: {writer.geterror() if writer else oiio.geterror()}")
    try:
        if compact:
            rows = _rgb_rows(width)
            for y in range(0, height, rows):
                if y and output_check:
                    output_check()
                stop = min(y + rows, height)
                if not writer.write_scanlines(y, stop, 0, np.ascontiguousarray(pixels[y:stop, :, :3])):
                    raise OSError(writer.geterror())
        elif not writer.write_image(pixels):
            raise OSError(writer.geterror())
    except BaseException:
        # A partial EXR can report a close error. Preserve the original
        # cancellation so the worker never resets a healthy renderer.
        try:
            writer.close()
        except Exception:
            pass
        raise
    if not writer.close():
        raise OSError(f"Cannot finish {Path(destination).name}: {writer.geterror()}")
    if output_check:
        output_check()
    if timings is not None:
        timings['write_s'] = monotonic()-writing
        timings['stored_channels'] = spec.nchannels
    if scope is not None and interactive and not draft and opaque and count == 4:
        _write_scope(scope, destination, pixels, measured=measured)
        if output_check:
            output_check()
    return domain
