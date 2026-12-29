# SPDX-License-Identifier: GPL-3.0-or-later
"""blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/film_devices.py"""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bpy
import gpu

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_raw import film_node, spektrafilm_engine as engine


def check_probe(success, message, expected, software=False):
    def probe(buffer, size):
        assert len(message) < size
        buffer.value = message
        return success

    library = SimpleNamespace(photo_film_probe=Mock(side_effect=probe))
    windows = SimpleNamespace(platform='win32')
    display = 'Different display adapter'
    context = SimpleNamespace(scene=SimpleNamespace(render=SimpleNamespace(compositor_device='CPU')))
    with (patch.object(engine, '_library', return_value=library),
          patch.object(engine, 'sys', windows),
          patch.object(film_node, 'bpy', SimpleNamespace(app=SimpleNamespace(background=False))),
          patch.object(gpu.platform, 'renderer_get', return_value=display) as renderer):
        engine.backend_error.cache_clear()
        assert engine.backend_error() == expected.error
        assert engine.backend_info() == expected
        renderer.assert_not_called()
        for _ in range(3):
            panel = SimpleNamespace(layout=Mock())
            film_node.BR_PT_film_devices.draw(panel, context)
            labels = [call.kwargs['text'] for call in panel.layout.label.call_args_list]
            assert (expected.error or expected.vulkan_device or 'Device name unavailable') in labels
            assert ('Software Vulkan adapter selected' in labels) == software
            assert display in labels and 'Scene compositor · CPU' in labels
        assert library.photo_film_probe.call_count == 1
        assert context.scene.render.compositor_device == 'CPU'


panel_class = film_node.BR_PT_film_devices
bpy.utils.register_class(panel_class)
try:
    assert hasattr(bpy.types, 'BR_PT_film_devices')
    check_probe(True, b'Example GPU', engine.BackendInfo(vulkan_device='Example GPU'))
    check_probe(True, b'llvmpipe (LLVM)', engine.BackendInfo(vulkan_device='llvmpipe (LLVM)'), True)
    check_probe(True, b'', engine.BackendInfo())
    check_probe(False, b'Missing Vulkan driver', engine.BackendInfo(error='Missing Vulkan driver'))
    assert film_node._software_vulkan('Lavapipe') and not film_node._software_vulkan('Intel Arc')
finally:
    bpy.utils.unregister_class(panel_class)
    engine.backend_error.cache_clear()
print('PASS Film devices, cached probe, display separation, software and missing adapters')
