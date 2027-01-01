# SPDX-License-Identifier: GPL-3.0-or-later
"""Transient 1:1 Film detail over a settled whole-photo preview."""
from copy import deepcopy
from math import ceil, isfinite, sqrt
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


_VULKAN = sys.platform == "win32"
_METAL = sys.platform == "darwin"
FEATHER = 48
# Long edge in millimetres, in the order of SpektraParameters.h FilmFormat.
_FORMATS_MM = (4.8, 5.79, 10.26, 12.52, 35., 24.89, 52.48, 70.41)
_CORE = 'dirCouplersDiffusionUm'
_TAIL = 'dirCouplersDiffusionTailUm'


def _start(length, count, center):
    # Move a fixed-size rectangle at the edges so a pan can reuse the same
    # native renderer and the real photo boundary keeps its edge behaviour.
    return max(0, min(length - count, round(center - count / 2)))


def _metal_axis(start, count, extent):
    """Cover the filter support on the same 16-pixel grid as the full scan."""
    # Keep a stable input size across interior pans so the native worker
    # can reuse its buffers. Only the real image boundary may truncate it.
    step = 16
    length = min(extent, ((count + 2 * (step - 1)) // step) * step)
    last = ((extent - length + step - 1) // step) * step
    origin = min((start // step) * step, last)
    return origin, min(length, extent - origin)


def _grain_radius(settings, pitch):
    """Conservative support of the Production layer blur in native pixels."""
    # Keep the native cap for incomplete or custom recipes, and near Metal's
    # independent microstructure dispatch threshold. Below the threshold the
    # microstructure pass reads no neighbours.
    if (not settings.get('grainSublayersEnabled', True)
            or settings.get('grainMicroStructure', (.2, 30.))[0] / pitch >= .39
            or not all(key in settings for key in (
                'grainParticleAreaUm2', 'grainParticleScale', 'grainParticleScaleLayers'))):
        return 64
    area = max(1.e-4, settings['grainParticleAreaUm2']
               * max(.001, *settings['grainParticleScale'])
               * max(.001, *settings['grainParticleScaleLayers']))
    # In spektra_grain_layer_blur_sigma the layer fraction cancels
    # between density and particle count. Include the 1e-6 / 1e-3 floor.
    # All bundled curves sum to less than 16 per channel (see
    # tests/film_density_bound.py). Native density minimum is at most 1.
    sigma = settings.get('grainBlurDyeCloudsUm', 1.) * sqrt(max(.001, 17 * area / pitch**2))
    return min(64, max(16, ceil(3 * sigma) + 1))


def visible_box(size, center, span):
    """Bottom-up output rectangle, independent of native filter padding."""
    width, height = size
    if (not all(isinstance(d, int) and d > 0 for d in size)
            or not all(isfinite(v) for v in (*center, *span)) or min(span) <= 0):
        return None
    cx, cy = center[0] * width, center[1] * height
    if (cx + span[0]/2 <= 0 or cx - span[0]/2 >= width
            or cy + span[1]/2 <= 0 or cy - span[1]/2 >= height):
        return None

    w, h = (min(d, ceil(s) + 2 * FEATHER + 1) for d, s in zip(size, span))
    x, y = _start(width, w, cx), _start(height, h, cy)
    return x, y, x+w, y+h


def _support(recipe, size):
    """Validate a spatially local recipe and calculate its full-image filter support."""
    # Production grain has a full-frame coordinate path. Halation can
    # measure a global boost and diffusion can use downsampled grids.
    settings = {**(recipe.get('parameters') or {}), **(recipe.get('effects') or {})}
    grain = recipe.get('grain', False)
    if (recipe.get('engine', 'lite') != 'lite' or recipe.get('halation')
            or (grain and recipe.get('grain_model') != 1)
            or any(settings.get(key) for key in (
                'grainEnabled', 'halationEnabled', 'cameraDiffusionEnabled', 'printDiffusionEnabled',
                'scannerEnabled', 'autoExposure', 'enlargerOffsetXPercent', 'enlargerOffsetYPercent'))
            or settings.get('enlargerScale', 1.) != 1.):
        return None
    fmt = settings.get('filmFormat', 4)
    if not isinstance(fmt, int) or not 0 <= fmt < len(_FORMATS_MM):
        return None

    edge = max(size)
    # Core and all three DIR tails sample the same correction buffer. The
    # widest tail has sigma 2.7684 × tail. Vulkan clips at 3 sigma or 256 px.
    # Reserve 4 sigma for Metal's MPS Gaussian and two rounding guard pixels.
    core = settings.get(_CORE, 20.)
    tail = settings.get(_TAIL, 200.)
    if not (0 <= core <= 100 and 0 <= tail <= 1000):
        return None
    active = (settings.get('process', 0) != 2 and settings.get('dirCouplersAmount', 1.) > 0 and core > 0)
    if not active or settings.get('dirCouplersDiffusionTailWeight', .06) <= 0:
        tail = 0.
    sigma = max(core, tail * 2.7684) * edge / (_FORMATS_MM[fmt] * 1000)
    padding = ceil(4 * sigma) + 2 if active else 0
    if active and grain and _VULKAN:
        # SpektraDir.comp clamps each axis independently at 256 pixels.
        # Production regions retain the full photo's physical pitch. Keep
        # two guard pixels, plus the independent grain support below.
        padding = min(256, ceil(3 * sigma)) + 2
    if grain:
        # Add the layer filter's bounded support and the final blur to
        # DIR. The latter uses the bridge default and a 3-sigma, 64 px cap
        # on both backends. Leave an extra pixel for float rounding.
        mm = _FORMATS_MM[fmt]
        blur = max(0., settings.get('grainFinalBlurUm', 7.17))
        sigma = blur * (mm / 35.)**.62 * edge / (mm * 1000.)
        padding += _grain_radius(settings, mm * 1000. / edge) + min(64, ceil(3 * sigma) + 1)
    elif active and _METAL:
        # Without the grain filter's halo, the last DIR samples can reach
        # the feather on Metal. Include one extra grid cell on each side.
        padding += 16
    return padding, active, grain, core, tail


def metal_bands(recipe, size):
    """Plan full-width Metal calls in EXR row order. The host still sees one scan."""
    width, height = size
    pixels = width * height
    if not _METAL or not 16_000_000 < pixels <= 33_000_000:
        return ()
    support = _support(recipe, size)
    if not support:
        return ()
    # Same 16-pixel grid as an isolated 1:1 crop. Compare one redundant
    # cell at every seam, after discarding independent filter halos.
    halo = ((support[0] + 31) // 16) * 16
    overlap = 2 * halo + 16
    # Protected full-size Metal calls reuse DIR buffers. Smaller calls
    # can use more scratch per pixel, so cap *padded* area and total work.
    limit = min(14_000_000, pixels * 52 // 100)
    for count in range(2, 6):
        total = height + (count - 1) * overlap
        if total * 4 > height * 7:
            break
        rows = ((total + 16 * count - 1) // (16 * count)) * 16
        step = rows - overlap
        if width * rows > limit or step < 16:
            continue
        return tuple((i * step, i * step + rows if i + 1 < count else height,
                      i * step + halo if i else 0,
                      i * step + rows - halo if i + 1 < count else height)
                     for i in range(count))
    return ()


def plan(recipe, size, center, span):
    """Plan a bottom-origin, half-open detail box and wider native input.

    Center is normalized and span is in full-resolution image pixels. The
    result can be sent directly to the isolated preview worker as JSON.
    """
    box = visible_box(size, center, span)
    if not box:
        return None
    width, height = size
    x, y, x1, y1 = box
    w, h = x1-x, y1-y

    support = _support(recipe, size)
    if not support:
        return None
    padding, active, grain, core, tail = support
    edge = max(size)
    pw, ph = min(width, w + 2 * padding), min(height, h + 2 * padding)
    # The native bridge limits DIR radii to 100 and 1000 µm. Expand one
    # dimension if necessary instead of clamping a compensated parameter.
    if active and not grain and not _METAL:
        minimum = ceil(edge * max(core / 100, tail / 1000))
        if max(pw, ph) < minimum:
            if width >= minimum and (pw >= ph or height < minimum):
                pw = minimum
            else:
                ph = minimum
    left, bottom = _start(width, pw, x + w / 2), _start(height, ph, y + h / 2)
    if _METAL:
        # The Metal filter grid starts at the top of the EXR. Align only
        # the padded input, never the user's visible box or the output.
        left, pw = _metal_axis(left, pw, width)
        origin_y, ph = _metal_axis(height - bottom - ph, ph, height)
        bottom = height - origin_y - ph
    if pw * ph > min(8_000_000, width * height * .6):
        return None

    # Native pixel pitch is the physical film width divided by the input
    # long edge. Compensate the two spatial controls, leaving geometry,
    # full-photo metering and the original export recipe untouched.
    local = deepcopy(recipe)
    local['_draft'] = True  # Transient display only, no 640px slider resize.
    if grain or _METAL:
        # Keep full-frame pixel pitch for every Metal spatial pass, even
        # when grain is off. The Vulkan grain pass also uses global centers.
        local['_tile'] = (width, height, left, height - (bottom + ph))
    elif active:
        ratio = edge / max(pw, ph)
        effects = dict(local.get('effects') or {})
        effects[_CORE] = core * ratio
        if tail:
            effects[_TAIL] = tail * ratio
        local['effects'] = effects
    return dict(size=(width, height), box=box,
                padded=(left, bottom, left+pw, bottom+ph), recipe=local)


def render(plan, source, exposure, destination, *, prepare=None):
    """Publish only the inner, bottom-up, premultiplied linear Rec.709 RGBA pixels."""
    import numpy as np
    if __package__:
        from . import film_backend
    else:
        import film_backend

    x0, y0, x1, y1 = plan['box']
    left, bottom, right, top = plan['padded']
    if not (left <= x0 < x1 <= right and bottom <= y0 < y1 <= top):
        raise ValueError("Invalid Film preview crop")
    pixels, _, _ = film_backend._render_pixels(
        source, plan['recipe'], raw_exposure=0. if exposure is None else exposure, tile=plan)
    visible = pixels[top-y1:top-y0, x0-left:x1-left][::-1]
    if prepare is not None and not prepare(visible):
        return False
    destination = Path(destination)
    tmp = NamedTemporaryFile(dir=destination.parent, delete=False)
    try:
        with tmp:
            np.save(tmp, visible, allow_pickle=False)
        Path(tmp.name).replace(destination)
        return True
    finally:
        Path(tmp.name).unlink(missing_ok=True)
