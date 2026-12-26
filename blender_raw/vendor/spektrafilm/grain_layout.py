# SPDX-License-Identifier: GPL-3.0-or-later
"""Identify colour emulsion axes once for both GPU shaders and the RMS inversion."""
import json
from pathlib import Path
import sys

import numpy as np


def channel_first(profile):
    """Recover the axis by comparing both possible layer sums to measured density."""
    info, data = profile["info"], profile["data"]
    if info["channel_model"] == "bw":
        return False  # B&W stores development times. It has a separate CDF fit.
    layers = np.asarray(data["density_curves_layers"], dtype=float)
    density = np.asarray(data["density_curves"], dtype=float)
    if layers.shape != (len(density), 3, 3) or density.shape != (len(density), 3):
        raise ValueError(f"Unexpected RGB curve shape in {info['stock']}")
    # In the pinned colour profiles the correct axis has maximum absolute
    # residual below 0.03 OD. The other exceeds 0.39. Reject ambiguous updates.
    errors = [np.max(np.abs(layers.sum(axis=axis) - density)) for axis in (1, 2)]
    if not (min(errors) < .05 and max(errors) > .1):
        raise ValueError(f"Ambiguous grain axes in {info['stock']}: {errors}")
    return errors[1] < errors[0]


def write_masks(root, films):
    """Use the same stock order as the packed Metal and Vulkan libraries."""
    if len(films) > 64:
        raise ValueError("Extend the two shader masks before adding more stocks")
    mask = 0
    for index, stock in enumerate(films):
        profile = json.loads((root / "Resources/data/profiles" / f"{stock}.json").read_bytes())
        if channel_first(profile):
            mask |= 1 << index
    for filename in ("shaders/SpektraFilm.metal", "shaders/vulkan/SpektraGrain.comp"):
        path = root / filename
        source = path.read_text(encoding="utf-8")
        for label, shift in (("LOW", 0), ("HIGH", 32)):
            token = "GRAIN_CHANNEL_FIRST_" + label
            if source.count(token) != 1:
                raise ValueError(f"Missing or duplicate {token} in {path}")
            source = source.replace(token, f"0x{(mask >> shift) & 0xffffffff:08x}u")
        path.write_text(source, encoding="utf-8", newline="\n")
    return mask


if __name__ == "__main__":
    # Run from the extracted and patched native source directory.
    sys.path.insert(0, str(Path.cwd() / "tools"))
    from ofx_stock_lists import FILMS

    print(f"Channel-first RGB film mask: {write_masks(Path.cwd(), FILMS):016x}")
