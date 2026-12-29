# SPDX-License-Identifier: GPL-3.0-or-later
"""Cost of a second Film process. No images, file paths or Blender references."""

from collections import deque
from dataclasses import dataclass
from math import isfinite
from statistics import median


# Rolling times are local to this Blender process. Separate cold detail startup
# from whole-frame service: a slow tile must not make the next tile more likely.
_whole = deque(maxlen=32)
_cold = deque(maxlen=16)


def _estimate(samples, key, area, fallback):
    # Compare similar crops only. Device startup and fixed costs don't scale
    # with area, so use measured wall times instead of extrapolating far.
    recent = [seconds for kind, pixels, seconds in reversed(samples)
              if kind == key and .8 * pixels <= area <= 1.25 * pixels]
    return median(recent[:5]) if recent else fallback


@dataclass
class Scan:
    key: tuple
    size: tuple
    started: float
    overlapped: bool = False

    @classmethod
    def begin(cls, device, recipe, size, now):
        # Different stocks and effects can have different spatial costs. A
        # hash collision can only change scheduling, never identify pixels.
        settings = hash(repr({k: v for k, v in recipe.items() if k != 'frame'}))
        return cls((device, bool(recipe.get('grain')), settings), size, now)

    @property
    def area(self):
        return self.size[0] * self.size[1]

    def finished(self, size, seconds):
        # Include only validated, uncontended full scans. The worker clock
        # excludes time waiting in the inbox, Blender binding and compositing.
        if (not self.overlapped and isinstance(size, (tuple, list)) and self.size == tuple(size)
                and isinstance(seconds, (float, int)) and isfinite(seconds) and 0 < seconds < 300):
            _whole.append((self.key, self.area, seconds))

    def painted(self, area, seconds):
        if area > 0 and isfinite(seconds) and 0 < seconds < 300:
            _cold.append((self.key, area, seconds))

    def window(self, now, tile_pixels):
        """Return remaining service and a cold tile budget, in seconds."""
        device, grain, _ = self.key
        # Initial estimates only. beta.11 completed 8.64 MP Production in
        # ~3.5–4.3 s on Metal vs >30 s on software Vulkan. Never apply the
        # software rate to a Windows GPU. Prefer finishing the frame on ties.
        if device == 'software':
            rate, startup = (4. if grain else 1.), 11.
        elif device == 'metal':
            rate, startup = (.40 if grain else .17), 3.6
        else:
            rate, startup = (.30 if grain else .13), 2.6
        whole = _estimate(_whole, self.key, self.area, rate * self.area / 1e6)
        cold = _estimate(_cold, self.key, tile_pixels, startup + rate * tile_pixels / 1e6)
        # Leave time for scheduler and display jitter before the full result
        # invalidates the overlay. A missed deadline is not an excuse to retry.
        return max(0., whole - max(0., now - self.started)), cold + max(.15, .1 * cold)
