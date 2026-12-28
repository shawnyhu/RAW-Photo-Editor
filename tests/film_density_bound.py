# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the Production grain tile margin against all bundled film curves."""
import json
from math import isfinite
from pathlib import Path
import tarfile


VENDOR = Path(__file__).resolve().parents[1] / 'blender_raw' / 'vendor' / 'spektrafilm'


def density_bound(profile):
    data = profile['data']
    if profile['info']['channel_model'] == 'bw':
        # bw-stock-model.patch rebuilds the layers from the fitted CDFs.
        # Each CDF is at most one. Cover every development time.
        model = data['density_curves_model']
        assert model['model_type'] in ('cdfs', 'norm_cdfs')
        rows = model['amplitudes']
        assert all(len(row) in (3, 4) and all(map(isfinite, row)) for row in rows)
        return max(sum(max(value, 0.) for value in row) for row in rows)

    # The shaders sum the nonnegative layer maxima for each channel. Cover
    # either RGB axis convention. The fourth slot is zero for colour stocks.
    layers = data['density_curves_layers']
    assert all(len(sample) == 3 and all(len(row) == 3 and all(map(isfinite, row))
                                        for row in sample) for sample in layers)
    maxima = [[max(max(0., sample[i][j]) for sample in layers) for j in range(3)]
              for i in range(3)]
    return max(max(map(sum, maxima)), max(map(sum, zip(*maxima))))


def check():
    films = json.loads((VENDOR / 'stock_defaults.json').read_bytes())['films']
    bounds = {}
    for filename in ('core-source.tar.gz', 'additional-stock-data.tar.gz'):
        with tarfile.open(VENDOR / filename) as archive:
            for member in archive:
                path = Path(member.name)
                if (path.parent.as_posix() != 'Resources/data/profiles'
                        or path.suffix != '.json' or path.stem not in films):
                    continue
                assert path.stem not in bounds, path
                bounds[path.stem] = density_bound(json.load(archive.extractfile(member)))
    assert len(films) == 64 and set(bounds) == set(films), set(films) ^ set(bounds)
    stock = max(bounds, key=bounds.get)
    # Include the maximum grainDensityMin allowed by SpektraAppBridge.mm.
    assert bounds[stock] + 1. < 16., (stock, bounds[stock])
    print(f'PASS {len(bounds)} films, largest channel bound {bounds[stock]:.6f} '
          f'({stock}) plus 1.0 density floor below 16.0')


if __name__ == '__main__':
    check()
