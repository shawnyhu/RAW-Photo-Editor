# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional diagnostic for parallel Python callbacks in Blender 5.3.

Prepend --python tests/context_probe.py to --python tests/preview_crash_stress.py
(or another window test). Capture combined stdout/stderr, and also run without
this probe. Monitoring changes timing. No Blender handlers are added, in
particular no composite_pre that could itself enter Python on the worker.
"""
from _thread import get_ident
import atexit
from collections import Counter
import os
import sys
from time import perf_counter

import bpy


def install():
    monitor = sys.monitoring
    tool_id = next(i for i in range(6) if monitor.get_tool(i) is None)
    main = get_ident()
    started = perf_counter()
    seen = Counter()
    workers = Counter()
    milestones = {
        '_post', '_cancel', '_snapshot', '_composited', '_images_changed',
        'open_photo', 'make_jpeg', '_isolate_handler',
    }

    def log(message):
        os.write(2, f'CONTEXT_PROBE {perf_counter() - started:.6f} {message}\n'.encode())

    def where(frame):
        parts = []
        while frame and len(parts) < 6:
            code = frame.f_code
            name = os.path.basename(code.co_filename)
            parts.append(f'{name}:{frame.f_lineno}:{code.co_name}')
            frame = frame.f_back
        return ' <- '.join(parts) or '<native>'

    def on_start(code, _offset):
        tid = get_ident()
        if tid == main:
            if code.co_name in milestones:
                seen[code] += 1
                if seen[code] <= 3:
                    log('main ' + where(sys._getframe(1)))
            return
        workers[code] += 1
        if len(workers) <= 200 and workers[code] <= 3:
            frames = sys._current_frames()
            log(f'worker {tid} {where(sys._getframe(1))} | main {where(frames.get(main))}')

    def summary():
        monitor.set_events(tool_id, 0)
        monitor.register_callback(tool_id, monitor.events.PY_START, None)
        monitor.free_tool_id(tool_id)
        log(f'worker Python calls {workers.total()}, distinct functions {len(workers)}')
        for code, count in workers.most_common(20):
            log(f'calls {count} {os.path.basename(code.co_filename)}:{code.co_firstlineno}:{code.co_name}')

    log(f'Blender {bpy.app.version_string} {bpy.app.build_hash!r} main={main}')
    for event in ('composite_pre', 'composite_post', 'composite_cancel', 'depsgraph_update_post'):
        callbacks = getattr(bpy.app.handlers, event)
        log(event + ' ' + ', '.join(f'{cb.__module__}.{cb.__name__}' for cb in callbacks))

    monitor.use_tool_id(tool_id, 'Raw Photo Editor context probe')
    monitor.register_callback(tool_id, monitor.events.PY_START, on_start)
    monitor.set_events(tool_id, monitor.events.PY_START)
    atexit.register(summary)


install()
