# SPDX-License-Identifier: GPL-3.0-or-later
# Face contours adapted from MediaPipe, Copyright 2021 The MediaPipe Authors (Apache-2.0).
# Reordered as closed polygons with added nostril boundaries. See vendor/portrait/NOTICE.md.
"""Offline YuNet detection and MediaPipe Face Mesh V2 geometry, in image pixels."""
import numpy as np
import OpenImageIO as oiio


def resize(array, height, width):
    """Antialias model inputs and interpolate soft masks at pixel centres."""
    if array.shape[:2] == (height, width):
        return array
    buf = oiio.ImageBuf(np.ascontiguousarray(array, dtype=np.float32))
    result = oiio.ImageBufAlgo.resize(buf, filtername='triangle', roi=oiio.ROI(0, width, 0, height))
    if result.has_error:
        raise RuntimeError(result.geterror())
    return result.get_pixels(oiio.FLOAT)


def _candidates(rgb, detector, size):
    # YuNet was trained on faces about 10–300 pixels wide. Use two scales so
    # close-ups and distant faces both have an appropriate receptive field.
    scale = size / max(rgb.shape[:2])
    h, w = (max(1, round(d * scale)) for d in rgb.shape[:2])
    image = np.zeros((1, 3, (h+31)//32*32, (w+31)//32*32), np.float32)
    image[0, :, :h, :w] = resize(rgb, h, w)[..., ::-1].transpose(2, 0, 1) * 255
    outputs = detector.run(None, {'input': image})
    for i, stride in enumerate((8, 16, 32)):
        score = np.sqrt(outputs[i].ravel() * outputs[i+3].ravel())
        for j in np.flatnonzero(score > .62):
            xy = np.array(divmod(int(j), image.shape[-1] // stride)[::-1], np.float32)
            box = outputs[i+6][0, j]
            center = (xy + box[:2]) * (stride / scale)
            extent = np.exp(box[2:]) * (stride / scale)
            eyes = outputs[i+9][0, j, :4]
            yield score[j], center, extent, eyes[2:] - eyes[:2]


def _rotate_crop(rgb, center, matrix):
    # Bilinear sampling at pixel centers. The matrix converts a point in the
    # aligned 256×256 model input back to the original photo.
    axis = np.arange(256, dtype=np.float32) - 127.5
    xy = center - .5 + axis[:, None, None] * matrix[1] + axis[None, :, None] * matrix[0]
    base = np.floor(xy).astype(np.int32)
    fx, fy = np.split(xy - base.astype(np.float32), 2, axis=-1)
    h, w = rgb.shape[:2]
    x, y = base[..., 0], base[..., 1]
    x0, x1 = x.clip(0, w-1), (x+1).clip(0, w-1)
    y0, y1 = y.clip(0, h-1), (y+1).clip(0, h-1)
    lo = rgb[y0, x0] * (1-fx) + rgb[y0, x1] * fx
    hi = rgb[y1, x0] * (1-fx) + rgb[y1, x1] * fx
    return lo * (1-fy) + hi * fy


def _overlap(center, extent, other, size):
    lo = np.maximum(center - extent/2, other - size/2)
    hi = np.minimum(center + extent/2, other + size/2)
    area = np.prod((hi - lo).clip(min=0))
    return area > .35 * (np.prod(extent) + np.prod(size) - area)


def detect_faces(rgb, detector, landmark):
    """Yield 478 (x,y) points per confirmed face for top-down sRGB [0,1]."""
    candidates = [face for size in (288, 896) for face in _candidates(rgb, detector, size)]
    tested = []
    for _, center, extent, eyes in sorted(candidates, key=lambda x: -x[0]):
        if any(_overlap(center, extent, *other) for other in tested):
            continue
        if len(tested) >= 64:  # Bound inference time on crowded or highly patterned images.
            break
        tested.append((center, extent))
        if np.linalg.norm(eyes) < 1e-4:
            continue
        x, y = eyes / np.linalg.norm(eyes)
        matrix = np.array([[x, y], [-y, x]], np.float32) * (1.4 * extent.max() / 256)
        crop = _rotate_crop(rgb, center, matrix)
        points, logit = landmark.run(None, {'0': np.ascontiguousarray(crop.transpose(2, 0, 1)[None])})
        if logit.item() < 0:  # MediaPipe uses sigmoid(presence) >= 0.5
            continue
        yield center + (points.reshape(-1, 3)[:, :2] - 128) @ matrix


# Closed polygons using the MediaPipe Face Mesh vertex topology.
_OVAL = [10,338,297,332,284,251,389,356,454,323,361,288,397,365,379,378,400,377,
         152,148,176,149,150,136,172,58,132,93,234,127,162,21,54,103,67,109]
_FEATURES = (
    [33,7,163,144,145,153,154,155,133,173,157,158,159,160,161,246],
    [263,249,390,373,374,380,381,382,362,398,384,385,386,387,388,466],
    [46,53,52,65,55,107,66,105,63,70],
    [276,283,282,295,285,336,296,334,293,300],
    [61,146,91,181,84,17,314,405,321,375,291,409,270,269,267,0,37,39,40,185],
    [98,64,218,237,44,20,97],
    [327,294,438,457,274,250,326],
)
# Follow the mesh rings between each lower lid and the infraorbital rim.
# Both rims are traced independently so a tilted or foreshortened face does
# not require a fixed vertical offset or a symmetric pair of ellipses.
_UNDER_EYES = (
    [130,25,110,24,23,22,26,112,243,233,128,121,120,119,118,228,31],
    [359,255,339,254,253,252,256,341,463,453,357,350,349,348,347,448,261],
)
_NOSE = [193,245,188,174,217,198,131,64,98,2,327,294,360,429,437,399,412,465,417,168]


def _fill(mask, points):
    """Scan-convert even when the profile folds back on itself."""
    h, w = mask.shape
    x, y = points.T
    start, end = max(0, int(y.min())), min(h, int(y.max()) + 1)
    if start >= end:
        return
    row = np.arange(start, end)[:, None] + .5
    x1, y1 = np.roll(points, 1, axis=0).T
    slopes = np.divide(x1-x, y1-y, out=np.zeros_like(x), where=y1 != y)
    cuts = np.where((row < y) != (row < y1), x + (row-y)*slopes, w)
    cuts = np.rint(cuts).astype(np.int32).clip(0, w)
    diff = np.zeros((end-start, w+1), np.uint8)
    np.bitwise_xor.at(diff, (np.arange(end-start)[:, None], cuts), 1)
    inside = np.cumsum(diff[:, :-1], axis=1, dtype=np.uint8) & 1
    np.maximum(mask[start:end], inside, out=mask[start:end])


def _feather(mask, radius):
    # Separable box average with edge extension for partially visible faces.
    for _ in range(2):
        integral = np.pad(mask, ((0, 0), (radius+1, radius)), mode='edge')
        np.cumsum(integral, axis=1, out=integral)
        width = 2 * radius + 1
        mask = ((integral[:, width:] - integral[:, :-width]) / width).T
    return mask


def describe_faces(height, width, faces):
    """Keep enough mesh geometry for picking and isolating faces at any resolution."""
    people = []
    for face in faces:
        # Keep the actual outline of a partially cropped face. Only the UI
        # rectangle and its centre should be constrained to the visible photo.
        points = (face[_OVAL] / (width, height)).round(7)
        box = np.concatenate((points.min(axis=0), points.max(axis=0))).clip(0, 1)
        people.append({'box': box.tolist(), 'oval': points.tolist()})

    def position(person):
        x0, y0, x1, y1 = person['box']
        return x0+x1, y0+y1

    return sorted(people, key=position)


def _patch(height, width, points, span):
    """Use the same local coordinates and soft edge in detection and editing."""
    radius = max(1, round(float(span) * .018))
    x0, y0 = np.maximum(0, np.floor(points.min(axis=0)).astype(int) - radius - 1)
    x1, y1 = np.minimum([width, height], np.ceil(points.max(axis=0)).astype(int) + radius + 1)
    if x0 >= x1 or y0 >= y1:
        return None
    return np.s_[y0:y1, x0:x1], points - np.array([x0, y0], np.float32), radius


def face_region(height, width, person):
    """Return (top-down ROI, soft oval) for one saved face, or None if unusable."""
    if height < 1 or width < 1:
        return None
    try:
        points = np.asarray(person['oval'], np.float64)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if points.shape != (len(_OVAL), 2) or not np.isfinite(points).all():
        return None
    # Treat EXR metadata as external input. Reject implausibly large polygons
    # before converting to pixels or allocating a feathering buffer.
    if np.any(np.abs(points) > 4 * max(width, height) / np.array((width, height))):
        return None
    points = (points * (width, height)).astype(np.float32)
    span = np.linalg.norm(points[_OVAL.index(10)] - points[_OVAL.index(152)])
    if span > 4 * max(width, height):
        return None
    patch = _patch(height, width, points, span)
    if patch is None:
        return None
    roi, local, radius = patch
    y, x = roi
    region = np.zeros((y.stop-y.start, x.stop-x.start), np.float32)
    _fill(region, local)
    if not region.any():
        return None
    return roi, _feather(region, radius).clip(0, 1)


def masks(height, width, faces):
    """Return soft masks for face ovals, protected features and under-eye skin."""
    oval = np.zeros((height, width), np.float32)
    features = np.zeros_like(oval)
    under_eyes = np.zeros_like(oval)
    for face in faces:
        # Keep rasterisation and feathering local to each face, at its own scale.
        patch = _patch(height, width, face, np.linalg.norm(face[10] - face[152]))
        if patch is None:
            continue
        roi, points, radius = patch
        region = np.zeros_like(oval[roi])
        _fill(region, points[_OVAL])
        np.maximum(oval[roi], _feather(region, radius), out=oval[roi])
        region.fill(0)
        for indices in _FEATURES:
            _fill(region, points[indices])
        # Preserve feature boundaries even at partial coverage.
        protected = (_feather(region, radius) * 3).clip(0, 1)
        np.maximum(features[roi], protected, out=features[roi])

        # Exclude the full nose from the orbital correction independently of
        # ordinary smoothing. Protect the bridge where it crosses a far eye.
        _fill(region, points[_NOSE])
        blocked = _feather(region, radius) > 0
        region.fill(0)
        for indices in _UNDER_EYES:
            _fill(region, points[indices])
        orbital = _feather(_feather(region, radius), radius)
        # Taper outside the protected edge, avoiding a hard cut at the lash line.
        orbital *= (1 - 2 * _feather(blocked.astype(np.float32), radius)).clip(0, 1)
        orbital[blocked] = 0
        np.clip(orbital, 0, 1, out=orbital)
        np.maximum(under_eyes[roi], orbital, out=under_eyes[roi])
    under_eyes *= oval
    under_eyes[features > 0] = 0  # Also protect eyes on overlapping faces.
    return oval, features, under_eyes
