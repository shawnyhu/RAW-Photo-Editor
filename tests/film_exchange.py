# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed EXR exchange, including failures before read and after rendering."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    catalog, export_memory, film_backend, spektrafilm_engine as engine,
)


def check_decode_release(folder):
    path = folder / 'owned.exr'
    path.touch()
    image = Mock(library=None, has_data=True, is_dirty=False, source='FILE', type='IMAGE',
                 packed_file=None, use_multiview=False, is_float=True, filepath=str(path),
                 size=(6000, 4000))
    image.get.return_value = 'owned'
    for prop, bad in (('library', object()), ('has_data', False), ('is_dirty', True),
                      ('source', 'GENERATED'), ('is_float', False), ('packed_file', object()),
                      ('size', (4000, 4000)), ('use_multiview', True)):
        with patch.object(image, prop, bad):
            assert not export_memory._release_pixels(image)
    image.get.return_value = 'wrong'
    assert not export_memory._release_pixels(image)
    image.buffers_free.assert_not_called()
    image.get.return_value = 'owned'
    image.buffers_free.side_effect = lambda: setattr(image, 'has_data', False)
    assert export_memory._release_pixels(image) == 24_000_000
    image.get.assert_called_with(catalog._CACHE_KEY)
    image.buffers_free.assert_called_once()
    image.has_data = True
    path.unlink()
    assert not export_memory._release_pixels(image)
    image.buffers_free.assert_called_once()


def check_captured_portrait(folder):
    """Full-size masks may be dropped but must never enlarge the Film budget."""
    mask_path = folder / 'result.exr'
    decoded_path = folder / 'decoded.exr'
    chart = np.arange(89*53*3, dtype=np.float32).reshape(89, 53, 3) / 32768.
    source = oiio.ImageBuf(chart)
    assert source.write(str(mask_path), oiio.HALF)
    assert source.write(str(decoded_path), oiio.FLOAT)
    decoded = bpy.data.images.load(str(decoded_path), check_existing=False)
    mask = bpy.data.images.load(str(mask_path), check_existing=False)
    try:
        mask.colorspace_settings.name = 'Non-Color'
        decoded[catalog._CACHE_KEY] = decoded_path.stem
        images = (decoded, mask)
        expected = [tuple(im.pixels[:]) for im in images]
        assert all(im.has_data for im in images)
        scene, effect = Mock(), Mock()
        node = Mock()
        node.node_tree.nodes.get.return_value = Mock(bl_idname='CompositorNodeImage', image=decoded)
        masks = [(mask, mask_path)]
        release = export_memory.release_captured_inputs
        with (patch.object(export_memory.scene_pipeline, 'effects', return_value=[effect]),
              patch.object(export_memory.native_effects, 'effect_node', return_value=node)):
            scene.render.engine = 'BLENDER_WORKBENCH'
            assert not release(scene, masks)
            scene.render.engine = export_memory._PhotoSource.bl_idname
            assert not release(scene)  # Small decode without a portrait.
            assert not export_memory._release_pixels(mask, mask_path=decoded_path)
            assert all(im.has_data for im in images)
            assert release(scene, masks) == 89*53
            assert not any(im.has_data for im in images)
            assert not release(scene, masks)  # Checking does not fault the buffers in.
            assert not any(im.has_data for im in images)
            assert [tuple(im.pixels[:]) for im in images] == expected
            decoded[catalog._CACHE_KEY] = 'unrelated'
            assert not release(scene, masks)  # Mask release alone grants no allowance.
            assert decoded.has_data and not mask.has_data
    finally:
        bpy.data.images.remove(mask)
        bpy.data.images.remove(decoded)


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


def check_bake(folder):
    """A single non-opaque pixel in the final strip must preserve coverage."""
    source, target = folder / 'source.exr', folder / 'bake.exr'
    almost_one = np.nextafter(np.float32(1), np.float32(0))
    for coverage in (1., almost_one, .5, 0., np.nan):
        chart = np.ones((129, 27, 4), np.float32)
        if coverage == 0.:
            chart.fill(0.)
        else:
            chart[-1, -1, 3] = coverage
        chart[..., :3] = chart[..., 3:] * np.array([2., .5, -.25], np.float32)
        with closing(oiio.ImageOutput.create(str(source))) as writer:
            assert writer.open(str(source), oiio.ImageSpec(27, 129, 4, oiio.FLOAT))
            assert writer.write_image(chart)
        with patch.object(engine, 'render_rgba', new=lambda rgba: rgba):
            if np.isnan(coverage):
                with np.testing.assert_raises(RuntimeError):
                    film_backend.process(source, target, {}, temporary=True)
                assert not target.exists()
                continue
            film_backend.process(source, target, {}, temporary=True)
        with closing(oiio.ImageInput.open(str(target))) as reader:
            assert reader.spec().nchannels == 4
        image = bpy.data.images.load(str(target), check_existing=False)
        try:
            image.colorspace_settings.name = 'Linear Rec.709'
            image.alpha_mode = 'PREMUL'
            actual = np.empty_like(chart)
            image.pixels.foreach_get(actual.ravel())
            np.testing.assert_array_equal(actual[::-1], chart)
        finally:
            bpy.data.images.remove(image)
        target.unlink()


def check_private_image(folder):
    """Require exact RGBA bytes and orientation, and the original disk fallback."""
    source, target = folder / 'source.exr', folder / 'private.exr'
    rng = np.random.default_rng(872)
    for rows, width in [(1, 8), (64, 137), (129, 1291)]:
        chart = rng.uniform(-.25, 3., (rows, width, 4)).astype(np.float32)
        for alpha in (1., np.nextafter(np.float32(1), np.float32(0)), 0.):
            chart[..., 3] = 1.
            chart[-1, -1, 3] = alpha
            with closing(oiio.ImageOutput.create(str(source))) as writer:
                assert writer.open(str(source), oiio.ImageSpec(width, rows, 4, oiio.FLOAT))
                assert writer.write_image(chart)
            with patch.object(engine, 'render_rgba', new=lambda rgba: rgba.copy()):
                image = film_backend.process(source, target, {}, temporary=True, memory=True)
            if alpha != 1.:
                assert image == (width, rows) and target.is_file()
                target.unlink()
                continue
            assert isinstance(image, bpy.types.Image) and not target.exists()
            try:
                assert image.is_float and image.colorspace_settings.name == 'Linear Rec.709'
                actual = np.empty_like(chart)
                image.pixels.foreach_get(actual.ravel())
                assert actual[::-1].tobytes() == chart.tobytes()
            finally:
                bpy.data.images.remove(image)


check_headers()
with TemporaryDirectory() as tmp:
    check_decode_release(Path(tmp))
    print('PASS release only large reloadable clean private EXR buffers')
    check_metal_resources(Path(tmp))
    check_exchange(Path(tmp))
    check_bake(Path(tmp))
    if bpy.app.background:
        check_captured_portrait(Path(tmp))
        print('PASS release portrait before Film and exact reload without extending result budget')
        check_private_image(Path(tmp))
        print('PASS private float image orientation, exact HDR pixels and alpha fallback')
print('PASS private film EXR round trip, opaque, near-opaque, partial, transparent and invalid coverage')
print('PASS missing and truncated Metal renderer resources')
print('PASS EXR dimensions before allocation, RGB/RGBA, direct exposure and final invalid pixel')
