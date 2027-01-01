# SPDX-License-Identifier: GPL-3.0-or-later
"""Import developed photos as upright, scene-linear Rec.709 with straight alpha.

This module is shared by Blender and the standalone decode worker. Keep the
format checks usable in the UI without loading the pixel processing libraries.
"""
from contextlib import contextmanager
from pathlib import Path


JPEG_EXTENSIONS = frozenset({'.jpg', '.jpeg', '.jpe', '.jfif'})
EXTENSIONS = JPEG_EXTENSIONS | {'.png', '.tif', '.tiff', '.bmp', '.webp'}


def is_raster(path):
    return Path(path).suffix.lower() in EXTENSIONS


@contextmanager
def _color_decoder(spec, grayscale):
    import numpy as np
    import OpenImageIO as oiio
    if __package__:
        from . import input_icc, lut
    else:
        import input_icc
        import lut

    profile = spec.getattribute('ICCProfile')
    if profile is not None:
        data = bytes(profile)
        size = int.from_bytes(data[:4], 'big')
        if (not 132 <= size <= len(data) or data[36:40] != b'acsp'
                or data[8] not in (2, 4) or data[20:24] not in (b'XYZ ', b'Lab ')):
            raise ValueError("Invalid or unsupported embedded ICC profile")
        gray = data[16:20] == b'GRAY'
        if (gray and not grayscale) or data[16:20] not in (b'GRAY', b'RGB '):
            raise ValueError("Expected a matching RGB or grayscale ICC profile")
        with input_icc._open_profile(data[:size], gray=gray) as convert:
            if grayscale and not gray:
                # Some JPEG writers retain the original RGB profile on grayscale images.
                def expand(samples):
                    return convert(np.repeat(samples, 3, axis=-1))

                yield expand, 'Embedded RGB ICC', oiio.FLOAT
            else:
                yield convert, 'Embedded Gray ICC' if gray else 'Embedded RGB ICC', oiio.FLOAT
        return

    colorspace = spec.get_string_attribute('oiio:ColorSpace').lower()
    gamma = spec.get_float_attribute('oiio:Gamma', 0.0)
    # Untagged floating-point TIFFs commonly hold scene-linear HDR pixels.
    if colorspace in {'linear', 'linear rec.709', 'lin_rec709_scene'} or (
            not colorspace and str(spec.format) in {'half', 'float', 'double'}):
        yield lambda samples: samples, 'Linear Rec.709', oiio.FLOAT
        return
    if 0.0 < gamma <= 10.0 and 'srgb' not in colorspace:
        def decode(samples):
            return np.maximum(samples, 0) ** gamma

        name = f'Gamma {gamma:g}'
    else:
        decode, name = lut._srgb_decode, 'sRGB'

    if spec.alpha_channel < 0 and (spec.format == oiio.UINT8 or spec.format == oiio.UINT16):
        # Every integer code gets its own float32 value. This avoids a power
        # per channel per pixel without approximating the transfer function.
        count = 256 if spec.format == oiio.UINT8 else 65536
        table = decode(np.linspace(0, 1, count, dtype=np.float32))
        yield lambda samples: np.take(table, samples, mode='clip'), name, spec.format
    else:
        yield decode, name, oiio.FLOAT


def _orient(pixels, orientation):
    # EXIF defines the location of the first row and column in the displayed image.
    if orientation in (5, 6, 7, 8):
        pixels = pixels.transpose(1, 0, 2)
    if orientation in (2, 3, 6, 7):
        pixels = pixels[:, ::-1]
    if orientation in (3, 4, 7, 8):
        pixels = pixels[::-1]
    return pixels


def _dimensions(width, height, longest, percent):
    if longest and max(width, height) > longest:
        scale = longest / max(width, height)
        width, height = max(1, round(width * scale)), max(1, round(height * scale))
    scale = min(1.0, percent / 100)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _normalized(codes):
    """Match OIIO's unsigned-to-float conversion, including its rounding."""
    import numpy as np
    return np.multiply(codes, np.float32(1 / np.iinfo(codes.dtype).max), dtype=np.float32)


def _rgb_codes(pixels):
    """Pack three unsigned bytes into a distinct 24-bit color index."""
    import numpy as np
    result = pixels[..., 0].astype(np.uint32)
    result <<= 8
    result |= pixels[..., 1]
    result <<= 8
    result |= pixels[..., 2]
    return result


def _icc_palette(pixels, transform):
    """Evaluate the embedded profile once per distinct RGB code, without interpolation."""
    import numpy as np
    h, w = pixels.shape[:2]
    if pixels.dtype != np.uint8 or w * h < 6_000_000:
        return None
    # High-entropy images benefit from a direct CMS transform. Test several
    # regions before allocating the 64 MiB index, then cap the color table too.
    sample = _rgb_codes(pixels[::max(1, h // 256), ::max(1, w // 512)])
    if np.unique(sample).size > .85 * sample.size:
        return None
    index = np.zeros(1 << 24, dtype=np.uint32)
    lines = max(1, 524_288 // w)
    for start in range(0, h, lines):
        index[_rgb_codes(pixels[start:start + lines])] = 1
    count = np.count_nonzero(index)
    if count > min(w * h // 5, 1_500_000):
        return None
    ids = np.flatnonzero(index).astype(np.uint32)
    index[ids] = np.arange(count, dtype=np.uint32)
    table = np.empty((count, 3), dtype=np.float32)
    for start in range(0, count, 131_072):
        items = ids[start:start + 131_072]
        rgb = np.empty((len(items), 3), dtype=np.uint8)
        rgb[:, 0], rgb[:, 1], rgb[:, 2] = items >> 16, items >> 8, items
        table[start:start + len(items)] = transform(_normalized(rgb))
    if not np.isfinite(table).all():
        raise ValueError("Non-finite photo samples")

    def lookup(samples):
        return np.take(table, index[_rgb_codes(samples)], axis=0, mode='clip')

    return lookup


class _EncodedRGB:
    """Retain native codes until sampling, filtering or writing a strip."""

    def __init__(self, pixels, spec, lookup):
        self.pixels = pixels
        self.shape = pixels.shape
        self.spec = spec
        self.lookup = lookup

    def __getitem__(self, key):
        # WB and film metering sample sparse positions in the full-size photo.
        # Each strip has its own ICC transform, never shared across threads.
        import numpy as np
        import OpenImageIO as oiio
        samples = self.pixels[key]
        if self.lookup is not None:
            return self.lookup(samples)
        with _color_decoder(self.spec, False) as (convert, _, fmt):
            if fmt == oiio.FLOAT:
                samples = _normalized(samples)
            linear = convert(samples)
            if not np.isfinite(linear).all():
                raise ValueError("Non-finite photo samples")
            return linear


def _strips(pixels, h):
    """Yield overlapping strips with the complete triangle filter footprint."""
    import sys
    height, width = pixels.shape[:2]
    parallel = 'bpy' not in sys.modules and isinstance(pixels, _EncodedRGB) and width * height >= 4_000_000
    workers = 3 if parallel and pixels.lookup is None else 1
    budget = 524_288 if workers == 3 else 1_048_576
    step = max(1, budget * h // (width * height))
    margin = (height + h - 1) // h + 2

    def strip(y):
        end = min(h, y + step)
        top = max(0, y * height // h - margin)
        bottom = min(height, (end * height + h - 1) // h + margin)
        return y, end, top, pixels[top:bottom]

    if not parallel:
        yield from map(strip, range(0, h, step))
        return

    # Only in the isolated decoder. Bound both queued work and memory while
    # overlapping code conversion with the previous strip's resize.
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = deque()
        for y in range(0, h, step):
            pending.append(pool.submit(strip, y))
            if len(pending) == max(2, workers):
                yield pending.popleft().result()
        for future in pending:
            yield future.result()


def resize(pixels, longest=None, percent=100):
    """Filter in premultiplied linear light, keeping source and result straight."""
    height, width = pixels.shape[:2]
    w, h = _dimensions(width, height, longest, percent)
    if (w, h) == (width, height):
        return pixels[:] if isinstance(pixels, _EncodedRGB) else pixels
    return resize_strips(pixels, w, h)


def resize_strips(pixels, w, h, *, convert=None):
    """Filter floating-point strips. An optional converter can skip all-zero strips."""
    import OpenImageIO as oiio

    height, width, channels = pixels.shape
    # Keep the original image coordinates. The triangle filter then uses
    # exactly the same source samples and weights as a full-frame resize.
    result = oiio.ImageBuf(oiio.ImageSpec(w, h, channels, oiio.FLOAT), convert is not None)
    for y, end, top, strip in _strips(pixels, h):
        if convert is not None:
            strip = convert(strip)
            if strip is None:
                continue
        image = oiio.ImageBuf(strip)
        image.set_origin(0, top, 0)
        image.set_full(0, width, 0, height, 0, 1)
        if channels == 4 and not oiio.ImageBufAlgo.premult(image, image):
            raise ValueError(image.geterror())
        roi = oiio.ROI(0, w, y, end, 0, 1, 0, channels)
        if not oiio.ImageBufAlgo.resize(result, image, filtername='triangle', roi=roi):
            raise ValueError(result.geterror())
    if channels == 4 and not oiio.ImageBufAlgo.unpremult(result, result):
        raise ValueError(result.geterror())
    return result.get_pixels(oiio.FLOAT)


def _decode(path, *, thumbnail_limit=None, for_resize=False, prefetch=False, idle_jpeg_pixels=None):
    import numpy as np
    import OpenImageIO as oiio

    if not is_raster(path):
        raise ValueError("Unsupported photo extension")
    config = oiio.ImageSpec()
    # Avoid losing precision to an integer premultiply before linearization.
    config.attribute('oiio:UnassociatedAlpha', 1)
    source = oiio.ImageInput.open(str(path), config)
    if not source:
        raise ValueError(oiio.geterror() or "Could not open photo")
    try:
        fmt = source.format_name()
        if fmt not in {'jpeg', 'png', 'tiff', 'bmp', 'webp'}:
            raise ValueError("Unsupported photo format")
        spec = source.spec()
        w, h, n = spec.width, spec.height, spec.nchannels
        if min(w, h) < 1 or w * h > 256_000_000 or spec.depth != 1 or spec.deep:
            raise ValueError("Invalid or excessive photo dimensions")
        # Limit speculative work before allocating any full-size RGB buffers.
        # Opening the photo explicitly always uses the normal decoder limits.
        if prefetch and (w * h > 24_000_000 or fmt != 'jpeg' or n != 3 or spec.format != oiio.UINT8):
            raise ValueError("Photo outside the Gallery read-ahead budget")
        # Use the opened header, not a rounded proxy estimate or the suffix.
        # This path relies on retaining 8-bit RGB codes until strip conversion.
        if idle_jpeg_pixels is not None and (w * h > idle_jpeg_pixels or fmt != 'jpeg' or n != 3
                                              or spec.format != oiio.UINT8):
            raise ValueError("Photo outside the idle JPEG budget")
        alpha = spec.alpha_channel >= 0
        if n - int(alpha) not in (1, 3) or (alpha and spec.alpha_channel != n - 1):
            raise ValueError("Expected RGB or grayscale with optional alpha")
        associated = alpha and fmt != 'bmp' and not spec.get_int_attribute('oiio:UnassociatedAlpha', 0)
        # Only gallery thumbnails can skip samples. Preview and export always
        # use every source pixel. Bound the extra color conversion work per strip.
        step = max(1, max(w, h) // (4 * thumbnail_limit)) if thumbnail_limit else 1
        tile = spec.tile_height or 1
        lines = max(1, 262_144 // (w * tile)) * tile
        integer = spec.format == oiio.UINT8 or spec.format == oiio.UINT16
        encoded = for_resize and integer and n == 3
        dtype = np.uint8 if spec.format == oiio.UINT8 else np.uint16
        shape = ((h + step - 1) // step, (w + step - 1) // step, 3 + int(alpha))
        # A JPEG worker needs the native RGB array anyway. Use the decoder's
        # returned array directly instead of copying every scanline twice.
        if encoded and fmt == 'jpeg':
            with _color_decoder(spec, False) as (convert, name, sample_format):
                result = source.read_image(format=spec.format)
                if result is None or source.has_error:
                    raise ValueError(source.geterror() or "Cannot read JPEG pixels")
                lookup = convert if sample_format != oiio.FLOAT else None
                if spec.getattribute('ICCProfile') is not None:
                    lookup = _icc_palette(result, convert)
            result = _orient(result, spec.get_int_attribute('Orientation', 1))
            return _EncodedRGB(result, oiio.ImageSpec(spec), lookup), f'JPEG · {name}'
        result = np.empty(shape, dtype if encoded else np.float32)
        with _color_decoder(spec, n <= 2) as (convert, name, sample_format):
            lookup = convert if sample_format != oiio.FLOAT else None
            # For ICC thumbnails, discard unused pixels before normalizing.
            normalize = step > 1 and integer and sample_format == oiio.FLOAT
            if encoded or normalize:
                sample_format = spec.format
            for start in range(0, h, lines):
                y, end = spec.y + start, spec.y + min(start + lines, h)
                if spec.tile_width:
                    samples = source.read_tiles(0, 0, spec.x, spec.x + w, y, end, spec.z, spec.z + 1,
                                                0, n, sample_format)
                else:
                    samples = source.read_scanlines(0, 0, y, end, spec.z, 0, n, sample_format)
                if samples is None or source.has_error:
                    raise ValueError(source.geterror() or "Cannot read photo pixels")
                samples = samples[(-start) % step::step, ::step]
                if not len(samples):
                    continue
                row = (start + step - 1) // step
                dest = result[row:row + len(samples)]
                if encoded:
                    dest[:] = samples
                    continue
                if normalize:
                    samples = _normalized(samples)
                colors = samples[..., :n - int(alpha)]
                if alpha:
                    a = dest[..., 3:]
                    np.clip(samples[..., -1:], 0, 1, out=a)
                    if associated:
                        np.divide(colors, a, out=colors, where=a > 0)
                        colors[a[..., 0] == 0] = 0
                dest[..., :3] = convert(colors)
                if not np.isfinite(dest).all():
                    raise ValueError("Non-finite photo samples")
        orientation = spec.get_int_attribute('Orientation', 1)
        result = _orient(result, orientation)
        if encoded:
            result = _EncodedRGB(result, oiio.ImageSpec(spec), lookup)
        return result, f'{fmt.upper()} · {name}'
    finally:
        source.close()


def read(path, *, longest=None, percent=100, for_resize=False, prefetch=False, idle_jpeg_pixels=None):
    """Return (linear RGB[A], input name). Deferred sources support strip indexing."""
    if idle_jpeg_pixels is not None and (not for_resize or Path(path).suffix.lower() not in JPEG_EXTENSIONS):
        raise ValueError("Expected an encoded idle JPEG source")
    if for_resize:
        return _decode(path, for_resize=True, prefetch=prefetch, idle_jpeg_pixels=idle_jpeg_pixels)
    pixels, name = _decode(path, for_resize=bool(longest or percent != 100), prefetch=prefetch)
    return resize(pixels, longest, percent), name


def thumbnail(path, limit=320):
    """Return an upright, black-composited sRGB thumbnail for the JPEG cache."""
    import numpy as np
    if __package__:
        from . import lut
    else:
        import lut

    pixels, _ = _decode(path, thumbnail_limit=limit)
    pixels = resize(pixels, limit)
    rgb = pixels[..., :3]
    if pixels.shape[2] == 4:
        rgb *= pixels[..., 3:]
    return np.rint(255 * lut._srgb_encode(np.clip(rgb, 0, 1))).astype(np.uint8)
