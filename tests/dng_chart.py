# SPDX-License-Identifier: GPL-3.0-or-later
"""Encode a synthetic sRGB test chart as single-plane, uncompressed RGGB DNG."""
from struct import pack

import numpy as np


def write(path, rgb):
    """Write a raw sensor plane with no embedded thumbnail or developed RGB."""
    height, width, channels = rgb.shape
    assert channels == 3 and rgb.dtype == np.uint8 and not (width % 2 or height % 2)
    code = np.arange(256) / 255.
    linear = np.where(code <= .04045, code / 12.92, ((code + .055) / 1.055) ** 2.4)
    lut = np.rint(linear * 65535).astype('<u2')
    sensor = np.empty((height, width), dtype='<u2')
    for y, x, channel in ((0, 0, 0), (0, 1, 1), (1, 0, 1), (1, 1, 2)):
        sensor[y::2, x::2] = lut[rgb[y::2, x::2, channel]]

    # Classic TIFF, little endian. Keep this fixture independent of TIFF
    # writers on the host Blender installation. A single strip follows IFD0.
    # ColorMatrix1 transforms D65 XYZ to this test sensor's linear RGB.
    matrix = (32404542, -15371385, -4985314, -9692660, 18760108, 415560, 556434, -2040259, 10572252)
    tags = [
        (254, 4, pack('<I', 0)),
        (256, 4, pack('<I', width)), (257, 4, pack('<I', height)),
        (258, 3, pack('<H', 16)), (259, 3, pack('<H', 1)), (262, 3, pack('<H', 32803)),
        (271, 2, b'RPE\0'), (272, 2, b'Sensor Chart\0'),
        (273, 4, pack('<I', 0)),  # StripOffsets, set below
        (274, 3, pack('<H', 1)), (277, 3, pack('<H', 1)),
        (278, 4, pack('<I', height)), (279, 4, pack('<I', sensor.nbytes)),
        (284, 3, pack('<H', 1)), (33421, 3, pack('<HH', 2, 2)),
        (33422, 1, bytes((0, 1, 1, 2))),
        (50706, 1, bytes((1, 4, 0, 0))), (50707, 1, bytes((1, 1, 0, 0))),
        (50708, 2, b'RPE Sensor Chart\0'), (50717, 4, pack('<I', 65535)),
        (50721, 10, b''.join(pack('<ii', v, 10000000) for v in matrix)),
        (50728, 5, pack('<II', 1, 1) * 3), (50778, 3, pack('<H', 21)),
    ]
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 10: 8}
    header = bytearray(pack('<2sHIH', b'II', 42, 8, len(tags)))
    extra = bytearray()
    base = len(header) + len(tags) * 12 + 4
    for tag, kind, value in tags:
        header += pack('<HHI', tag, kind, len(value) // sizes[kind])
        if tag == 273:
            strip = len(header)
        if len(value) > 4:
            header += pack('<I', base + len(extra))
            extra += value + bytes(len(value) % 2)
        else:
            header += value.ljust(4, b'\0')
    header += bytes(4) + extra
    header[strip:strip+4] = pack('<I', len(header))
    with path.open('wb') as output:
        output.write(header)
        output.write(sensor)
