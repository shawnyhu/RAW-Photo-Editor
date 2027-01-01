# SPDX-License-Identifier: GPL-3.0-or-later
"""blender --factory-startup --enable-event-simulate --python tests/preview_view_ui.py
For an installed copy omit --factory-startup and use -- /path/to/pass-marker.
Add --resize-header after the marker on a fresh 1200x850 default layout to
exercise a one-pixel area move in the middle of a Viewer resize.
"""

from pathlib import Path
import os
import sys
import time
import traceback
from unittest.mock import patch

import bpy

if '--' in sys.argv:
    from bl_ext.user_default.raw_photo_editor import compositor, preview_view
    marker = Path(sys.argv[sys.argv.index('--') + 1])
    assert not marker.exists(), f'Use a fresh marker path: {marker}'
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from blender_raw import compositor, preview_view
    marker = None


def test():
    assert not bpy.app.background
    window = bpy.context.window_manager.windows[0]
    bpy.context.preferences.view.show_splash = False
    window.event_simulate(type='ESC', value='PRESS')
    window.event_simulate(type='ESC', value='RELEASE')
    yield
    scene = window.scene
    scene.render.compositor_device = 'CPU'
    scene.render.resolution_percentage = 100
    tree = bpy.data.node_groups.new('Preview test', 'CompositorNodeTree')
    tree.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    source = tree.nodes.new('CompositorNodeImage')
    tree.links.new(source.outputs['Image'], tree.nodes.new('NodeGroupOutput').inputs[0])
    tree.links.new(source.outputs['Image'], tree.nodes.new('CompositorNodeViewer').inputs['Image'])
    effect = scene.compositor_effects.new('Preview test')
    effect.node_group = tree
    scene.compositor_effects.active = effect
    viewer = compositor.viewer_image()
    large, small = sorted(window.screen.areas, key=lambda a: a.width * a.height, reverse=True)[:2]
    for area in large, small:
        area.type = 'IMAGE_EDITOR'
        area.spaces.active.image = viewer

    def override(area):
        region = next(r for r in area.regions if r.type == 'WINDOW')
        return bpy.context.temp_override(window=window, area=area, region=region)

    def assert_fast_size(size):
        with patch.object(preview_view, '_read_size', side_effect=AssertionError('Viewer CPU read')):
            for area in large, small:
                region = next(r for r in area.regions if r.type == 'WINDOW')
                w, h = region.width, region.height
                for changed in ((w - 1, h), (w + 1, h), (w, h - 1), (w, h + 1)):
                    assert not preview_view._current_bounds(region.view2d, *changed)
                assert preview_view.viewer_size(scene, area) == size
            assert preview_view.completed_size(scene, viewer) == size
            assert [v.size for v in capture()] == [size, size]

    def render(width, height, stale_snapshot=None):
        scene.render.resolution_x, scene.render.resolution_y = width, height
        source.image = bpy.data.images.new('Test photo', width=width, height=height)
        if stale_snapshot:
            # The timer sees new pixels before either View2D gets a redraw.
            viewer.scale(width, height)
            assert_fast_size((width, height))
            assert preview_view.restore_views(scene, stale_snapshot) == 2
        deadline = time.monotonic() + 20
        while not (viewer.has_data and tuple(viewer.size) == (width, height)
                   and not bpy.app.is_job_running('COMPOSITE')):
            assert time.monotonic() < deadline, tuple(viewer.size)
            large.tag_redraw()
            yield
        yield

    def capture():
        return preview_view.capture_views(scene)

    def assert_preserved(reference):
        views = capture()
        assert len(reference) == len(views) == 2
        for old, new in zip(reference, views):
            assert old.key == new.key
            assert abs(max(old.size) * old.zoom - max(new.size) * new.zoom) < .01, (old, new)
            for a, b in zip(old.center, new.center):
                assert abs(a - b) * max(new.size) * new.zoom < .05, (old, new)

    yield from render(640, 480)
    with override(large):
        bpy.ops.image.view_all(fit_view=True)
    with override(small):
        bpy.ops.image.view_zoom_ratio(ratio=.65)
        bpy.ops.image.view_pan(offset=(-85.5, 48.25))
    yield
    fit = large.spaces.active.zoom_percentage
    snapshot = capture()
    assert preview_view.restore_views(scene, snapshot) == 0
    assert preview_view.toggle_actual_pixels(bpy.context, 1440)
    yield
    assert abs(large.spaces.active.zoom_percentage - 225.) < .01
    with override(large):
        bpy.ops.image.view_pan(offset=(102.5, -34.25))
    yield
    latest = capture()
    for size in ((1440, 1080), (641, 481), (1440, 1080), (640, 480)):
        yield from render(*size)
        assert_fast_size(size)
        assert preview_view.restore_views(scene, snapshot) == 2
        yield
        assert_preserved(latest)
        snapshot = capture()
    assert preview_view.toggle_actual_pixels(bpy.context, 1440)
    yield
    assert abs(large.spaces.active.zoom_percentage - fit) < .01

    snapshot = capture()
    yield from render(1280, 960, stale_snapshot=snapshot)
    assert_preserved(snapshot)
    snapshot = capture()

    # An explicit click on a smaller Viewer must not target the largest area.
    before_large = large.spaces.active.zoom_percentage
    with override(small):
        assert preview_view.toggle_actual_pixels(bpy.context, 1440)
    yield
    assert abs(small.spaces.active.zoom_percentage - 112.5) < .01
    assert large.spaces.active.zoom_percentage == before_large

    if '--resize-header' in sys.argv:
        # Force the new window width and the new buffer width to cancel
        # exactly if the header still sees the old mask. Do this last in
        # its own run because splitting changes the number of Viewers.
        with override(large):
            assert bpy.ops.screen.area_split(direction='VERTICAL', factor=.55) == {'FINISHED'}
        yield
        region = next(r for r in large.regions if r.type == 'WINDOW')
        w, h = region.width, region.height
        assert min(w, h) > 256
        scene.render.resolution_x, scene.render.resolution_y = w, h
        viewer.scale(w + 1, h)
        observations = []

        def read_header(self, context):
            if context.area == large and region.width == w + 1:
                measured = preview_view.viewer_size(scene, large)
                observations.append((measured, tuple(viewer.size)))

        bpy.types.IMAGE_HT_header.append(read_header)
        try:
            with override(large):
                assert bpy.ops.screen.area_move(x=large.x + large.width,
                                                y=large.y + large.height // 2,
                                                delta=1) == {'FINISHED'}
            large.tag_redraw()
            yield
        finally:
            bpy.types.IMAGE_HT_header.remove(read_header)
        assert observations and observations[0][1] == (w + 1, h), observations
        assert all(actual == expected for actual, expected in observations), observations
        print('PASS Viewer size on first header redraw', w, '->', w + 1, observations, flush=True)
        return

    # A change to the actual composition or a detached area is not a refinement.
    small.spaces.active.image = source.image
    assert len(capture()) == 1
    yield from render(480, 640)
    assert preview_view.restore_views(scene, snapshot) == 0
    large.spaces.active.image = None
    assert not capture()
    assert not preview_view.toggle_actual_pixels(bpy.context, 1440)
    print('PASS adaptive preview preserves zoom, pan and independent Viewers', flush=True)


steps = test()


def tick():
    try:
        next(steps)
        return .12
    except StopIteration:
        if marker:
            marker.write_text('PASS')
        bpy.ops.wm.quit_blender()
    except Exception:
        traceback.print_exc()
        os._exit(1)


bpy.app.timers.register(tick, first_interval=.4)
