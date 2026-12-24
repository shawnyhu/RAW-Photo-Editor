"""Check ARW crop alignment and develop Sony fixtures, including compressed ARW6.

blender -b --python-exit-code 1 --python tests/sony_frame.py -- RAW_DIRECTORY [--installed]
"""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import numpy as np
import OpenImageIO as oiio
import pyexiv2
import rawpy

if "--installed" in sys.argv:
    from bl_ext.user_default.raw_photo_editor import raw_backend
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender_raw"))
    import raw_backend


def orient(image, flip):
    if flip & 1:
        image = np.fliplr(image)
    if flip & 2:
        image = np.flipud(image)
    return image.swapaxes(0, 1) if flip & 4 else image


# Non-zero optical margins and an asymmetric crop catch offset/direction errors.
frame = np.arange(24 * 36).reshape((24, 36))
for flip in range(8):
    sizes = SimpleNamespace(width=36, height=24, left_margin=6, top_margin=8,
                            crop_left_margin=10, crop_top_margin=14,
                            crop_width=22, crop_height=14, flip=flip)
    for step in (1, 2):
        oriented = orient(frame[::step, ::step], flip)
        expected = orient(frame[6:20:step, 4:26:step], flip)
        actual = raw_backend._sony_frame(oriented, "sample.arw", sizes, step == 2)
        np.testing.assert_array_equal(actual, expected)


# The target window must scale the full source, including its far corner.
y, x = np.indices((120, 160), dtype=np.float32)
ramp = np.stack((x, y, x + y), axis=-1)
for percent in (50, 75):
    resized = raw_backend._resized(ramp, percent=percent)
    for u, v in ((.1, .2), (.4, .7), (.9, .9)):
        row, col = round(v * (resized.shape[0] - 1)), round(u * (resized.shape[1] - 1))
        expected = ((col + .5) * 100 / percent - .5, (row + .5) * 100 / percent - .5)
        np.testing.assert_allclose(resized[row, col, :2], expected, atol=.2)


def check_edges(path):
    image = oiio.ImageBuf(str(path))
    width, height = image.spec().width, image.spec().height
    for x0, x1, y0, y1 in ((0, width, 0, 1), (0, width, height - 1, height),
                           (0, 1, 0, height), (width - 1, width, 0, height)):
        edge = image.get_pixels(oiio.FLOAT, oiio.ROI(x0, x1, y0, y1, 0, 1, 0, 3))
        assert np.isfinite(edge).all() and np.quantile(edge, .99) > .001, (path, x0, y0)


def check_arw6(source, tags, output, portrait):
    # Leave the JPEGs intact but remove the RAW strip. Browsing must still
    # work and developing must fail, even with the full-size JPEG present.
    truncated = output / "preview-only.arw"
    offset = int(tags["Exif.SubImage1.StripOffsets"])
    assert 0 < offset < source.stat().st_size
    with source.open("rb") as image:
        truncated.write_bytes(image.read(offset))
    for limit in (256, 320):
        path = output / f"thumb-{limit}.jpg"
        assert raw_backend.thumbnail(truncated, path, import_preview=limit == 256)
        pixels = oiio.ImageBuf(str(path)).get_pixels(oiio.UINT8)
        assert max(pixels.shape[:2]) == limit and np.ptp(pixels) > 10
        assert (pixels.shape[0] > pixels.shape[1]) == portrait

    path = output / "invalid.exr"
    try:
        raw_backend.decode(truncated, path, {"camera_input": "AUTO", "preview": True})
    except (ValueError, rawpy.LibRawError):
        assert not path.exists()
    else:
        raise AssertionError("Developed a file with no RAW strip")

    # Disable the IFD0 preview on a temporary copy to exercise sensor thumbnails.
    damaged = output / "no-preview.arw"
    data = bytearray(source.read_bytes())
    start = int(tags["Exif.Image.JPEGInterchangeFormat"])
    data[start:start + 2] = b"xx"
    damaged.write_bytes(data)
    path = output / "sensor.jpg"
    assert raw_backend.thumbnail(damaged, path, import_preview=True)
    pixels = oiio.ImageBuf(str(path)).get_pixels(oiio.UINT8)
    assert max(pixels.shape[:2]) == 256 and np.ptp(pixels) > 10
    assert (pixels.shape[0] > pixels.shape[1]) == portrait
    print(source.name, "ARW6 embedded and sensor thumbnails, missing RAW rejected", flush=True)


folder = Path(sys.argv[sys.argv.index("--") + 1])
paths = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".arw")
assert paths
with tempfile.TemporaryDirectory(prefix="BlenderRaw-Sony-frame-") as output:
    for source in paths:
        with pyexiv2.Image(str(source)) as original:
            metadata = original.read_exif()
        width, height = map(int, metadata["Exif.SubImage1.DefaultCropSize"].split())
        if metadata["Exif.Image.Orientation"] in {"5", "6", "7", "8"}:
            width, height = height, width
        arw6 = metadata.get("Exif.SubImage1.Compression") == "32766"
        if arw6:
            check_arw6(source, metadata, Path(output), height > width)
        for scale in ("proxy", 50, 75, 100):
            settings = {"preview": True} if scale == "proxy" else {"preview_percent": scale}
            if arw6:
                settings.update(camera_input="AUTO", white_balance="CAMERA")
            factor = min(1, 1600 / max(width, height)) if scale == "proxy" else scale / 100
            expected = (round(width * factor), round(height * factor))
            path = Path(output) / f"{source.stem}-{scale}.exr"
            assert raw_backend.decode(source, path, settings) == expected, (source, scale)
            if arw6:
                label, wb = raw_backend.decode_metadata(path)
                assert label == "LibRaw calibration" and wb and wb[0] > 0, (label, wb)
            check_edges(path)
            print(source.name, scale, expected, "four populated edges", flush=True)
            path.unlink()
