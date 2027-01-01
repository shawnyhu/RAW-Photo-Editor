# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with Python for scheduling or in a Blender window for GPU parity.

blender --offline-mode --python-exit-code 1 -P tests/viewport_texture.py
Append -- --source to test a local checkout with factory settings.
"""
from contextlib import nullcontext
from importlib.util import find_spec
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

if find_spec('bpy') is None or '--source' in sys.argv:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender_raw'))
    import viewport_texture as textures
    from viewport_coverage import plan
else:
    from bl_ext.user_default.raw_photo_editor import viewport_texture as textures
    from bl_ext.user_default.raw_photo_editor.viewport_coverage import plan


WIDTH, HEIGHT = 723, 689
BOX = (701, 233, 701 + WIDTH, 233 + HEIGHT)
PARTS = plan(BOX, (.5, .5), (2 * BOX[0] + WIDTH, 2 * BOX[1] + HEIGHT))


def chart():
    # High-frequency color and partially transparent edges expose UV
    # shifts, missing pixels and accidental double blending.
    y, x = np.ogrid[:HEIGHT, :WIDTH]
    pixels = np.empty((HEIGHT, WIDTH, 4), dtype=np.float32)
    pixels[..., 0] = .15 + .7 * (x % 2)
    pixels[..., 1] = .13 + .69 * (y % 2)
    pixels[..., 2] = .18 + .64 * ((x + y) % 2)
    pixels[..., 3] = .4 + .4 * ((x + y) % 3) / 2.
    return pixels


def check_upload(pixels):
    assert len(PARTS) == 5
    for part in PARTS:
        x, y, r, t = part
        x, y, r, t = x-BOX[0], y-BOX[1], r-BOX[0], t-BOX[1]
        data = textures._crop(BOX, part, pixels)
        assert data.flags.c_contiguous
        np.testing.assert_array_equal(data, pixels[y:t, x:r])

    order = []

    def upload(box, part, frame):
        assert box == BOX and np.shares_memory(frame, pixels)
        order.append(part)

    with (patch.object(textures, '_texture', return_value=object()) as allocate,
          patch.object(textures, '_target', side_effect=lambda _: nullcontext()),
          patch.object(textures, '_display') as display,
          patch.object(textures, '_upload', upload),
          patch.object(textures, 'monotonic', side_effect=[0., .004, .1, .104, .2, .201, .202, .3])):
        mosaic = textures.Mosaic(BOX, pixels.ravel(), PARTS)
        target = PARTS[-1]
        focus = ((target[0]+target[2])/2, (target[1]+target[3])/2)
        mosaic.draw((8, 12), WIDTH, HEIGHT)
        assert order == [PARTS[0]] and mosaic.ready == 1 and mosaic.total == 5
        mosaic.draw((8, 12), WIDTH, HEIGHT, focus=focus)
        assert order[-1] == target and mosaic.ready == 2 and not mosaic.complete
        mosaic.draw((8, 12), WIDTH, HEIGHT)
        assert mosaic.complete and mosaic.ready == 5 and mosaic._pixels is None
        mosaic.draw((15, -40), WIDTH*2, HEIGHT*2)
        assert len(order) == len(set(order)) == 5
        assert display.call_count == 4 and allocate.call_count == 1
    print('PASS exact texels, draw budget, focus change, texture reuse and CPU release')


def check_gpu(pixels):
    import gpu
    from gpu_extras.presets import draw_texture_2d
    from mathutils import Matrix

    width, height = 1007, 954
    projection = Matrix(((2/width, 0., 0., -1.), (0., 2/height, 0., -1.),
                         (0., 0., 1., 0.), (0., 0., 0., 1.)))
    buffer = gpu.types.Buffer('FLOAT', pixels.size, pixels.ravel())
    reference = gpu.types.GPUTexture((WIDTH, HEIGHT), format='RGBA16F', data=buffer)
    target = gpu.types.GPUOffScreen(width, height, format='RGBA32F')
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        with target.bind(), gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
            gpu.matrix.load_identity()
            gpu.matrix.load_projection_matrix(projection)
            gpu.state.blend_set('ALPHA')
            gpu.state.depth_test_set('NONE')
            frame = gpu.state.active_framebuffer_get()

            def render(draw):
                frame.clear(color=(.04, .02, .03, 1.))
                draw()
                assert gpu.state.blend_get() == 'ALPHA' and gpu.state.depth_test_get() == 'NONE'
                assert gpu.matrix.get_model_view_matrix() == Matrix.Identity(4)
                assert gpu.matrix.get_projection_matrix() == projection
                return np.array(frame.read_color(0, 0, width, height, 4, 0, 'FLOAT'))

            mosaic = textures.Mosaic(BOX, pixels.ravel(), PARTS)
            for pos, scale in (((5., 7.), 1.), ((10.25, 13.125), 1.31), ((-34.3, -87.6), 1.125)):
                args = pos, WIDTH * scale, HEIGHT * scale
                expected = render(lambda: draw_texture_2d(reference, *args, True))
                assert np.ptp(expected) > .4
                actual = render(lambda: mosaic.draw(*args))
                while not mosaic.complete:
                    actual = render(lambda: mosaic.draw(*args))
                error = float(np.max(np.abs(actual - expected)))
                print('GPU', gpu.platform.renderer_get(), 'scale', scale, 'max_error', error, flush=True)
                assert error < .0003
            if '--source' not in sys.argv:
                # Compare the original two-layer blend with the culling
                # decision at the opaque boundary and inside a feather.
                from bl_ext.user_default.raw_photo_editor import film_session, viewport_tile as tiles
                size = (2400, 1800)
                foreground = pixels.copy()
                foreground[..., 3] = 1.
                assert film_session._display_pixels(foreground, dict(box=BOX, size=size), None)
                texture = textures._texture(WIDTH, HEIGHT, foreground)
                layers = (tiles._Tile(BOX, None, texture=reference), tiles._Tile(BOX, None, texture=texture))
                scale = 1.875
                for offset, count in ((48., 1), (18.125, 2)):
                    args = (-offset*scale, -offset*scale), WIDTH*scale, HEIGHT*scale
                    left, bottom = BOX[0] + offset, BOX[1] + offset
                    visible = (left, bottom, left + width/scale, bottom + height/scale)
                    selected = tiles._draw_tiles(layers, size, visible)
                    assert len(selected) == count

                    def draw(stack):
                        for layer in stack:
                            draw_texture_2d(layer.texture, *args, True)

                    expected = render(lambda: draw(layers))
                    actual = render(lambda: draw(selected))
                    np.testing.assert_array_equal(actual, expected)
                print('PASS GPU opaque pan culling and feather fallback match the complete stack')
    finally:
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)
        target.free()
    print('PASS GPU viewport mosaic matches a single texture at integer and fractional scales')


if __name__ == '__main__':
    image = chart()
    check_upload(image)
    if find_spec('bpy') is not None:
        import bpy
        if not bpy.app.background:
            # On Windows a quit request issued by the startup script can
            # precede window-manager initialization and leave Blender running.
            # Perform both the comparison and teardown from the main loop.
            def window_check():
                try:
                    check_gpu(image)
                except Exception:
                    import traceback
                    traceback.print_exc()
                finally:
                    bpy.ops.wm.quit_blender()
                return None

            bpy.app.timers.register(window_check, first_interval=.3)
