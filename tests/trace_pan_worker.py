# SPDX-License-Identifier: GPL-3.0-or-later
"""Test-only entry point for adaptive_preview_ui.py --pan-grain --trace-pan."""
from functools import wraps
import json
from pathlib import Path
import runpy
import sys
from time import monotonic


def instrument(module, name):
    original = getattr(module, name)

    @wraps(original)
    def timed(*args, **kwargs):
        start = monotonic()
        try:
            return original(*args, **kwargs)
        finally:
            stop = monotonic()
            with trace.open('a', encoding='utf-8') as stream:
                print(name, start, stop, file=stream)

    setattr(module, name, timed)


if __name__ == '__main__':
    request = json.loads(Path(sys.argv[-1]).read_text(encoding='utf-8'))
    assert request['mode'] == 'film_session'
    trace = Path(request['trace_path'])
    worker = Path(request['trace_worker'])
    sys.path.insert(0, str(worker.parent))
    import film_session
    serve = film_session.serve

    def traced_serve(*args):
        # Let worker.py configure the DLL search paths before loading native modules.
        import film_backend
        import spektrafilm_engine
        instrument(film_session, '_detail')
        instrument(film_session, '_take_pan')
        instrument(film_backend, '_read_window')
        instrument(spektrafilm_engine, 'render_rgba')
        return serve(*args)

    film_session.serve = traced_serve
    runpy.run_path(str(worker), run_name='__main__')
