# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed ARW6 decoder with a generated constant CFA, no photographs.

blender -b --offline-mode --python-exit-code 1 -P tests/sony_arw6_synthetic.py -- --installed
"""
from pathlib import Path
from struct import pack, pack_into
from tempfile import TemporaryDirectory

import numpy as np
import OpenImageIO as oiio
from bl_ext.user_default.raw_photo_editor import raw_backend


def arw6():
    # A single 128 x 64 tile. A zero byte count per record tells LibRaw to
    # synthesize zero wavelet coefficients, yielding a uniform nonzero image.
    header = bytearray(128)
    header[:16] = pack('>4s4x4H', b'A000', 128, 32, 16 << 4, 3 << 13 | 3 << 10)
    payload = bytearray()
    blocks = 64 // 16 + 1
    for group, (planes, count) in enumerate(((1, 3), (3, 3), (3, 3), (3, 3), (1, 1))):
        # One 16-byte header plus room for five (16 + 4*planes) bit records.
        controls = (blocks * (16 + 4 * planes) + 127) // 128
        packet = pack('>H3xBBHB6x', controls, 0x40, planes << 6, blocks, 0x10) + bytes(16 * controls)
        size = len(packet) // 16
        header[16 + 3*group:19 + 3*group] = (size * count).to_bytes(3, 'big')
        pos = 48 + 16 * group
        header[pos] = count
        header[pos + 1:pos + 1 + 3*count] = size.to_bytes(3, 'big') * count
        payload.extend(packet * count)
    strip = bytes(512) + header + payload

    # Little-endian TIFF, rotated clockwise, asymmetric default crop, synthetic
    # RGGB multipliers. Omitting every JPEG also exercises thumbnail fallback.
    tags = [
        (256, 3, 1, 128), (257, 3, 1, 64), (258, 3, 1, 14),
        (259, 3, 1, 32766), (262, 3, 1, 32803),
        (271, 2, 5, 512), (272, 2, 9, 520), (273, 4, 1, 1024),
        (274, 3, 1, 6), (277, 3, 1, 1), (278, 3, 1, 64), (279, 4, 1, len(strip)),
        (0x7313, 8, 4, 544), (33421, 3, 2, 2 | (2 << 16)), (33422, 1, 4, 0x02010100),
        (50719, 3, 2, 4 | (6 << 16)), (50720, 3, 2, 112 | (48 << 16)),
    ]
    tiff = bytearray(1024)
    tiff[:10] = pack('<2sHIH', b'II', 42, 8, len(tags))
    for i, entry in enumerate(tags):
        pack_into('<HHII', tiff, 10 + 12 * i, *entry)
    tiff[512:517] = b'SONY\0'
    tiff[520:529] = b'ILCE-7M5\0'
    tiff[544:552] = pack('<4h', 2048, 1024, 1024, 1536)
    return tiff + strip


with TemporaryDirectory(prefix='sony-arw6-') as folder:
    source = Path(folder) / 'constant.ARW'
    source.write_bytes(arw6())
    with raw_backend._native_frame(source, False, sony=True) as (camera, matrix, wb, sizes):
        assert camera.shape == (128, 64, 3) and camera.dtype == np.uint16
        np.testing.assert_allclose(camera, 2493, atol=1)
        assert wb == [2048, 1024, 1536, 1024]
        assert sizes.flip == 6 and raw_backend._valid_matrix(matrix)

    for preview, expected in ((False, (48, 112)), (True, (24, 56))):
        target = source.with_suffix(f'.{preview}.exr')
        settings = {'camera_input': 'AUTO', 'white_balance': 'CAMERA', 'preview': preview}
        assert raw_backend.decode(source, target, settings) == expected
        rgb = oiio.ImageBuf(str(target)).get_pixels(oiio.FLOAT)
        assert rgb.shape == (expected[1], expected[0], 3) and np.isfinite(rgb).all()
        np.testing.assert_allclose(rgb.mean(axis=(0, 1)), [.09854, .01958, .06390], atol=.0002)
        thumb = target.with_suffix('.jpg')
        assert raw_backend.thumbnail(source, thumb, import_preview=preview)
        assert oiio.ImageBuf(str(thumb)).get_pixels(oiio.UINT8).shape == (56, 24, 3)

    # At 60 px half the declared sensor (64) looks large enough, but the
    # active crop has only 56 px. Decode the full frame before filtering.
    for limit in (37, 56, 60, 112, 240):
        target = source.with_suffix(f'.{limit}.exr')
        edge = min(limit, 112)
        settings = {'camera_input': 'AUTO', 'preview_limit': limit}
        assert raw_backend.decode(source, target, settings) == (round(48 * edge / 112), edge)
        assert raw_backend.decode_metadata(target, include_source_edge=True)[2] == 112
print('PASS installed synthetic ARW6 sensor decode, rotation, crop, adaptive sizing, WB and thumbnails')
