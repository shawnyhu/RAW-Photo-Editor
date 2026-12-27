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


def serve(folder, load):
    # Standalone imports in worker.py keep the final pass independent of the
    # registered snapshot package and its own export/render contexts.
    import film_backend
    import spektrafilm_engine as engine

    inbox = folder / 'next.json'
    capture = folder / 'input.exr'
    token = None
    last = time.monotonic()
    with engine.preview_session() as session:
        # Parent normally reaps this worker first. Bound idle lifetime even if
        # the UI crashes or exits without running the extension's unregister.
        while folder.is_dir() and time.monotonic() - last < 60:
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
