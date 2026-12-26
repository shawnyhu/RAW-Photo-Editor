# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene-linear matrix metering. Only the resulting scalar EV reaches the compositor."""
from functools import lru_cache
import math
from typing import NamedTuple

import numpy as np


class Reading(NamedTuple):
    ev: float
    faces: int
    basis: str


def _ramp(x, low, high):
    t = np.clip((x-low) / (high-low), 0., 1.)
    return t*t*(3.-2.*t)


def _band(values, low, high):
    """Average a rank interval so a small change in highlight area cannot flip the meter."""
    start = int(len(values)*low)
    end = max(start+1, int(len(values)*high))
    return np.partition(values, (start, end-1))[start:end]


def _matrix(log_y, valid, rgb):
    """Measure up to 96 zones. Weight detail and local contrast, discount deep noise."""
    height, width = valid.shape
    rows, cols = (8, 12) if width >= height else (12, 8)
    rows, cols = min(rows, height), min(cols, width)
    index = ((np.arange(height)*rows//height)[:, None]*cols + np.arange(width)*cols//width)[valid]
    n = rows*cols
    count = np.bincount(index, minlength=n)

    def average(values):
        return np.bincount(index, weights=values, minlength=n) / np.maximum(count, 1)

    lo, hi = _band(log_y, .01, .05).mean(), _band(log_y, .95, .99).mean()
    clipped = np.clip(log_y, lo, hi)
    mean = average(clipped)
    detail = np.sqrt(np.maximum(0., average(clipped*clipped) - mean*mean))
    # Compare each zone to its immediate neighbours. Empty regions carry no vote.
    grid = np.pad(mean.reshape(rows, cols), 1, mode='edge')
    occupied = np.pad((count > 0).reshape(rows, cols), 1, mode='edge')
    neighbour = np.zeros(n)
    weight = np.zeros(n)
    for y, x in ((0, 1), (1, 0), (2, 1), (1, 2)):
        region = np.s_[y:y+rows, x:x+cols]
        neighbour += (grid[region] * occupied[region]).ravel()
        weight += occupied[region].ravel()
    contrast = np.abs(mean - neighbour / np.maximum(1, weight))
    color = average(np.ptp(rgb, axis=1) / np.maximum(1e-5, np.max(rgb, axis=1)))
    salience = (.45*_ramp(detail, .12, 1.2) + .35*_ramp(contrast, .25, 1.8)
                + .20*_ramp(color, .12, .7))
    y, x = np.divmod(np.arange(n), cols)
    radius = ((x+.5)/cols-.5)**2 + ((y+.5)/rows-.5)**2
    spatial = .7 + .3*np.exp(-radius/.12)
    # A large plain sky should not dominate a smaller textured foreground.
    reliability = .25 + .75*_ramp(mean, -9., -5.5)
    weights = count * spatial * reliability * (1. + 3.5*salience)
    return float(np.average(mean, weights=weights))


def _portraits(rgb, valid, y, adaptation):
    """Return face luminance and relative influence. No geometry is persisted."""
    if __package__:
        from . import portrait_faces, portrait_mask
    else:
        import portrait_faces, portrait_mask
    scaled = np.clip(rgb * 2.**float(np.clip(adaptation, -1., 2.)), 0., 1.)
    srgb = np.where(scaled < .0031308, scaled*12.92, 1.055*np.power(scaled, 1/2.4)-.055)
    h, w = valid.shape
    faces = portrait_faces.detect_faces(srgb.astype(np.float32),
                                         portrait_mask._session('face_detection_yunet_2026may.onnx'),
                                         portrait_mask._session('face_mesh.onnx'))
    regions = []
    for person in portrait_faces.describe_faces(h, w, faces):
        region = portrait_faces.face_region(h, w, person)
        if region is None:
            continue
        roi, mask = region
        values = y[roi][valid[roi] & (mask > .75)]
        # A crowd can contain many small, individually confirmed face ovals.
        if values.size >= max(24, .00009*h*w):
            regions.append((float(np.percentile(values, 55)), math.sqrt(values.size/(h*w))))
    return regions


def measure(samples, *, detect=True):
    """Estimate a single exposure, preserving scene key and allowing intentional highlights."""
    image = np.asarray(samples, dtype=np.float32)
    rgb = image[..., :3]
    valid = np.isfinite(rgb).all(axis=-1)
    if image.shape[2] >= 4:
        valid &= image[..., 3] > 0
    rgb = np.where(valid[..., None], rgb, 0.)
    y = rgb @ np.array((.2126, .7152, .0722), np.float32)
    valid &= np.isfinite(y) & (y > 1e-8)
    if not valid.any():
        return Reading(0., 0, 'No usable light')
    pixels = rgb[valid].astype(np.float64)
    logs = np.log2(y[valid].astype(np.float64))
    q25, mid, q90, q98 = (_band(logs, a, b).mean() for a, b in (
        (.20, .30), (.43, .57), (.85, .95), (.95, .996)))
    center = _matrix(logs, valid, pixels)
    # Bright low-contrast scenes (snow, white walls) stay bright. In dark scenes,
    # retain separation between pools of light and their surroundings.
    bright = _ramp(q25, -2.3, -.9) * (1.-_ramp(q90-q25, 2., 4.))
    dark = (1.-_ramp(mid, -6., -3.6)) * _ramp(q98-mid, 2.5, 5.)
    target = math.log2(.18) + 1.55*bright - 1.65*dark
    base = target - (.78*center + .22*mid)
    if dark > 0:
        base = min(base, (1.-dark)*base + dark*min(1.25, math.log2(.65)-q98))
    basis = 'High key' if bright > .5 else 'Low key' if dark > .5 else 'Matrix'
    faces = []
    if detect and min(y.shape) >= 32 and np.ptp(logs) > .2:
        try:
            faces = _portraits(rgb, valid, y, base)
        except Exception:
            # A damaged model or missing runtime must leave the matrix meter available.
            basis = 'Matrix (face detection unavailable)'
    face_weight = 0.
    ev = base
    if faces:
        levels, sizes = np.array(faces).T
        # Meter faces jointly in stops. Keep natural tonal differences and avoid
        # driving every complexion towards exactly the same target.
        offsets = np.log2(.30/levels)
        median = np.median(offsets)
        face_ev = float(np.average(np.clip(offsets, median-1., median+1.), weights=sizes))
        face_ev -= float(np.clip(face_ev, -.45, .45)) * .55
        # Fade in small faces continuously with combined coverage. A subject
        # crossing a fixed size threshold must not cause a sudden jump in EV.
        coverage = np.linalg.norm(sizes)
        face_weight = (.56 + .32*_ramp(coverage, .035, .18)) * _ramp(coverage, .015, .05)
        ev = (1.-face_weight)*base + face_weight*face_ev
        if face_weight > .05:
            basis = 'Face priority'
    # Guard meaningful bright areas using the brightest *channel*, ignoring
    # pinpoints. Use a soft constraint to allow backlit subjects to stay visible.
    # Evaluate the lift we could actually apply. An unconstrained 8–10 EV
    # estimate for a very dark background would overwhelm the highlight guard.
    ev = min(ev, 3.)
    highlights = _band(pixels.max(axis=1), .98, .999)
    excess = float(np.maximum(0., ev + np.log2(highlights/.94)).mean())
    if excess:
        protection = .94 - .70*face_weight
        ev -= min(excess*protection, 3.9 - 3.2*face_weight)
        if excess*protection >= .20:
            basis += ' + highlights'
    # Prevent amplification of nearly black sensor data.
    if q98 < -8.:
        ev *= float(_ramp(q98, -13., -8.))
    return Reading(float(np.clip(ev, -4., 3.)), len(faces), basis)


@lru_cache(maxsize=128)
def read(path, mtime_ns, size):
    """Read a bounded, aspect-correct grid. Cache only the scalar result and reason."""
    import OpenImageIO as oiio
    reader = oiio.ImageInput.open(str(path))
    if not reader:
        raise OSError(oiio.geterror())
    try:
        spec = reader.spec()
        if min(spec.width, spec.height) < 1 or spec.nchannels < 3 or spec.deep or spec.depth != 1:
            return Reading(0., 0, 'No RGB image')
        scale = min(1., 1024 / max(spec.height, spec.width))

        h, w = (max(1, round(length*scale)) for length in (spec.height, spec.width))
        # Average the whole sensor area in each cell. Subsampling a single
        # point can meter only one phase of stripes, screens or fine textiles.
        xs = np.arange(w, dtype=np.int64)*spec.width//w
        ys = np.arange(h+1, dtype=np.int64)*spec.height//h
        channels = 4 if spec.alpha_channel == 3 else 3
        grid = np.zeros((h, w, 4), np.float32)
        for start in range(0, spec.height, 64):
            end = min(spec.height, start+64)
            block = reader.read_scanlines(0, 0, spec.y+start, spec.y+end, spec.z, 0, channels, oiio.FLOAT)
            if block is None:
                raise OSError(reader.geterror())
            block = block.reshape(-1, spec.width, channels)
            valid = np.isfinite(block).all(axis=-1)
            if channels == 4:
                valid &= block[..., 3] > 0
            sums = np.empty((*block.shape[:2], 4), np.float32)
            sums[..., :3] = np.where(valid[..., None], block[..., :3], 0.)
            # EXR stores associated RGB. Accumulating coverage restores
            # straight luminance without treating translucent edges as black.
            sums[..., 3] = np.where(valid, block[..., 3], 0.) if channels == 4 else valid
            i = ys.searchsorted(start, side='right') - 1
            stop = ys.searchsorted(end)
            cuts = np.maximum(0, ys[i:stop] - start)
            grid[i:stop] += np.add.reduceat(np.add.reduceat(sums, xs, axis=1), cuts, axis=0)
        np.divide(grid[..., :3], grid[..., 3:], out=grid[..., :3], where=grid[..., 3:] > 0)
    finally:
        reader.close()
    return measure(grid)
