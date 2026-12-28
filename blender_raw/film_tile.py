# SPDX-License-Identifier: GPL-3.0-or-later
"""Transient 1:1 Film detail over a settled whole-photo preview."""
from copy import deepcopy
from math import ceil, isfinite, sqrt
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


_VULKAN = sys.platform == "win32"
FEATHER = 48
# Long edge in millimetres, in the order of SpektraParameters.h FilmFormat.
_FORMATS_MM = (4.8, 5.79, 10.26, 12.52, 35., 24.89, 52.48, 70.41)
_CORE = 'dirCouplersDiffusionUm'
_TAIL = 'dirCouplersDiffusionTailUm'


def _start(length, count, center):
    # Move a fixed-size rectangle at the edges so a pan can reuse the same
    # native renderer and the real photo boundary keeps its edge behaviour.
    return max(0, min(length - count, round(center - count / 2)))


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


def plan(recipe, size, center, span):
    """Plan a bottom-origin, half-open detail box and wider native input.

    Center is normalized and span is in full-resolution image pixels. The
    result can be sent directly to the isolated preview worker as JSON.
    """
    width, height = size
    if (not all(isinstance(d, int) and d > 0 for d in size)
            or not all(isfinite(v) for v in (*center, *span)) or min(span) <= 0):
        return None
    cx, cy = center[0] * width, center[1] * height
    if (cx + span[0]/2 <= 0 or cx - span[0]/2 >= width
            or cy + span[1]/2 <= 0 or cy - span[1]/2 >= height):
        return None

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
        final_radius = min(64, ceil(3 * sigma) + 1)
        pitch = mm * 1000. / edge
        layer_radius = _grain_radius(settings, pitch)
        if _VULKAN and width * height > 2048 * 1024 and layer_radius + final_radius > 64:
            # Internal Vulkan tiles allow 64 px for BOTH successive grain
            # blurs. A local crop has a different tile grid than the final
            # photo. Never show inconsistent seams. Resolve missing legacy
            # values from SpektraAppMakeDefaultRenderParams for this check
            # only, keeping the actual crop margin conservative.
            effective = dict(grainParticleAreaUm2=.1, grainParticleScale=(1.2, 1., 2.5),
                             grainParticleScaleLayers=(6., 1., .4))
            effective.update(settings)
            if _grain_radius(effective, pitch) + final_radius > 64:
                return None
        padding += layer_radius + final_radius
    w, h = (min(d, ceil(s) + 2 * FEATHER + 1) for d, s in zip(size, span))
    x, y = _start(width, w, cx), _start(height, h, cy)
    pw, ph = min(width, w + 2 * padding), min(height, h + 2 * padding)
    # The native bridge limits DIR radii to 100 and 1000 µm. Expand one
    # dimension if necessary instead of clamping a compensated parameter.
    if active and not grain:
        minimum = ceil(edge * max(core / 100, tail / 1000))
        if max(pw, ph) < minimum:
            if width >= minimum and (pw >= ph or height < minimum):
                pw = minimum
            else:
                ph = minimum
    if pw * ph > min(8_000_000, width * height * .6):
        return None
    left, bottom = _start(width, pw, x + w / 2), _start(height, ph, y + h / 2)

    # Native pixel pitch is the physical film width divided by the input
    # long edge. Compensate the two spatial controls, leaving geometry,
    # full-photo metering and the original export recipe untouched.
    local = deepcopy(recipe)
    local['_draft'] = True  # Transient display only, no 640px slider resize.
    if grain:
        # The native grain pass uses global pixel centers and pitch for
        # every spatial pass. EXR scanlines start at the top of the photo.
        local['_tile'] = (width, height, left, height - (bottom + ph))
    elif active:
        ratio = edge / max(pw, ph)
        effects = dict(local.get('effects') or {})
        effects[_CORE] = core * ratio
        if tail:
            effects[_TAIL] = tail * ratio
        local['effects'] = effects
    return dict(size=(width, height), box=(x, y, x+w, y+h),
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
