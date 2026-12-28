# SPDX-License-Identifier: GPL-3.0-or-later
"""One serial, short-lived Blender child for interactive Lite scans.

Only filenames cross the process boundary. The parent owns both the session
folder and each request's scratch directory, including on native crashes.
"""
import json
from pathlib import Path
import time
import traceback


def publish(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data), encoding='utf-8')
    temporary.replace(path)


def _capture(req, path, load):
    import bpy
    from importlib import import_module

    package = load(req)
    bake = import_module('.film_bake', package.__name__)
    tree = bpy.data.node_groups[req['tree']]
    bake.preview(bpy.data.scenes[req['scene']], tree, tree.nodes[req['node']], path, capture_only=True)


def _detail(folder, req, session):
    import numpy as np
    import OpenImageIO as oiio
    import film_tile
    import levels_math

    # The parent may have switched photos while the previous detail was in
    # flight. Bound its scratch space even during a long sequence of switches.
    for stale in folder.glob('detail-*.npy'):
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            pass
    plan = req['plan']
    session.draft.prepare(preview=True)
    levels = req['levels']
    if levels == 'auto':
        # The provisional display uses the last full field of view. Measuring
        # inside the tile would change the black and white points on every pan.
        previous = oiio.ImageInput.open(req['previous'])
        if not previous:
            raise OSError(oiio.geterror())
        try:
            spec = previous.spec()
            if tuple(spec.channelnames) != ('R', 'G', 'B', 'A'):
                return
            # A wheel zoom can arrive from an 8192 px tier. Keep at most one
            # 128-row strip while finding the exact whole-frame endpoints.
            low, high = float('inf'), float('-inf')
            end = spec.y + spec.height
            for y in range(spec.y, end, 128):
                pixels = previous.read_scanlines(0, 0, y, min(end, y + 128), spec.z, 0, 4, oiio.FLOAT)
                if pixels is None or not (pixels[..., 3] == 1).all():
                    return
                low = min(low, float(pixels[..., :3].min()))
                high = max(high, float(pixels[..., :3].max()))
                del pixels
            bounds = levels_math.auto_points(low, high)
            levels = levels_math.even_points(*bounds) if bounds else None
        finally:
            previous.close()
    staging = folder / 'staging.npy'
    film_tile.render(plan, req['source'], req['exposure'], staging)
    try:
        pixels = np.load(staging, allow_pickle=False, mmap_mode='r+')
        try:
            alpha = pixels[..., 3]
            if not (alpha == 1).all():
                return  # A translucent pixel would double-composite its background.
            if levels:
                rgb = pixels[..., :3]
                if tuple(levels) == levels_math.even_points(levels[0], levels[-1]):
                    rgb -= levels[0]
                    rgb /= levels[-1] - levels[0]
                    np.clip(rgb, 0, 1, out=rgb)
                else:
                    for y in range(0, len(rgb), 128):
                        rgb[y:y+128] = levels_math.map_values(rgb[y:y+128], levels)
                del rgb
            # Feather only internal boundaries. The photo edges stay opaque.
            for axis, (lo, hi, extent) in enumerate(zip(plan['box'][:2], plan['box'][2:], plan['size'])):
                along = alpha.T if axis else alpha
                ramp = np.linspace(0, 1, min(film_tile.FEATHER, along.shape[1]), dtype=np.float32)
                if lo:
                    along[:, :len(ramp)] *= ramp
                if hi < extent:
                    along[:, -len(ramp):] *= ramp[::-1]
                del along
        finally:
            del alpha, pixels
        staging.replace(folder / (req['name'] + '.npy'))
    finally:
        staging.unlink(missing_ok=True)


def serve(folder, load):
    # Standalone imports in worker.py keep the final pass independent of the
    # registered snapshot package and its own export/render contexts.
    import film_backend
    import spektrafilm_engine as engine

    inbox = folder / 'next.json'
    detail = folder / 'detail.json'
    capture = folder / 'input.exr'
    token = None
    last = time.monotonic()
    with engine.preview_session() as session:
        # Parent normally reaps this worker first. Bound idle lifetime even if
        # the UI crashes or exits without running the extension's unregister.
        while folder.is_dir() and time.monotonic() - last < 60:
            if detail.is_file():
                req = json.loads(detail.read_text(encoding='utf-8'))
                detail.unlink()
                try:
                    _detail(folder, req, session)
                except Exception:
                    traceback.print_exc()
                    session.draft.reset()
                last = time.monotonic()
            if not inbox.is_file():
                time.sleep(.03)
                continue
            req = json.loads(inbox.read_text(encoding='utf-8'))
            inbox.unlink()
            work = Path(req['folder'])
            try:
                target = session.draft if req['draft'] else session
                target.prepare(preview=True)
                if 'snapshot' in req:
                    token = None
                    _capture(req, capture, load)
                    token = req['input_token']
                if 'source' not in req and (not token or req['input_token'] != token):
                    raise RuntimeError('The film input changed during capture')
                size = film_backend.process(req.get('source', capture), work / 'result.exr', req['recipe'],
                                            raw_exposure=req.get('exposure'), draft=req['draft'],
                                            temporary=req['draft'])
                result = dict(size=size, captured=token, created=session.created, reused=session.reused,
                              draft_created=session.draft.created, draft_reused=session.draft.reused)
            except Exception as exc:
                traceback.print_exc()
                session.reset()
                token = None
                result = dict(error=str(exc) or 'Could not render the film preview')
            publish(work / 'done.json', result)
            last = time.monotonic()
