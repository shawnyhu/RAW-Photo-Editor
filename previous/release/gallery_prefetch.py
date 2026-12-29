# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage one adjacent JPEG in a private decoder directory while editing is idle."""
from dataclasses import dataclass
import os
from pathlib import Path
import time
from typing import NamedTuple

import bpy

from . import catalog, filters, preview_guard, raster


_IDLE_SECONDS = .65


class _Intent(NamedTuple):
    owner: str
    due: float
    retry: bool = False


@dataclass
class _Preview:
    owner: str
    uid: str
    key: str
    process: object
    folder: object
    started: float
    retry: bool
    interrupted: bool = False


_intent = None
_work = None
_last_selection = ()


def selecting(photo):
    global _intent, _last_selection
    if not bpy.app.background:
        # Skip rapid navigation. Never keep a photo or a scene across timer ticks.
        if not _last_selection or _last_selection[-1] != photo.uid:
            _last_selection = (*_last_selection[-1:], photo.uid)
        _intent = _Intent(photo.uid, time.monotonic() + _IDLE_SECONDS)


def running():
    return _work is not None and _work.process.poll() is None


def stop(uids=None):
    global _intent, _work, _last_selection
    from . import jobs
    if uids is None or any(uid in uids for uid in _last_selection):
        _last_selection = ()
    if uids is None or (_intent and _intent.owner in uids):
        _intent = None
    if _work and (uids is None or _work.uid in uids or _work.owner in uids):
        work, _work = _work, None
        if work.process.poll() is None:
            jobs._terminate_worker(work.process)
        work.folder.cleanup()


def awaiting(photo, req):
    """Adopt only a freshly validated Reader request. Never publish unselected frames."""
    global _work
    if not _work or _work.uid != photo.uid or _work.key != req['key']:
        return False
    if running():
        return True
    work, _work = _work, None
    try:
        if not work.process.returncode and not Path(req['output']).is_file():
            os.replace(Path(work.folder.name) / 'preview.exr', req['output'])
    except OSError:
        pass  # A missing staging directory must fall through to normal decoding.
    finally:
        work.folder.cleanup()
    return False


def _adjacent(lib):
    shown = filters.filtered(lib)
    position = next((i for i, (index, _) in enumerate(shown) if index == lib.active_index), None)
    if position is None or len(shown) < 2:
        return None
    # Follow the last movement in the filtered Gallery. Recheck the previous
    # UID here so a changed filter or catalog can't reverse a new sequence.
    if position == 0:
        return shown[1][1]
    if position == len(shown) - 1:
        return shown[-2][1]
    if len(_last_selection) == 2 and _last_selection[-1] == shown[position][1].uid:
        previous = next((i for i, (_, p) in enumerate(shown) if p.uid == _last_selection[0]), None)
        if previous is not None and previous > position:
            return shown[position - 1][1]
    return shown[position + 1][1]


def tick(idle):
    global _intent, _work
    from . import adaptive_preview, edited_preview, film_preview, jobs
    if not (_intent or _work):
        return
    now = time.monotonic()
    if _work:
        # A selected in-flight Reader is now foreground work. Otherwise
        # relinquish resources on a zoom, edit, export or unrelated switch.
        if running():
            expired = now - _work.started > 60
            if expired or (not _work.interrupted and not jobs.developing(_work.uid) and
                           (not idle or adaptive_preview.running() or film_preview.busy() or _intent)):
                try:
                    _work.process.kill()  # Reap on the next tick, without waiting in the UI.
                    _work.interrupted = not expired
                except ProcessLookupError:
                    pass
            return
        if _work.process.returncode or (_intent and not jobs.developing(_work.uid)):
            work, _work = _work, None
            work.folder.cleanup()
            # Zooming does not reselect the photo. Give a preempted read one
            # more chance after the foreground settles, never on decode errors.
            if work.process.returncode and work.interrupted and not work.retry and not _intent:
                _intent = _Intent(work.owner, now + _IDLE_SECONDS, retry=True)
        else:
            return
    if not _intent:
        return
    if not idle or adaptive_preview.running() or film_preview.busy() or preview_guard.busy():
        if _intent.retry:
            _intent = _intent._replace(due=now + _IDLE_SECONDS)
        return
    if now < _intent.due:
        return
    lib = catalog.library(bpy.context)
    if not 0 <= lib.active_index < len(lib.photos):
        _intent = None
        return
    active = lib.photos[lib.active_index]
    if (active.uid != _intent.owner or active.error or not active.scene
            or not any(w.scene == active.scene for w in bpy.context.window_manager.windows)):
        _intent = None
        return
    if active.status != 'Ready' or not active.image or edited_preview.fitting(active.scene):
        return
    intent, _intent = _intent, None
    photo = _adjacent(lib)
    if (not photo or photo.image or photo.packed or photo.error
            or Path(catalog.original_filename(photo)).suffix.lower() not in raster.JPEG_EXTENSIONS):
        return
    try:
        limit = adaptive_preview.initial_limit(active.scene)
        req = catalog.request(photo, 'preview', preview_limit=limit)
        if Path(req['output']).is_file():
            return
        process, folder = jobs._start(req, stage_preview=True)
        _work = _Preview(active.uid, photo.uid, req['key'], process, folder, now, intent.retry)
    except (OSError, ValueError, RuntimeError):
        pass  # Only a requested development reports an error to the user.
