# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows diagnostic. Run from external Python with the installed Blender executable.

    python tests/film_tile_size_compare.py C:/path/to/blender.exe

Use a separate process for each configuration so the Vulkan runtime inherits
the requested dimensions. Never change the extension defaults or user profile.
"""
import json
import os
from pathlib import Path
import subprocess
import sys


def export():
    import ctypes as ct
    import runpy

    class Counters(ct.Structure):
        _fields_ = [('cb', ct.c_uint32), ('faults', ct.c_uint32),
                    ('peak', ct.c_size_t), ('other', ct.c_size_t * 7)]

    # Measure the entire Blender process. A working set is not a VRAM budget.
    runpy.run_path(str(Path(__file__).with_name('jpeg_workflow_render.py')), run_name='__main__')
    counters = Counters()
    counters.cb = ct.sizeof(counters)
    current = ct.windll.kernel32.GetCurrentProcess
    current.restype = ct.c_void_p
    memory = ct.windll.psapi.GetProcessMemoryInfo
    memory.argtypes = ct.c_void_p, ct.POINTER(Counters), ct.c_uint32
    if not memory(current(), ct.byref(counters), counters.cb):
        raise ct.WinError()
    print('TILE_PEAK', counters.peak, flush=True)


def compare(blender):
    digests = {}
    for width, tile in ((2304, (768, 768)), (3600, (912, 800))):
        # Reverse the first run at the second size to vary driver cache order.
        for alternate in ([False, True, True, False] if width == 2304 else [True, False]):
            env = {k: v for k, v in os.environ.items() if not k.startswith('SPEKTRAFILM_VULKAN_TILE_')}
            if alternate:
                env.update(SPEKTRAFILM_VULKAN_TILE_WIDTH=str(tile[0]), SPEKTRAFILM_VULKAN_TILE_HEIGHT=str(tile[1]))
            cmd = [blender, '-b', '--offline-mode', '--gpu-backend', 'opengl', '--python-exit-code', '1',
                   '-P', str(Path(__file__).resolve()), '--', '--installed', '--icc', '--width', str(width),
                   '--repeat', '1', '--portraits', '--verify-float', '--resources', '--check-cleanup']
            p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
            log = p.stdout.decode(errors='replace')
            if p.returncode or 'Python context internal state bug' in log:
                raise RuntimeError(log[-3000:])
            peak = int(next(s.split()[1] for s in log.splitlines() if s.startswith('TILE_PEAK ')))
            data = json.loads(next(s.split(' ', 1)[1] for s in log.splitlines() if s.startswith('JPEG_WORKFLOW_RESULT ')))
            frame, = data['runs']
            assert data['width'] == width and data['grain'] == 'Production' and frame['scratch_exr'] == 0
            assert data['portraits'] and not frame['empty_mask_skipped'] and frame['memory_result']
            hashes = [frame[k] for k in ('mask_sha256', 'film_sha256', 'sha256')]
            print('TILE_COMPARE', data['version'], width, tile if alternate else 'default',
                  frame['film_seconds'], frame['seconds'], peak, *hashes, flush=True)
            assert digests.setdefault(width, hashes) == hashes
    print('PASS full-size Vulkan tile comparison', flush=True)


if __name__ == '__main__':
    if sys.platform != 'win32' or not __debug__:
        raise RuntimeError('Use Windows and enabled Python assertions')
    if '--' in sys.argv:
        export()
    else:
        compare(sys.argv[1])
