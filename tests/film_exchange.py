# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed EXR exchange, including failures before read and after rendering."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import film_backend, spektrafilm_engine as engine


def check_metal_resources(folder):
    runtime = Path(engine.__file__).parent / "vendor" / "spektrafilm"
    assert not engine._metal_resource_error(runtime)
    for name in ("SpektraFilm.metal", "SpektraHanatos2025Spectra.f32", "SpektraOutputGamutCompression.f32"):
        assert name in engine._metal_resource_error(folder)
        with (folder / name).open('wb') as stream:
            if name.endswith('.f32'):
                stream.write(b'bad')
                stream.flush()
                assert name in engine._metal_resource_error(folder)
            stream.truncate((runtime / name).stat().st_size)
    assert not engine._metal_resource_error(folder)


def check_headers():
    for width, height, depth, deep in [(16384, 16384, 1, False), (2**27, 1, 1, False),
                                      (16, 16, 2, False), (16, 16, 1, True)]:
        reader = Mock()
        reader.spec.return_value = oiio.ImageSpec(width, height, 3, oiio.FLOAT)
        reader.spec.return_value.depth = depth
        reader.spec.return_value.deep = deep
        with patch.object(film_backend.oiio, 'ImageInput') as input_type:
            input_type.open.return_value = reader
            with np.testing.assert_raises(ValueError):
                film_backend.process('invalid.exr', 'never.exr', {})
        reader.read_image.assert_not_called()
        reader.close.assert_called_once()


def check_exchange(folder):
    source, target = folder / 'source.exr', folder / 'rendered.exr'
    for channels, exposure in ((3, None), (3, 0.), (3, 1.), (4, None), (4, -1.)):
        chart = np.full((129, 8, channels), .25, np.float32)
        if channels == 4:
            chart[..., 3] = 1.
        with closing(oiio.ImageOutput.create(str(source))) as writer:
            assert writer.open(str(source), oiio.ImageSpec(8, 129, channels, oiio.FLOAT))
            assert writer.write_image(chart)

        def render(pixels):
            np.testing.assert_array_equal(pixels[..., 3], 1.)
            np.testing.assert_array_equal(pixels[..., :3], .25 * 2**(exposure or 0))
            return pixels + .125

        with patch.object(engine, 'render_rgba', new=render):
            film_backend.process(source, target, {}, raw_exposure=exposure)
        with closing(oiio.ImageInput.open(str(target))) as reader:
            result = reader.read_image(format=oiio.FLOAT)
        assert result.shape == (129, 8, 4 if exposure is not None else channels)
        np.testing.assert_array_equal(result[..., :3], .25 * 2**(exposure or 0) + .125)
        if result.shape[-1] == 4:
            np.testing.assert_array_equal(result[..., 3], 1.)
        target.unlink()

    def invalid(pixels):
        pixels[-1, -1, 0] = np.nan
        return pixels

    with patch.object(engine, 'render_rgba', new=invalid), np.testing.assert_raises(RuntimeError):
        film_backend.process(source, target, {})
    assert not target.exists()


check_headers()
with TemporaryDirectory() as tmp:
    check_metal_resources(Path(tmp))
    check_exchange(Path(tmp))
print('PASS missing and truncated Metal renderer resources')
print('PASS EXR dimensions before allocation, RGB/RGBA, direct exposure and final invalid pixel')
