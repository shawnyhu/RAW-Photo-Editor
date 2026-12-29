# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with external Python and Blender with the extension installed on Windows.

    python tests/film_pipeline_cache.py C:/path/to/blender.exe

Every test case starts a fresh Blender process. Drivers that supply no
serializable data can still take the ordinary uncached rendering path.
"""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


VARIABLE = 'SPEKTRAFILM_VULKAN_CACHE_DIR'
FILENAME = 'film-pipeline-v1.bin'


def render():
    import bpy
    import numpy as np
    from bl_ext.user_default.raw_photo_editor import film_node, spektrafilm_engine as engine

    root = os.environ.get(VARIABLE)
    path = Path(root) / FILENAME if root else None

    def snapshot():
        return path.read_bytes() if path and path.is_file() else None

    previous = snapshot()
    assert not engine.backend_error(), engine.backend_error()
    assert snapshot() == previous, 'Device probe modified the cache'
    tree = bpy.data.node_groups.new('Pipeline parity', 'CompositorNodeTree')
    node = tree.nodes.new(film_node.FILM_TYPE)
    film_node.apply_stock_defaults(node, 'fujifilm_eterna_250')
    node.grain = True
    pixels = np.random.default_rng(8).random((193, 257, 4), dtype=np.float32)
    pixels[..., 3] = 1.
    start = perf_counter()
    with engine.preview_session() as session:
        session.prepare(preview=True)
        output = engine.render_rgba(pixels, **film_node.recipe(node), frame=1.)
    elapsed = perf_counter() - start
    assert np.isfinite(output).all() and np.ptp(output[..., :3]) > .1
    print('PIPELINE_FRAME', round(elapsed, 4), sha256(output).hexdigest(), flush=True)


def compare(blender):
    with TemporaryDirectory(prefix='film-pipeline-') as folder:
        path = Path(folder) / FILENAME
        digests = set()
        for case in ('disabled', 'cold', 'warm', 'corrupt'):
            env = os.environ.copy()
            env.pop(VARIABLE, None)
            if case != 'disabled':
                env[VARIABLE] = folder
            if case == 'corrupt':
                original = path.read_bytes() if path.exists() else b'truncated'
                corrupted = original[:-1] + bytes([original[-1] ^ 1])
                path.write_bytes(corrupted)
            cmd = [blender, '-b', '--offline-mode', '--gpu-backend', 'opengl',
                   '--python-exit-code', '1', '-P', str(Path(__file__).resolve()), '--', '--render']
            p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
            log = p.stdout.decode(errors='replace')
            if p.returncode or 'Python context internal state bug' in log:
                raise RuntimeError(log[-3000:])
            line, = [s for s in log.splitlines() if s.startswith('PIPELINE_FRAME ')]
            digests.add(line.split()[-1])
            size = path.stat().st_size if path.is_file() else 0
            print('PIPELINE_CACHE', case, size, line, flush=True)
            assert size <= (16 << 20) + 16
            assert not (Path(folder) / (FILENAME + '.tmp')).exists()
            if case == 'disabled':
                assert not size
            elif case == 'cold' and not size:
                print('SKIP cache persistence, driver supplied no usable cache file')
            elif case == 'cold' and size:
                assert size > 48
            elif case == 'corrupt' and len(original) > 48:
                assert size > 48 and path.read_bytes() != corrupted
        assert len(digests) == 1
        print('PASS identical Film pixels with disabled, cold, warm and corrupt pipeline cache')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O')
    if '--render' in sys.argv:
        render()
    else:
        if sys.platform != 'win32':
            raise RuntimeError('Use Windows with the installed Vulkan renderer')
        compare(sys.argv[1])
