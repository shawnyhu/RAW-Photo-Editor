# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared RGB levels and whole-frame measurements, independent of Blender."""
from dataclasses import dataclass
import math

import numpy as np


ALPHA_EPSILON = 1e-6
_BLOCK_PIXELS = 262144


@dataclass(frozen=True)
class LevelSample:
    low: float
    high: float
    values: np.ndarray
    width: int
    height: int
    count: int
    rgb: np.ndarray | None = None


def _rgba(pixels):
    array = np.asarray(pixels)
    if array.ndim != 3 or array.shape[2] != 4 or not array.shape[0] or not array.shape[1]:
        raise ValueError('Levels requires a non-empty RGBA image')
    return array


def points(black, white):
    """Validate the values the compositor can actually store as float32."""
    if not math.isfinite(black) or not math.isfinite(white):
        raise ValueError('Black and white points must be finite')
    limit = np.finfo(np.float32).max
    if abs(black) > limit or abs(white) > limit:
        raise ValueError('Black and white points exceed the supported range')
    black, white = float(np.float32(black)), float(np.float32(white))
    if white <= black:
        raise ValueError('The white point must be above the black point')
    if white - black > limit:
        raise ValueError('The levels range exceeds the supported range')
    return black, white


def even_points(black, white):
    """Return five evenly spaced handles without rounding the inner samples.

    Very narrow legacy ranges may have fewer than five distinct float32
    samples. The linear renderer only needs their two original endpoints.
    """
    points(black, white)
    black, white = float(black), float(white)
    step = (white - black) * .25
    return black, black + step, black + 2*step, black + 3*step, white


def validate_handles(values):
    """Validate and quantize a manual curve before changing any node settings."""
    values = tuple(float(v) for v in values)
    if len(values) != 5:
        raise ValueError('Levels requires five input points')
    black, white = points(values[0], values[-1])
    if not all(a < b for a, b in zip(values, values[1:])):
        raise ValueError('The five input points must be strictly increasing')
    linear = even_points(black, white)
    # RNA round-trips each handle independently. An evenly spaced range
    # must keep the historical single divide even after a numeric UI edit.
    tolerance = (white - black) * (2 * np.finfo(np.float32).eps)
    expected = even_points(values[0], values[-1])
    if all(abs(a - b) <= tolerance for a, b in zip(values, expected)):
        return linear
    rounded = tuple(float(v) for v in np.asarray(values, dtype=np.float32))
    if not all(a < b for a, b in zip(rounded, rounded[1:])):
        raise ValueError('The input points are too close together for the compositor')
    if rounded == tuple(np.asarray(linear, dtype=np.float32)):
        return linear
    return rounded


def map_values(values, points):
    """Map straight RGB samples through the same clamped intervals as the compositor."""
    return np.interp(values, validate_handles(points), (0., .25, .5, .75, 1.))


def auto_points(low, high):
    """Stretch the visible 0–1 interval without lifting black or pulling white down.

    Negative film/grain values and scene-linear highlights above one are outside
    the target display interval. Including them as endpoints normalizes HDR and
    compresses visible contrast. Manual levels may still use an arbitrary range.
    """
    if not math.isfinite(low) or not math.isfinite(high):
        return None
    black, white = max(0., min(1., low)), max(0., min(1., high))
    return (black, white) if white > black else None


def _opaque_bounds(block):
    """Return exact RGB extrema for a finite, opaque float32 block."""
    if block.dtype != np.float32 or not np.all(block[:, 3] == 1.):
        return None
    # A contiguous reduction includes alpha. It can only change a bound
    # that came out exactly 1, in which case measure that end in RGB alone.
    low, high = float(block.min()), float(block.max())
    if not math.isfinite(low) or not math.isfinite(high):
        return None
    if low == 1.:
        low = min(float(block[:, i].min()) for i in range(3))
    if high == 1.:
        high = max(float(block[:, i].max()) for i in range(3))
    # Reordering tied extrema can change the sign of a zero. Keep the
    # original masked reduction if there is any such ambiguity.
    if (low == 0. or high == 0.) and np.any(block.view(np.uint32) == 0x80000000):
        return None
    return low, high


def _blocks(rgba):
    """Preserve flat block boundaries even for bottom-up, strided inputs."""
    height, width = rgba.shape[:2]
    end = width * height
    pixels = rgba.reshape(-1, 4) if rgba.flags.c_contiguous else None
    for start in range(0, end, _BLOCK_PIXELS):
        stop = min(start + _BLOCK_PIXELS, end)
        if pixels is not None:
            yield start, pixels[start:stop]
            continue
        first, x = divmod(start, width)
        last, y = divmod(stop - 1, width)
        if first == last:
            yield start, rgba[first, x:y+1]
        else:
            # Copy only the current block. Reversing the whole image before
            # flattening would duplicate the worker's full float scan.
            block = np.empty((stop - start, 4), dtype=rgba.dtype)
            block[:width-x] = rgba[first, x:]
            block[-y-1:] = rgba[last, :y+1]
            if last > first + 1:
                block[width-x:-y-1].reshape(-1, width, 4)[:] = rgba[first+1:last]
            yield start, block


def analyze(rgba, max_values=1_000_000, *, flip_y=False):
    """Measure every visible finite channel; sample only the histogram payload.

    Input is scene-linear premultiplied RGBA. A common RGB range preserves the
    channel relationship; no individual channel receives its own endpoints.
    flip_y matches a top-down Film scan to Blender's bottom-up pixel order.
    """
    rgba = _rgba(rgba)
    if max_values is not None and max_values < 1:
        raise ValueError('The histogram sample limit must be positive')
    height, width = rgba.shape[:2]
    # Sample complete pixels, so a stride divisible by three cannot select a
    # single channel throughout the photograph. The limit counts channels.
    limit = min(1_000_000, int(max_values)) if max_values is not None else 1_000_000
    step = max(1, math.ceil(width * height / max(1, limit // 3)))
    low, high, count = math.inf, -math.inf, 0
    histogram = []
    for start, block in _blocks(rgba[::-1] if flip_y else rgba):
        offset = (-start) % step
        bounds = _opaque_bounds(block)
        if bounds is not None:
            low, high = min(low, bounds[0]), max(high, bounds[1])
            count += 3 * len(block)
            # Don't retain a temporary block through a slice of its samples.
            histogram.append(block[offset::step, :3].copy())
            continue
        alpha = block[:, 3]
        visible = np.isfinite(alpha) & (alpha > ALPHA_EPSILON)
        # Keep memory bounded even when the source is a full-resolution RAW.
        rgb = np.zeros((len(block), 3), dtype=np.float32)
        with np.errstate(over='ignore', invalid='ignore', divide='ignore'):
            np.divide(block[:, :3], alpha[:, None], out=rgb, where=visible[:, None])
        valid = visible[:, None] & np.isfinite(rgb)
        size = int(np.count_nonzero(valid))
        if size:
            low = min(low, float(np.min(rgb, where=valid, initial=np.inf)))
            high = max(high, float(np.max(rgb, where=valid, initial=-np.inf)))
            count += size
        keep = visible[offset::step]
        if np.any(keep):
            histogram.append(rgb[offset::step][keep])
    if not count:
        raise ValueError('The image has no visible finite RGB values to measure')
    rgb = np.concatenate(histogram) if histogram else np.empty((0, 3), dtype=np.float32)
    # Keep the legacy scalar distribution as a view of the same samples.
    # On damaged pixels retain finite channels in it, but no partial triplets.
    finite = np.isfinite(rgb)
    if finite.all():
        values = rgb.ravel()
    else:
        values = rgb[finite]
        rgb = rgb[finite.all(axis=1)]
    if limit < 3:
        values, rgb = values[:limit], rgb[:0]
    return LevelSample(low, high, values, width, height, count, rgb)


def samples(rgba, max_values=1_000_000):
    """Return bounded straight-RGB histogram samples from premultiplied RGBA."""
    return analyze(rgba, max_values=max_values).values


def apply(rgba, black, white):
    """Apply one shared RGB range, clamp to 0–1, and preserve source alpha."""
    rgba = _rgba(rgba)
    black, white = points(black, white)
    result = np.array(rgba, dtype=np.float32, copy=True)
    alpha = result[..., 3:4]
    rgb = result[..., :3]
    with np.errstate(over='ignore', invalid='ignore', divide='ignore'):
        np.divide(rgb, alpha, out=rgb, where=alpha != 0)
        rgb[alpha[..., 0] == 0] = 0
        rgb -= np.float32(black)
        rgb /= np.float32(white - black)
        np.clip(rgb, 0, 1, out=rgb)
        rgb *= alpha
    return result
