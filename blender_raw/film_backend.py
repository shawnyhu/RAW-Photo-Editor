# SPDX-License-Identifier: GPL-3.0-or-later
"""Whole-frame, linear Rec.709 EXR exchange with the native film renderer."""
from pathlib import Path

import numpy as np
import OpenImageIO as oiio


def process(source, destination, recipe, *, temporary=False, raw_exposure=None, draft=False):
    recipe = dict(recipe)
    engine = recipe.pop('engine', 'lite')
    if engine != 'lite':
        raise ValueError(f"Unsupported film engine: {engine}")
    if __package__:
        from . import spektrafilm_engine
    else:
        import spektrafilm_engine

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
        pixels = reader.read_image(format=oiio.FLOAT)
        if pixels is None:
            raise OSError(reader.geterror())
    finally:
        reader.close()

    if draft and max(spec.width, spec.height) > 640:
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
        rgba = np.empty((*pixels.shape[:2], 4), dtype=np.float32)
        rgba[..., :3] = pixels
        rgba[..., 3] = 1
        pixels = rgba
        del rgba
    elif not all((pixels[y:y + rows, :, 3] == 1).all() for y in range(0, len(pixels), rows)):
        if raw_exposure is not None and not np.any(pixels[..., 3]):
            raise ValueError('Decoded RAW film input is fully transparent')
        alpha = pixels[..., 3:4].copy()
        for y in range(0, len(pixels), rows):
            rgb = pixels[y:y + rows, :, :3]
            coverage = alpha[y:y + rows]
            np.divide(rgb, coverage, out=rgb, where=coverage != 0)
            rgb[coverage[..., 0] == 0] = 0
            pixels[y:y + rows, :, 3] = 1
        del rgb, coverage
    pixels = spektrafilm_engine.render_rgba(pixels, **recipe)
    if len(channels) == 3 and raw_exposure is None:
        pixels = pixels[..., :3]
    # Validate each strip while the restored output is still hot in cache.
    # A frame-sized finiteness mask costs another 125 MiB at 7008 × 4672.
    for y in range(0, len(pixels), rows):
        strip = pixels[y:y + rows]
        if alpha is not None:
            strip[..., :3] *= alpha[y:y + rows]
            strip[..., 3:4] = alpha[y:y + rows]
        elif strip.shape[2] == 4:
            strip[..., 3] = 1
        if not np.isfinite(strip).all():
            raise RuntimeError("Spektrafilm returned invalid pixels")
    del alpha

    height, width, count = pixels.shape
    spec = oiio.ImageSpec(width, height, count, oiio.FLOAT)
    spec.attribute("oiio:ColorSpace", "Linear Rec.709")
    spec.attribute("compression", "none" if temporary else "zip")
    writer = oiio.ImageOutput.create(str(destination))
    if writer is None or not writer.open(str(destination), spec):
        raise OSError(f"Cannot open film output: {writer.geterror() if writer else oiio.geterror()}")
    try:
        if not writer.write_image(pixels):
            raise OSError(writer.geterror())
    finally:
        if not writer.close():
            raise OSError(f"Cannot finish {Path(destination).name}: {writer.geterror()}")
    return domain
