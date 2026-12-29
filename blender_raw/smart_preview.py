# SPDX-License-Identifier: GPL-3.0-or-later
"""Serialize offline Smart Exposure analysis and reject late results after edits."""
from collections import OrderedDict
import json
import math
from pathlib import Path
import time

import bpy

from . import metering, smart_exposure

_pending = OrderedDict()
_ready = OrderedDict()
_running = None


def identity(node):
    return node.id_data.session_uid, node.instance_uid or node.name


def evaluate(node, image):
    """Use full-quality analysis in background exports, even if preview is still pending."""
    token = identity(node)
    _pending.pop(token, None)
    key = metering.smart_key(image)
    if key is None:
        return smart_exposure.Reading(0., 0, 'Awaiting image')
    if bpy.app.background:
        return smart_exposure.read(*metering.smart_source(image, key)[0])
    if key in _ready:
        _ready.move_to_end(key)
        return _ready[key]
    _pending[token] = key
    _pending.move_to_end(token, last=False)
    return None


def _current(token):
    from . import compositor
    tree = next((tree for tree in bpy.data.node_groups if tree.session_uid == token[0]), None)
    if tree and tree.is_editable:
        return next((node for node in tree.nodes if node.bl_idname == compositor.DEVELOPER_TYPE
                     and node.node_tree and node.auto_exposure == 'SMART' and identity(node) == token), None)


def _failed(node):
    meter = node.node_tree.nodes.get('Meter Offset') if node.node_tree else None
    if meter:
        meter.inputs[1].default_value = 0.
    node.smart_status = 'Analysis failed. Retry Smart Exposure.'


def _finish(key, result):
    from . import compositor, jobs
    if result:
        _ready[key] = result
        while len(_ready) > 128:
            _ready.popitem(last=False)
    for token, queued in list(_pending.items()):
        if queued != key:
            continue
        del _pending[token]
        node = _current(token)
        if node is None:
            continue
        if not result:
            _failed(node)
            continue
        # Re-resolve the current input. An edit or new file at the same path
        # can require a fresh measurement instead of applying this one.
        try:
            compositor._update_grade(node, None)
        except (OSError, RuntimeError, ValueError, AttributeError, KeyError):
            _failed(node)
        except ReferenceError:
            continue
    jobs.redraw()


def tick():
    global _running
    from . import compositor, jobs
    if _running:
        key, proc, scratch, started, keepalive = _running
        result = None
        running = proc.poll() is None
        if running and time.monotonic() - started < 90:
            return True
        _running = None
        if running:
            jobs.release_worker(proc, scratch.cleanup, keepalive=keepalive)
            _finish(key, None)
            return bool(_pending)
        try:
            if not proc.returncode:
                value = json.loads((Path(scratch.name) / 'reading.json').read_text(encoding='utf-8'))
                if math.isfinite(value[0]) and -4 <= value[0] <= 3:
                    result = smart_exposure.Reading(*value)
        except (OSError, ValueError, TypeError, IndexError):
            pass
        finally:
            scratch.cleanup()
        _finish(key, result)
    while _pending:
        token = next(iter(_pending))
        key = _pending[token]
        node = _current(token)
        if node is None:
            del _pending[token]
            continue
        try:
            image = compositor._meter_image(node)
            if metering.smart_key(image) != key:
                del _pending[token]
                compositor._update_grade(node, None)
                continue
            source, keepalive = metering.smart_source(image, key)
            proc, scratch = jobs._start(dict(mode='smart_exposure', key=source))
        except (RuntimeError, OSError, ValueError, ReferenceError, AttributeError, KeyError):
            _finish(key, None)
            return bool(_pending)
        _running = key, proc, scratch, time.monotonic(), keepalive
        return True
    return False


def stop():
    global _running
    from . import jobs
    _pending.clear()
    _ready.clear()
    if _running:
        _, proc, scratch, _, keepalive = _running
        _running = None
        jobs.release_worker(proc, scratch.cleanup, keepalive=keepalive)
