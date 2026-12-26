# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed Gallery, mixed developments and real background renders."""
from contextlib import closing
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import bpy
import numpy as np
import OpenImageIO as oiio

from bl_ext.user_default.raw_photo_editor import (
    adjustments, catalog, compositor, crop_node, filters, import_preview, jobs, metering,
    naming, native_effects, operators, raw_backend, worker,
)


def read(path):
    with closing(oiio.ImageInput.open(str(path))) as source:
        return source.read_image(format=oiio.FLOAT)


def make(path, pixels, kind):
    h, w, n = pixels.shape
    spec = oiio.ImageSpec(w, h, n, kind)
    if n == 4:
        spec.attribute('oiio:UnassociatedAlpha', 1)
    with closing(oiio.ImageOutput.create(str(path))) as out:
        assert out.open(str(path), spec)
        assert out.write_image(pixels)


def developer(photo):
    effects = photo.scene.compositor_effects
    assert native_effects.effect_node(effects[0]).photo_uid == photo.uid
    node = native_effects.effect_node(effects[1])
    assert node.bl_idname == compositor.DEVELOPER_TYPE
    return node


def export(photos, folder):
    try:
        jobs.start_export(bpy.context, photos, folder)
        deadline = time.monotonic()+180
        while jobs.export_running():
            assert time.monotonic() < deadline, jobs.export_status()
            jobs._poll_export()
            time.sleep(.05)
        assert not jobs.export_details(), jobs.export_details()
    finally:
        jobs.cancel_export()


def developer_checks(photo):
    node = developer(photo)
    base = catalog.request(photo, 'full')
    assert base['key'] == catalog.request(photo, 'full', recipe=node)['key']
    reference = read(catalog.ensure_full(bpy.context, photo).filepath)
    opts = dict(tree_name=node.id_data.name, node_name=node.name)
    assert bpy.ops.blender_raw.smart_exposure(**opts) == {'FINISHED'}
    assert abs(node.node_tree.nodes['Meter Offset'].inputs[1].default_value -
               metering.exposure_ev('SMART', photo.image)) < 1e-5
    node.auto_exposure = 'AS_SHOT'
    node.white_balance = 'CUSTOM'
    node.temperature, node.tint = 5500, 0
    def pixels():
        return read(catalog.ensure_developer_full(bpy.context, photo, node).filepath)
    np.testing.assert_array_equal(reference, pixels())
    node.temperature = 7100
    changed = pixels()
    assert changed[50, 60, 0] > reference[50, 60, 0]
    np.testing.assert_array_equal(reference[..., 3], changed[..., 3])
    for mode in ('AUTO', 'SAMPLE'):
        node.neutral_x, node.neutral_y = .5, .5
        node.white_balance = mode
        neutral = pixels()[50, 60, :3]
        assert np.ptp(neutral) < 2e-5, (mode, neutral)
    node.white_balance = 'CAMERA'
    assert bpy.ops.blender_raw.step_exposure(step=1, **opts) == {'FINISHED'}
    return reference


def run(folder):
    ctx = bpy.context
    names = ['chart.dng', 'chart.JPG', 'alpha.png', 'deep.tiff']
    (folder/names[0]).write_bytes(gzip.decompress(
        (Path(__file__).parent/'fixtures/highlight-chart.dng.gz').read_bytes()))
    rgba = np.full((100, 120, 4), (.44, .51, .62, .5), dtype=np.float32)
    rgba[:, :30] = (1, .9, .04, 0)
    rgba[:20, 90:, 3] = 1
    make(folder/names[1], rgba[..., :3].copy(), oiio.UINT8)
    make(folder/names[2], rgba, oiio.UINT16)
    make(folder/names[3], rgba[..., :3].copy(), oiio.UINT16)
    (folder/'ignored.txt').touch()
    assert {entry.name for entry in import_preview._entries(folder, '', False, '', False, 0)} == set(names)
    assert all('*.'+Path(name).suffix[1:].lower() in operators.PHOTO_FILTER.split(';') for name in names)
    result = bpy.ops.blender_raw.import_photos(directory=str(folder), files=[{'name': n} for n in names])
    assert result == {'FINISHED'}
    lib = catalog.library(ctx)
    raw, jpg, png, tif = lib.photos
    for name, p in zip(names, lib.photos):
        assert p.name == name and p.scene
        lib.format_filter = Path(name).suffix[1:].upper()
        assert [q for _, q in filters.filtered(lib)] == [p]
        if p != raw:
            req = catalog.request(p, 'thumb')
            worker.process_image(req)
            assert read(req['output']).shape == (100, 120, 3)
            lib.preview_resolution = '50'
            req = catalog.request(p, 'preview')
            assert req['settings']['camera_input'] == 'IMAGE'
            worker.process_image(req)
            assert tuple(catalog.apply_image(p, req).size) == (60, 50)
        assert catalog.is_raster(p) == (p != raw)
    lib.format_filter = 'ALL'
    # Pasting a RAW-specific profile cannot replace the destination Reader or
    # require a missing DCP to open, pack or export a developed photo.
    source = developer(raw)
    source.camera_input, source.profile_path, source.look = 'DCP', str(folder/'absent.dcp'), 'PROFILE'
    adjustments.copy(ctx, raw)
    assert adjustments.paste(ctx, [jpg, png, tif]) == 3
    adjustments.clear()
    source.camera_input, source.look = 'AUTO', 'NONE'
    assert catalog.request(raw, 'full', recipe=source)['settings']['camera_input'] == 'AUTO'
    assert developer(jpg).image_look == 'NONE'
    assert not any(b['profiles'] for b in jobs._export_bindings(lib.photos, lib).values())
    reference = developer_checks(png)
    np.testing.assert_allclose(reference[:, :30], 0, atol=1e-7)
    np.testing.assert_allclose(reference[50, 60, 3], .5, atol=1e-5)
    # Hidden gold pixels must contribute nothing to metering.
    rgb = reference[50, 60, :3] / reference[50, 60, 3]
    for mode in ('GLOBAL', 'CENTER', 'SPOT'):
        expected = np.log2(.18 / (rgb @ (.2126, .7152, .0722)))
        assert abs(metering.exposure_ev(mode, png.image)-expected) < .001
    transform = native_effects.effect_node(native_effects.create_effect(png.scene, crop_node.TYPE))
    assert bpy.ops.blender_raw.orient(tree_name=transform.id_data.name, node_name=transform.name,
                                       action='CW') == {'FINISHED'}
    cube = folder/'half.cube'
    cube.write_text('LUT_3D_SIZE 2\n' + ''.join(f'{i%2/2} {i//2%2/2} {i//4/2}\n' for i in range(8)))
    node = developer(tif)
    node.image_look, node.lut_path, node.lut_space = 'LUT', str(cube), 'LINEAR'
    assert node.look == 'LUT'
    catalog.pack_photo(tif)
    assert node.lut_blob
    (folder/names[3]).unlink()
    cube.unlink()
    lib.overwrite_exports = True
    original = (folder/names[1]).read_bytes()
    assert Path(naming.export_items([raw], folder, '.jpg', lib)[0]['path']).name == 'chart-2.jpg'
    for photo in lib.photos:
        settings = photo.scene.render.image_settings
        settings.file_format, settings.color_depth, settings.color_mode = 'OPEN_EXR', '32', 'RGBA'
        photo.scene.render.compositor_precision = 'FULL'
    project = folder/'mixed.blend'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(project)) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=str(project), load_ui=False) == {'FINISHED'}
    lib = catalog.library(ctx)
    raw, jpg, png, tif = lib.photos
    assert tif.packed and catalog.is_raster(tif)
    out = folder/'out'
    export(lib.photos, out)
    assert len(list(out.glob('*.exr'))) == len(names)
    assert np.isfinite(read(out/'chart.exr')).all()
    jpg_encoded = read(folder/names[1])
    for pixels, path, gain in [(jpg_encoded, 'chart-2.exr', 1),
                               (np.round(rgba[..., :3]*65535)/65535, 'deep.exr', .5)]:
        linear = np.where(pixels <= .04045, pixels / 12.92, ((pixels+.055) / 1.055)**2.4)
        np.testing.assert_allclose(read(out/path)[..., :3], linear*gain, atol=2e-5)
    reference[..., :3] *= 2**(1/3)
    np.testing.assert_allclose(read(out/'alpha.exr'), np.rot90(reference, -1), atol=2e-5)
    settings = jpg.scene.render.image_settings
    settings.file_format, settings.color_mode = 'JPEG', 'RGB'
    export([jpg], folder)
    assert (folder/'chart-2.jpg').is_file() and (folder/names[1]).read_bytes() == original
    assert bpy.ops.blender_raw.relink_photo(uid=jpg.uid, filepath=str(folder/'alpha.png')) == {'FINISHED'}
    assert catalog.is_raster(jpg) and tuple(catalog.ensure_full(ctx, jpg).size) == (120, 100)
    print('PASS mixed Gallery, image WB, Smart, alpha, packed LUT, Transform, full batch and original protection')


with TemporaryDirectory() as temp:
    run(Path(temp))
