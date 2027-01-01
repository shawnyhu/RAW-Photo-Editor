# SPDX-License-Identifier: GPL-3.0-or-later
"""Upload exact crops of one bottom-up linear Film preview as draw time allows."""
from contextlib import contextmanager
from time import monotonic

import numpy as np


_DRAW_SECONDS = .003


def _crop(box, part, pixels):
    x, y, r, t = part
    left, bottom = box[:2]
    return np.ascontiguousarray(pixels[y-bottom:t-bottom, x-left:r-left])


def _texture(width, height, data=None):
    import gpu
    if data is not None:
        buffer = gpu.types.Buffer('FLOAT', data.size, data.ravel())
        return gpu.types.GPUTexture((width, height), format='RGBA16F', data=buffer)
    result = gpu.types.GPUTexture((width, height), format='RGBA16F')
    result.clear(format='FLOAT', value=(0., 0., 0., 0.))
    return result


@contextmanager
def _target(texture):
    """Blit only into the private, linear visible crop with no color transform."""
    import gpu
    from mathutils import Matrix
    target = gpu.types.GPUFrameBuffer(color_slots=(texture,))
    width, height = texture.width, texture.height
    viewport = gpu.state.viewport_get()
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        with target.bind(), gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
            gpu.state.viewport_set(0, 0, width, height)
            gpu.state.blend_set('NONE')
            gpu.state.depth_test_set('NONE')
            gpu.matrix.load_identity()
            gpu.matrix.load_projection_matrix(Matrix((
                (2/width, 0., 0., -1.), (0., 2/height, 0., -1.),
                (0., 0., 1., 0.), (0., 0., 0., 1.))))
            yield
    finally:
        gpu.state.viewport_set(*viewport)
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)


def _upload(box, part, pixels):
    from gpu_extras.presets import draw_texture_2d
    x, y, r, t = part
    texture = _texture(r-x, t-y, _crop(box, part, pixels))
    texture.filter_mode(False)
    draw_texture_2d(texture, (x-box[0], y-box[1]), r-x, t-y)


def _display(texture, position, width, height):
    from gpu_extras.presets import draw_texture_2d
    draw_texture_2d(texture, position, width, height, is_scene_linear_with_rec709_srgb_target=True)


class Mosaic:
    """One visible box and its ordered, disjoint viewport_coverage.plan crops."""

    def __init__(self, box, pixels, parts):
        left, bottom, right, top = box
        if not parts or pixels.dtype != np.float32:
            raise ValueError('Invalid Film preview mosaic')
        self._box = box
        self._pending = list(parts)
        self._pixels = pixels.reshape(top - bottom, right - left, 4)
        self._texture = None
        self.total = len(parts)

    @property
    def ready(self):
        return self.total - len(self._pending)

    @property
    def complete(self):
        return not self._pending

    def _next(self, focus):
        if not self.ready or focus is None or len(self._pending) == 1:
            return self._pending[0]
        fx, fy = focus

        def distance(part):
            x, y, r, t = part
            return max(0, x-fx, fx-r)**2 + max(0, y-fy, fy-t)**2

        return min(self._pending, key=distance)

    def advance(self, focus):
        """Stage one bounded batch without compositing over the current image."""
        if self._pending:
            deadline = monotonic() + _DRAW_SECONDS
            if self._texture is None:
                h, w = self._pixels.shape[:2]
                self._texture = _texture(w, h)
            # Each source pixel is written exactly once at 1:1. Hardware
            # interpolation and color conversion see one shared texture,
            # even when a fractional zoom crosses multiple tile boundaries.
            with _target(self._texture):
                while self._pending:
                    part = self._next(focus)
                    _upload(self._box, part, self._pixels)
                    self._pending.remove(part)
                    if not self._pending:
                        self._pixels = None
                        break
                    if monotonic() >= deadline:
                        break

    def draw(self, position, width, height, *, focus=None):
        """Draw at the outer box's screen transform. Focus uses absolute photo pixels."""
        self.advance(focus)
        _display(self._texture, position, width, height)
