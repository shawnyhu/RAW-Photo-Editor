# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure main-thread work during a Viewer switch without adding handlers.

Run with the installed add-on. Prepend -P tests/switch_probe.py to the
adaptive_preview_ui.py --pinned or --browse command. Capture stderr too.
This diagnostic changes timing. Run the normal comparison separately.
"""
import atexit
import os
import sys
from _thread import get_ident
from time import perf_counter

from bl_ext.user_default.raw_photo_editor import (
    catalog, compositor, edited_preview, film_preview, gallery, jobs, levels_node,
)


def install():
    monitor = sys.monitoring
    tool = next(i for i in range(6) if monitor.get_tool(i) is None)
    owner = get_ident()
    methods = (
        gallery._activate, compositor.open_photo, jobs.open_preview,
        catalog.apply_image, film_preview._launch, film_preview._bind_result,
        edited_preview._post, edited_preview._cancel, edited_preview._fit_views,
        edited_preview._commit, edited_preview._read_small, levels_node.capture,
    )
    labels = {m.__code__: m.__module__.split('.')[-1] + '.' + m.__name__ for m in methods}
    starts = {}
    index = 0
    origin = perf_counter()

    def begin(code, _offset):
        nonlocal index, origin
        if get_ident() != owner:
            return
        now = perf_counter()
        if code is gallery._activate.__code__:
            origin = now
            index += 1
        starts[code] = (index, origin, now)

    def end(code, _offset, _result):
        if get_ident() != owner:
            return
        now = perf_counter()
        sample = starts.pop(code, None)
        if sample and sample[0]:
            number, start, when = sample
            os.write(2, (f'SWITCH_PROBE {number} {labels[code]} '
                         f'start_ms {(when-start)*1000:.2f} elapsed_ms {(now-when)*1000:.2f}\n').encode())

    def close():
        for code in labels:
            monitor.set_local_events(tool, code, 0)
        for event in (monitor.events.PY_START, monitor.events.PY_RETURN):
            monitor.register_callback(tool, event, None)
        monitor.free_tool_id(tool)

    monitor.use_tool_id(tool, 'Raw Photo Editor switch probe')
    monitor.register_callback(tool, monitor.events.PY_START, begin)
    monitor.register_callback(tool, monitor.events.PY_RETURN, end)
    for code in labels:
        monitor.set_local_events(tool, code, monitor.events.PY_START | monitor.events.PY_RETURN)
    atexit.register(close)


install()
