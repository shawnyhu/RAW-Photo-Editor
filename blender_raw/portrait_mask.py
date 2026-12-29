# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline portrait segmentation. Inputs are scene-linear, top-down premultiplied EXRs."""
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
import OpenImageIO as oiio

if __package__:
    from . import portrait_faces
else:  # Direct RAW preview in Blender's standalone Python worker.
    import portrait_faces


_MODELS = Path(__file__).with_name('vendor') / 'portrait'
_DETECTOR = 'face_detection_yunet_2026may.onnx'
_LANDMARK = 'face_mesh.onnx'
_SEGMENTER = 'selfie.onnx'
_MAX_SIDE = 2048


@lru_cache(maxsize=3)
def _session(name):
    try:
        import onnxruntime as ort
    except (ImportError, OSError) as exc:
        raise RuntimeError('Retouch needs ONNX Runtime. Reinstall the complete extension or select Color Range.') from exc
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.add_session_config_entry('session.intra_op.allow_spinning', '0')
    return ort.InferenceSession(str(_MODELS / name), sess_options=options, providers=['CPUExecutionProvider'])


def prepare_sessions():
    """Start cold CPU model setup in a serial export worker. Join before inference."""
    from threading import Thread
    models = (_DETECTOR, _LANDMARK, _SEGMENTER)
    if _session.cache_info().currsize == len(models):
        return None

    def initialize():
        # No Blender calls, image buffers or inference on the setup thread.
        try:
            for name in models:
                _session(name)
        except Exception:
            # Failures are not cached. The ordinary call in _analyze will retry
            # on the main thread and report the actual error if it persists.
            return

    thread = Thread(target=initialize, name='Retouch model setup')
    try:
        thread.start()
    except RuntimeError:
        return None
    return thread


def _segment(rgb):
    image = portrait_faces.resize(rgb, 256, 256)[None] * 2 - 1
    # The converted model includes softmax. Keep body skin and face skin
    # separate from background, hair, clothing and accessories.
    probs = _session(_SEGMENTER).run(None, {'image': image})[0]
    return probs[0, :, :, 2:4]


def _ramp(values, low, high):
    t = np.clip((values - low) / (high - low), 0., 1.)
    return t*t*(3 - 2*t)


def _row_mean(values, radius):
    """Filter complete rows, keeping the padded prefix in double precision."""
    n = 2*radius + 1
    height, width = values.shape
    rows = min(32, height)
    sums = np.empty((rows, width+n), np.float64)
    difference = np.empty((rows, width), np.float64)
    result = np.empty((height, width), np.float32)
    for start in range(0, height, rows):
        strip = values[start:start+rows]
        work = sums[:len(strip)]
        work[:, :radius+1] = strip[:, :1]
        work[:, radius+1:radius+1+width] = strip
        work[:, radius+1+width:] = strip[:, -1:]
        np.cumsum(work, axis=1, out=work)
        diff = difference[:len(strip)]
        np.subtract(work[:, n:], work[:, :-n], out=diff)
        np.divide(diff, n, out=result[start:start+rows])
    return result


def _mean(values, radius):
    result = _row_mean(values, radius)
    height, width = result.shape
    if width < 512:
        # Too few columns to amortize the per-row calls below.
        return _row_mean(result.T, radius).T

    # Advance all vertical prefixes together in image order. Carry n prefix
    # rows so a strip boundary never resets a sum or changes the rounding.
    # Each row can be overwritten once its last contribution is in the sum.
    n = 2*radius + 1
    rows = min(32, height)
    sums = np.empty((rows+n, width), np.float64)
    difference = np.empty((rows, width), np.float64)
    sums[0] = result[0]
    for i in range(1, n):
        np.add(sums[i-1], result[min(height-1, max(0, i-radius-1))], out=sums[i])
    for start in range(0, height, rows):
        strip = result[start:start+rows]
        count = len(strip)
        for i in range(count):
            np.add(sums[n+i-1], result[min(height-1, start+i+radius)], out=sums[n+i])
        diff = difference[:count]
        np.subtract(sums[n:n+count], sums[:count], out=diff)
        np.divide(diff, n, out=strip)
        if start + count < height:
            sums[:n] = sums[count:count+n]
    return result


def _refine(rgb, probability):
    # Guided filter: follow the photo's edges instead of enlarging the coarse
    # segmentation grid or applying the original hue threshold to skin.
    guide = rgb @ np.array([.2126, .7152, .0722], np.float32)
    radius = max(2, round(max(rgb.shape[:2]) / 180))
    mean = _mean(guide, radius)
    base = _mean(probability, radius)
    # Each _mean returns a private float32 plane. Reuse these after
    # their final read, preserving each operation and both filter passes.
    variance = _mean(guide * guide, radius)
    variance -= mean * mean
    a = _mean(guide * probability, radius)
    a -= mean * base
    variance += .0025
    a /= variance
    del variance
    base -= a * mean
    del mean
    result = _mean(a, radius) * guide
    del guide, a
    result += _mean(base, radius)
    return result


def _neck_patch(body, crop, chin, span):
    """Recover high-confidence neck skin lost at full-frame segmentation scale."""
    # Work in image coordinates, intersecting the chin area with the local
    # segmentation crop. The soft radial limit follows tilted heads as well.
    cx, cy = chin
    radius = .48 * span
    rows, cols = crop
    x0, x1 = max(cols.start, int(cx-radius)), min(cols.stop, int(cx+radius)+1)
    y0, y1 = max(rows.start, int(cy-radius)), min(rows.stop, int(cy+radius)+1)
    if x0 >= x1 or y0 >= y1:  # The chin may fall beyond a cropped edge.
        return None
    probability = body[y0-rows.start:y1-rows.start, x0-cols.start:x1-cols.start]
    y, x = np.ogrid[y0:y1, x0:x1]
    distance2 = ((x.astype(np.float32)-cx)**2 + (y.astype(np.float32)-cy)**2) / span**2
    weight = _ramp(probability, .70, .96) * _ramp(distance2, .48**2, .29**2)
    return np.s_[y0:y1, x0:x1], weight


def _analyze(rgb):
    height, width = rgb.shape[:2]
    faces = list(portrait_faces.detect_faces(rgb, _session(_DETECTOR), _session(_LANDMARK)))
    oval, protected, orbital = portrait_faces.masks(height, width, faces)
    body, face = portrait_faces.resize(_segment(rgb), height, width).transpose(2, 0, 1)
    skin = body + face
    del body, face

    # A distant face can be only a few pixels wide on the full-frame model.
    # Re-segment its neighbourhood at portrait scale and keep the result local.
    necks = []
    for points in faces:
        lo, hi = points.min(axis=0), points.max(axis=0)
        span = float((hi-lo).max())
        if not 0 < span <= .36 * max(width, height):
            continue
        x, y = (lo + hi) / 2
        radius = 1.35 * span
        roi = np.s_[max(0, int(y-radius)):min(height, int(y+radius)),
                    max(0, int(x-radius)):min(width, int(x+radius))]
        crop = rgb[roi]
        if not crop.size:
            continue
        local = portrait_faces.resize(_segment(crop), *crop.shape[:2])
        np.maximum(skin[roi], local.sum(axis=2) * oval[roi], out=skin[roi])
        if len(faces) > 1:
            patch = _neck_patch(local[..., 0], roi, points[152], span)
            if patch is not None:
                necks.append(patch)
        del local

    refined = _refine(rgb, skin)
    del skin
    # Face Mesh supplies independent evidence for difficult lighting. Still
    # respect strong evidence of hair, glasses or occlusion inside the oval.
    facial = oval * _ramp(refined, .12, .53)
    combined = np.maximum(facial, _ramp(refined, .36, .72))
    # Supplement only Face & Body. Picking an individual face must still use
    # the original face outline, with the usual eye, brow and lip protection.
    for roi, patch in necks:
        np.maximum(combined[roi], patch, out=combined[roi])
    # Estimate the working scale from the median face height.
    # Limit the influence of cropped or partially off-frame detections.
    spans = [np.linalg.norm(p[10] - p[152]) for p in faces]
    scale = float(np.clip(np.median(spans) / max(width, height), .045, 1.)) if spans else .30
    return (np.clip(facial * (1-protected), 0, 1), np.clip(combined * (1-protected), 0, 1),
            np.clip(orbital, 0, 1), portrait_faces.describe_faces(height, width, faces), scale)


def masks(rgb):
    """Face, face and body, under-eye coverage and count for top-down sRGB [0,1]."""
    face, combined, orbital, people, _ = _analyze(rgb)
    return face, combined, orbital, len(people)


def _mask_roi(face, combined, orbital, width, height):
    """Destination support of all three masks when enlarging with a triangle."""
    occupied = np.logical_or(face, combined)
    np.logical_or(occupied, orbital, out=occupied)
    if not occupied.any():
        return None

    def bounds(axis, length):
        indices = np.flatnonzero(axis)
        # The enlargement filter reaches one source pixel. Include one more
        # on both sides for pixel centres and round the mapped edges outwards.
        left = max(0, int(indices[0]) - 2)
        right = min(len(axis), int(indices[-1]) + 3)
        return left * length // len(axis), (right * length + len(axis) - 1) // len(axis)

    return oiio.ROI(*bounds(occupied.any(axis=0), width), *bounds(occupied.any(axis=1), height))


def _read_for_resize(buf):
    # Read locally rather than fetching a scanline EXR through the
    # shared image cache from every resampling thread.
    if not buf.read(force=True):
        raise RuntimeError(buf.geterror() or 'Could not load Retouch input')


def _analysis_pixels(source):
    """Keep both ImageBufs and their owner-backed specs local to decoding."""
    buf = oiio.ImageBuf(str(source))
    spec = buf.spec()
    width, height = spec.width, spec.height
    if not width or not height or tuple(spec.channelnames) not in {('R', 'G', 'B'), ('R', 'G', 'B', 'A')}:
        raise ValueError(f'Cannot read Retouch RGB input: {buf.geterror() or source}')
    scale = min(1., _MAX_SIDE / max(width, height))
    if scale < 1:
        # Preserve the existing lazy path for large or nonstandard inputs.
        if (width * height <= 16_000_000 and not spec.deep and spec.depth == 1
                and not spec.tile_width and spec.format == oiio.FLOAT
                and Path(source).suffix.lower() == '.exr'):
            _read_for_resize(buf)
        del spec  # The binding can keep the entire source alive through this reference.
        roi = oiio.ROI(0, max(1, round(width*scale)), 0, max(1, round(height*scale)))
        buf = oiio.ImageBufAlgo.resize(buf, filtername='triangle', roi=roi)
    pixels = buf.get_pixels(oiio.FLOAT)
    if pixels is None or buf.has_error:
        raise RuntimeError(buf.geterror() or 'Could not load Retouch input')
    return pixels, width, height, scale


def process(source, output, *, raw_exposure=0., omit_empty=False):
    """Build all masks. Exports may request False in place of an all-zero file."""
    pixels, width, height, scale = _analysis_pixels(source)
    rgb = pixels[..., :3].copy()
    if pixels.shape[2] == 4 and not np.all(pixels[..., 3] == 1):
        alpha = pixels[..., 3]
        visible = alpha > 1e-5
        np.divide(rgb, alpha[..., None], out=rgb, where=visible[..., None])
        rgb[~visible] = 0
        del alpha
    else:
        visible = None
    del pixels
    rgb *= np.float32(2**raw_exposure)
    np.clip(np.nan_to_num(rgb, copy=False), 0., 1., out=rgb)
    rgb = np.where(rgb <= .0031308, 12.92 * rgb, 1.055 * rgb**(1/2.4) - .055)
    face, combined, orbital, people, face_scale = _analyze(rgb)
    del rgb
    if visible is not None:
        face *= visible
        combined *= visible
        orbital *= visible
    if not all(np.isfinite(v).all() for v in (face, combined, orbital)):
        raise RuntimeError('Invalid Retouch mask')
    # A missing face does not exclude body skin. Check every channel after
    # full refinement, before the full-resolution resize and half EXR write.
    if omit_empty and not (combined.any() or face.any() or orbital.any()):
        return False
    # Non-Color EXR. Store the three masks in the photo's pixel domain, with no
    # baked user mask or slider strengths. Blue localizes under-eye correction.
    data = np.stack((face, combined, orbital), axis=-1)
    result = oiio.ImageBuf(data)
    if scale < 1:
        # Keep both full image windows and the original sampling phase. Only
        # the write region changes. Pixels outside it are exactly zero.
        roi = _mask_roi(face, combined, orbital, width, height)
        target = oiio.ImageBuf(oiio.ImageSpec(width, height, 3, oiio.HALF), True)
        if roi is not None and not oiio.ImageBufAlgo.resize(target, result, filtername='triangle', roi=roi):
            raise RuntimeError(target.geterror())
        result = target
    result.specmod().attribute('retouch:faces', len(people))
    result.specmod().attribute('retouch:people', json.dumps(people, separators=(',', ':'), allow_nan=False))
    result.specmod().attribute('retouch:scale', face_scale)
    result.specmod().attribute('retouch:skin', int(combined.max() > .5))
    if not result.write(str(output), oiio.HALF):
        raise OSError(result.geterror() or 'Could not write Retouch mask')
