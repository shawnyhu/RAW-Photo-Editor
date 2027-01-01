# SPDX-License-Identifier: GPL-3.0-or-later
"""Display preview work in the current Image Editor without sampling the Viewer."""
from dataclasses import dataclass
from time import monotonic

import blf
import bpy
from bpy.app.handlers import persistent
import gpu
from gpu_extras.batch import batch_for_shader

from . import (adaptive_preview, compositor, edited_preview, film_preview, gallery, jobs,
               retouch_node, smart_preview, viewer_background, viewport_tile)


_handle = _header_handle = _shader = None
_sessions = {}
_INTERVAL = 1. / 40.
_MIN_WAKE = .008
_HISTORY = ('load_pre', 'undo_pre', 'redo_pre')


@dataclass
class _Session:
    # Scalar identity only. Never retain a Scene, Image, node or region over undo.
    identity: tuple
    started: float
    requested: float = 0.
    sample: float = 0.
    due: float = 0.
    interval: float = _INTERVAL
    split: bool = False
    caption: tuple = ()
    caption_requested: float = 0.
    track: tuple = ()
    total: int = 0
    fill: float = 0.
    target: float = 0.
    changed: float = 0.

    def painted(self, now):
        # Reuse Blender's own repaints during navigation. Only measure redraws
        # we requested, including the time after POST_PIXEL until the next
        # event loop turn (GPU presentation can block there).
        if not self.requested:
            self.due = now + self.interval
        self.requested = 0.

    def refresh_caption(self, region, now):
        # One pending WINDOW draw will already read the latest job, tile count
        # and elapsed time. Do not queue more while the image is being drawn.
        if not self.caption_requested or now - self.caption_requested >= 1.:
            self.caption_requested = now
            region.tag_redraw()

    def needs_redraw(self, now):
        if self.requested:
            # A blocked event loop can run timers before the next paint.
            # Re-tag a lost request without resetting the visible clock.
            if now - self.requested < 1.:
                return False
            self.requested = self.sample = now
            return True
        if self.split:
            # A late presentation has already consumed its frame budget.
            # Refresh the small header once, without queuing catch-up draws
            # or delaying it a second time after the main loop resumes.
            if now < self.due:
                return False
            self.requested = now
            self.due = now + _INTERVAL  # another editor may wake the shared timer earlier
            return True
        if self.sample:
            turn = now - self.sample
            self.sample = 0.
            # A WINDOW redraw includes the entire image. Let other events
            # through after a slow turn, then ramp back up on fast turns.
            if turn > .045:
                self.interval = min(.20, max(self.interval, turn * 2.))
                self.due = max(self.due, now + min(.10, turn))
            elif turn < .035:
                self.interval = max(_INTERVAL, self.interval * .75)
        if now < self.due:
            return False
        self.sample = self.requested = now
        self.due = now + self.interval
        return True

    def fraction(self, elapsed, counts):
        """Smooth newly confirmed coverage. Never extrapolate beyond delivered tiles."""
        ready, total = counts or (0, 0)
        target = ready / total if total else 0.
        t = min(1., max(0., (elapsed - self.changed) / .18))
        value = self.fill + (self.target - self.fill) * t * (2 - t)
        if self.total != total or target < self.target:
            value = self.fill = self.target = target
            self.total = total
        elif target > self.target:
            self.fill, self.target, self.changed = value, target, elapsed
        return value


def _processing(scene, uid):
    """Report active nodes separately from work that is only queued."""
    active = set()
    waiting = any(k[0] == uid and k[1] in ('preview', 'developer') for k in jobs._pending)
    for key, (process, _, _) in jobs._active.items():
        if key[0] == uid and key[1] in ('preview', 'developer'):
            # A completed Reader can be held until a composite finishes.
            if process.returncode is None:
                active.add('Reader' if key[1] == 'preview' else 'Developer')
            else:
                waiting = True
    worker = adaptive_preview._worker
    if (worker and worker.uid == uid and not worker.cancelled
            and (not worker.intent or worker.intent[0] == scene.session_uid)
            and (not worker.speculative or (worker.intent and worker.intent == adaptive_preview._intent))):
        active.add('Developer' if worker.developer else 'Reader')

    if not (film_preview._job or film_preview._mask_job or film_preview._pending or smart_preview._pending):
        return active, waiting
    # Never walk the internal node graph, poll a process or stat its files
    # from a draw. A Custom Compositor can own both a mask and a Film job.
    enabled = {effect.node_group.session_uid for effect in scene.compositor_effects
               if effect.enable_for_preview and effect.node_group}
    for job in (film_preview._job, film_preview._mask_job):
        if not job or job.cancelled or job.switch_requested or job.retire_at or not job.activity:
            continue
        owner, root, kind = job.activity
        if owner == scene.session_uid and root in enabled:
            active.add('Retouch' if kind == retouch_node.TYPE else 'Film')
    for token, source in smart_preview._pending.items():
        if token[0] in enabled:
            if smart_preview._running and smart_preview._running[0] == source:
                active.add('Developer')
            else:
                waiting = True
    return active, waiting or any(key[0] in enabled for key in film_preview._pending)


def _stage(context, region=None):
    scene, image = context.scene, context.space_data.image
    uid = scene.get(compositor.PHOTO_TAG)
    if not uid or jobs.export_running() or bpy.app.is_job_running('RENDER'):
        return
    if image and image.type != 'COMPOSITING':
        return
    if not image and not edited_preview.awaiting_viewer(context):
        return
    active, waiting = _processing(scene, uid)
    counts = viewport_tile.progress(scene, region or context.region) if image else None
    if counts and 0 <= counts[0] < counts[1]:
        active.add('Film')
    else:
        counts = None
    if len(active) == 1:
        card = active.pop()
        titles = {'Reader': 'Raw Reader', 'Developer': 'Raw Developer', 'Film': 'Film Simulation'}
        return titles.get(card, card), counts
    if active:
        # Compact simultaneous labels to leave space for elapsed time.
        # Keep Film first when the count belongs to its visible tiles.
        order = ('Film', 'Reader', 'Developer', 'Retouch') if counts else ('Reader', 'Developer', 'Retouch', 'Film')
        names = [name for name in order if name in active]
        if len(names) > 2:
            return '+'.join('Dev' if n == 'Developer' else n for n in names), counts
        return ' + '.join(names), counts
    # Blender reports the merged compositor job, not its current internal node.
    # The global flag alone does not identify the owner in a multi-window session.
    swap = adaptive_preview._swap
    if ((swap and swap[0] == scene.session_uid)
            or (bpy.app.is_job_running('COMPOSITE') and len(context.window_manager.windows) == 1)):
        return 'Compositing', None
    if (waiting or edited_preview.fitting(scene)
            or (adaptive_preview._intent and adaptive_preview._intent[0] == scene.session_uid
                and adaptive_preview.wants_decode(uid))):
        return 'Preparing preview', None


def _key(window, region):
    return window.as_pointer(), region.as_pointer()


def _top(area, region):
    # A hidden, bottom or detached header cannot share an edge with the
    # caption. Keep the original in-canvas animation in those editors.
    return next((r for r in area.regions if r.type == 'HEADER' and r.height > 2
                 and r.width > 2 and abs(r.y - region.y - region.height) <= 1), None)


def _window(area):
    return next((r for r in area.regions if r.type == 'WINDOW'), None)


def _rectangles(rects):
    global _shader
    vertices, colors = [], []

    for x, y, w, h, color in rects:
        if w > 0:
            vertices.extend(((x, y), (x+w, y), (x+w, y+h), (x, y), (x+w, y+h), (x, y+h)))
            colors.extend([color] * 6)

    if _shader is None:
        _shader = gpu.shader.from_builtin('SMOOTH_COLOR')
    batch = batch_for_shader(_shader, 'TRIS', {'pos': vertices, 'color': colors})
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        _shader.bind()
        batch.draw(_shader)
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def _paint(context, label, elapsed, counts):
    """Animate the thin track. With a top header this draw never visits the photo."""
    region = _window(context.area) if context.region.type == 'HEADER' else context.region
    session = _sessions[_key(context.window, region)]
    if not session.track:
        return
    x, top, span, thickness = session.track
    fill = session.fraction(elapsed, counts)
    rects = [(x, top, span, thickness, (.26, .29, .34, .84)),
             (x, top, fill * span, thickness, (.20, .58, 1., 1.))]
    # The travelling light is an activity indicator, independent of worker
    # messages and frame rate. Wrap at the edges without a pause or jump.
    offset = (elapsed / 1.25) % 1.
    for start in (offset - 1., offset):
        a, b = max(start, 0.), min(start + .24, 1.)
        rects.append((x + span * a, top, (b - a) * span, thickness, (.52, .82, 1., .95)))
    _rectangles(rects)


def _caption_key(context, stage, elapsed, split):
    # The running strip lives in the header. Redrawing WINDOW for a
    # seconds counter also asks Blender to present the entire photo.
    # During a native scan show its actual target size instead. Only a
    # node, size or coverage change should invalidate the photo caption.
    if split and stage[0] == 'Film Simulation':
        job = film_preview._job
        if (job and job.scan and job.owner_scene == context.scene.session_uid
                and not job.cancelled and not job.switch_requested and not job.retire_at):
            width, height = job.scan.size
            return stage, f'{width}×{height}'
    return stage, f'{int(elapsed)} s'


def _caption(context, label, elapsed, counts):
    region = context.region
    session = _sessions[_key(context.window, region)]
    scale = max(.75, context.preferences.system.ui_scale)
    left, right = gallery.visible_horizontal_span(context)
    margin, pad = round(12 * scale), round(8 * scale)
    width = min(round(240 * scale), right - left - 2 * margin)
    height = round((28 if session.split else 38) * scale)
    if width < 100 * scale or region.height < height + 2 * margin:
        session.track = ()
        return
    x = left + margin
    y = region.height - height - (0 if session.split else margin)
    thickness = max(2, round(3 * scale))
    if session.split:
        header = _top(context.area, region)
        session.track = x + region.x - header.x, 0, width, thickness
    else:
        session.track = x + pad, y + height - pad - thickness, width - 2 * pad, thickness
    _rectangles([(x, y, width, height, (.035, .042, .052, .88))])
    size = max(8, round(12 * scale))
    blf.size(0, size)
    count = f'{counts[0]}/{counts[1]}' if counts else ''
    info = (count + '   ' if count else '') + session.caption[1]
    # Prioritize the node name in narrow editors.
    if blf.dimensions(0, info)[0] + blf.dimensions(0, label)[0] > width - 3 * pad:
        info = count
    available = width - 2 * pad - blf.dimensions(0, info)[0]
    gallery._label(label, x + pad, y + pad, size, (.98, .98, 1., 1.), width=available - pad)
    gallery._label(info, x + pad + available, y + pad, size, (.74, .83, .96, 1.))


def _draw_header():
    context = bpy.context
    if not _sessions:
        return
    region = _window(context.area)
    if not region:
        return
    session = _sessions.get(_key(context.window, region))
    if not session or not session.split:
        return
    now = monotonic()
    session.painted(now)
    if (not viewer_background.is_viewer(context)
            or session.identity != (context.scene.session_uid, adaptive_preview._selection)
            or _top(context.area, region) != context.region):
        session.refresh_caption(region, now)
        return
    stage = _stage(context, region)
    elapsed = now - session.started
    if not stage or session.caption != _caption_key(context, stage, elapsed, True):
        session.refresh_caption(region, now)
    if stage:
        _paint(context, stage[0], elapsed, stage[1])


def _draw():
    context = bpy.context
    key = _key(context.window, context.region)
    stage = _stage(context) if viewer_background.is_viewer(context) else None
    if not stage and key not in _sessions:
        return
    header = _top(context.area, context.region)
    if not stage:
        old = _sessions.pop(key, None)
        if old and old.split and header:
            header.tag_redraw()
        return
    now = monotonic()
    identity = context.scene.session_uid, adaptive_preview._selection
    session = _sessions.get(key)
    if not session or session.identity != identity:
        session = _sessions[key] = _Session(identity, now)
        if not bpy.app.timers.is_registered(_pulse):
            bpy.app.timers.register(_pulse, first_interval=_INTERVAL)
    elapsed = now - session.started
    if session.split != (header is not None):
        session.split = header is not None
        session.requested = session.sample = session.due = 0.
        session.interval = _INTERVAL
    session.caption_requested = 0.
    session.caption = _caption_key(context, stage, elapsed, session.split)
    _caption(context, stage[0], elapsed, stage[1])
    if not session.split:
        session.painted(now)
        _paint(context, stage[0], elapsed, stage[1])


def _pulse():
    """Request only the moving track, coalescing updates within one editor."""
    if not _sessions:
        return None
    now = monotonic()
    delay = _INTERVAL
    visible = set()
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != 'IMAGE_EDITOR':
                continue
            for region in area.regions:
                if region.type != 'WINDOW':
                    continue
                key = _key(window, region)
                session = _sessions.get(key)
                if session and region.width > 1 and region.height > 1:
                    visible.add(key)
                    if session.needs_redraw(now):
                        header = _top(area, region) if session.split else None
                        (header or region).tag_redraw()
                    elif session.split and not session.requested:
                        # Wake at the remaining deadline after native paints
                        # rather than skipping a full frame.
                        delay = min(delay, max(_MIN_WAKE, session.due - now))
    for key in _sessions.keys() - visible:
        del _sessions[key]
    return delay if _sessions else None


@persistent
def _reset(*_):
    _sessions.clear()
    if bpy.app.timers.is_registered(_pulse):
        bpy.app.timers.unregister(_pulse)


def register():
    global _handle, _header_handle
    if not bpy.app.background and _handle is None:
        _handle = bpy.types.SpaceImageEditor.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
        _header_handle = bpy.types.SpaceImageEditor.draw_handler_add(_draw_header, (), 'HEADER', 'POST_PIXEL')
        for name in _HISTORY:
            getattr(bpy.app.handlers, name).append(_reset)


def unregister():
    global _handle, _header_handle, _shader
    if _handle is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_handle, 'WINDOW')
        bpy.types.SpaceImageEditor.draw_handler_remove(_header_handle, 'HEADER')
        _handle = _header_handle = _shader = None
        for name in _HISTORY:
            getattr(bpy.app.handlers, name).remove(_reset)
    _reset()
