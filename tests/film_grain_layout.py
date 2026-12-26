# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate grain tables. Use -- --pixels [--hashes FILE] for native float32 renders."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tarfile

import bpy
import numpy as np

from bl_ext.user_default.raw_photo_editor import film_node, spektrafilm_engine as engine
from bl_ext.user_default.raw_photo_editor.vendor.spektrafilm.grain_layout import channel_first


VENDOR = Path(engine.__file__).parent / 'vendor' / 'spektrafilm'


def check_tables():
    # Inspect the native catalog order, not the alphabetical JSON ordering.
    films, _ = engine.stocks()
    assert len(films) == 64
    areas = json.loads((VENDOR / 'stock_grain_areas.json').read_bytes())
    transposed = set()
    checked = set()
    for filename in ('core-source.tar.gz', 'additional-stock-data.tar.gz'):
        with tarfile.open(VENDOR / filename) as archive:
            for entry in archive:
                path = Path(entry.name)
                if path.parent.as_posix() != 'Resources/data/profiles' or path.stem not in films:
                    continue
                stock = path.stem
                profile = json.load(archive.extractfile(entry))
                checked.add(stock)
                if profile['info']['channel_model'] == 'bw':
                    assert not channel_first(profile)
                    continue
                data = profile['data']
                layers = np.asarray(data['density_curves_layers'])
                if channel_first(profile):
                    transposed.add(stock)
                    layers = layers.swapaxes(1, 2)
                np.testing.assert_allclose(layers.sum(axis=1), data['density_curves'],
                                           rtol=0, atol=.03, err_msg=stock)
                # Recover the specified RMS granularity at a 48 µm aperture
                # from the actual particle areas in the node recommendations.
                record = engine.stock_defaults(stock)
                p = record['parameters']
                area = p['grainParticleAreaUm2'] * np.asarray(p['grainParticleScale'])
                np.testing.assert_allclose(area, areas[stock], err_msg=stock)
                maximum = layers.max(axis=0)
                fraction = maximum / maximum.sum(axis=0)
                floor = fraction * p['grainDensityMin']
                particle = np.outer(p['grainParticleScaleLayers'], area)
                count = np.pi * 24**2 * fraction / particle
                density = layers + floor
                variance = density * (maximum + floor - density * p['grainUniformity']) / count
                rms = 1000 * np.sqrt(variance.sum(axis=1).max(axis=0))
                np.testing.assert_allclose(rms, record['provenance']['grain_rms_at_48um'], err_msg=stock)
    assert checked == set(films)
    assert len(transposed) == 23 and 'fujifilm_eterna_250' in transposed
    assert 'fujifilm_eterna_500' not in transposed and not set(films[:20]) & transposed
    mask = sum(1 << films.index(stock) for stock in transposed)
    metal = (VENDOR / 'SpektraFilm.metal').read_text(encoding='utf-8')
    vulkan = (VENDOR / 'shaders' / 'SpektraGrain.comp.spv').read_bytes()
    for word in (mask & 0xffffffff, mask >> 32):
        assert f'0x{word:08x}u' in metal and struct.pack('<I', word) in vulkan
    print('PASS 64 grain layouts, 56 RGB RMS calibrations and both shader masks', flush=True)
    return transposed


def check_pixels(transposed):
    assert not engine.backend_error(), engine.backend_error()
    tree = bpy.data.node_groups.new('Grain regression', 'CompositorNodeTree')
    node = tree.nodes.new(film_node.FILM_TYPE)
    patches = np.array([[v]*3 for v in (.02, .09, .18, .5, .8)] +
                       [[.2, .04, .04], [.04, .2, .04], [.04, .04, .2]], dtype=np.float32)
    image = np.tile(np.repeat(patches, 16, axis=0)[None], (24, 1, 1))
    errors = {}
    hashes = {}
    with engine.preview_session():
        for stock in engine.stocks()[0]:
            film_node.apply_stock_defaults(node, stock)
            clean = engine.render(image, **film_node.recipe(node))
            node.grain = True
            recipe = film_node.recipe(node)
            assert recipe['grain_model'] == 1, stock
            grained = engine.render(image, **recipe)
            if '--hashes' in sys.argv:
                hashes[stock] = [hashlib.sha256(x.tobytes()).hexdigest() for x in (clean, grained)]
            delta = grained - clean
            assert np.isfinite(delta).all() and np.max(np.abs(delta)) > 1e-7, stock
            # Exclude patch boundaries so optical blur is not a colour error.
            interiors = delta.reshape(24, -1, 16, 3)[2:-2, :, 2:-2]
            largest = np.abs(interiors.mean(axis=(0, 2))).max()
            assert largest < (.01 if stock in transposed else .04), (stock, largest)
            errors[stock] = largest
    if hashes:
        path = Path(sys.argv[sys.argv.index('--hashes') + 1])
        path.write_text(json.dumps(hashes, indent=2, sort_keys=True), encoding='utf-8')
    print('PASS 64 Production grain renders vs. clean, largest patch mean shifts',
          max(errors[s] for s in transposed), 'corrected,', max(errors.values()), 'overall', flush=True)


corrected = check_tables()
if '--pixels' in sys.argv:
    check_pixels(corrected)
