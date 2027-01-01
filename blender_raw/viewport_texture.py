# SPDX-License-Identifier: GPL-3.0-or-later
"""Upload exact crops of one bottom-up linear Film preview as draw time allows."""
from time import monotonic

import numpy as np


_DRAW_SECONDS = .003


def _quad(x, y, r, t):
    return ((x, y), (r, y), (r, t), (x, t))


def _crop(box, part, pixels):
    # Include the next sample across every internal edge for bilinear
    # filtering. Only the disjoint interiors contribute to the framebuffer.
    left, bottom, right, top = box
    w, h = right - left, top - bottom
    x, y, r, t = part
    x, y, r, t = x - left, y - bottom, r - left, t - bottom
    l0, b0, r0, t0 = max(0, x-1), max(0, y-1), min(w, r+1), min(h, t+1)
    tw, th = r0-l0, t0-b0
    return (np.ascontiguousarray(pixels[b0:t0, l0:r0]),
            _quad(x/w, y/h, r/w, t/h),
            _quad((x-l0)/tw, (y-b0)/th, (r-l0)/tw, (t-b0)/th))


def _upload(shader, box, part, pixels):
    import gpu
    from gpu_extras.batch import batch_for_shader

    data, coords, uv = _crop(box, part, pixels)
    height, width = data.shape[:2]
    buffer = gpu.types.Buffer('FLOAT', data.size, data.ravel())
    texture = gpu.types.GPUTexture((width, height), format='RGBA16F', data=buffer)
    batch = batch_for_shader(shader, 'TRIS', {'pos': coords, 'texCoord': uv},
                             indices=((0, 1, 2), (2, 3, 0)))
    return texture, batch


class Mosaic:
    """One visible box and its ordered, disjoint viewport_coverage.plan crops."""

    def __init__(self, box, pixels, parts):
        left, bottom, right, top = box
        if not parts or pixels.dtype != np.float32:
            raise ValueError('Invalid Film preview mosaic')
        self._box = box
        self._pending = list(parts)
        self._pixels = pixels.reshape(top - bottom, right - left, 4)
        self._textures = []
        self.total = len(parts)

    @property
    def ready(self):
        return len(self._textures)

    @property
    def complete(self):
        return not self._pending

    def _next(self, focus):
        if not self._textures or focus is None or len(self._pending) == 1:
            return self._pending[0]
        fx, fy = focus

        def distance(part):
            x, y, r, t = part
            return max(0, x-fx, fx-r)**2 + max(0, y-fy, fy-t)**2

        return min(self._pending, key=distance)

    def draw(self, position, width, height, *, focus=None):
        """Draw at the outer box's screen transform. Focus uses absolute photo pixels."""
        import gpu

        deadline = monotonic() + _DRAW_SECONDS
        shader = gpu.shader.from_builtin('IMAGE_SCENE_LINEAR_TO_REC709_SRGB')
        # Transform every vertex with the same matrix, even on subpixel pans.
        with gpu.matrix.push_pop():
            gpu.matrix.translate(position)
            gpu.matrix.scale((width, height))
            for texture, batch in self._textures:
                shader.uniform_sampler('image', texture)
                batch.draw(shader)
            # Make progress even if drawing existing pieces used the budget.
            while self._pending:
                part = self._next(focus)
                texture, batch = _upload(shader, self._box, part, self._pixels)
                shader.uniform_sampler('image', texture)
                batch.draw(shader)
                self._textures.append((texture, batch))
                self._pending.remove(part)
                if not self._pending:
                    self._pixels = None
                    break
                if monotonic() >= deadline:
                    break
