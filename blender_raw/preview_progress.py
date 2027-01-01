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
               native_effects, retouch_node, smart_preview, viewer_background, viewport_tile)


_handle = _shader = None
_sessions = {}
_INTERVAL = 1. / 40.
_HISTORY = ('load_pre', 'undo_pre', 'redo_pre')


@dataclass
class _Session:
    # Scalar identity only. Never retain a Scene, Image, node or region over undo.
    identity: tuple
    started: float
    requested: float = 0.
    total: int = 0
    fill: float = 0.
    target: float = 0.
    changed: float = 0.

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


def _processing(scene):
    """Identify running cards from job ownership, never their last saved status."""
    running = {job.key[0] for job in (film_preview._job, film_preview._mask_job)
               if job and not job.cancelled and not job.switch_requested}
    if not running and not smart_preview._pending:
        return
    labels = []
    for effect in scene.compositor_effects:
        tree = effect.node_group
        if not tree or not effect.enable_for_preview:
            continue
        if tree.session_uid in running:
            label = 'Retouch' if tree.get(native_effects.KIND_TAG) == retouch_node.TYPE else 'Film Simulation'
        elif any(key[0] == tree.session_uid for key in smart_preview._pending):
            label = 'Raw Developer'
        else:
            continue
        if label not in labels:
            labels.append(label)
    return ' + '.join(labels)


def _stage(context):
    scene, image = context.scene, context.space_data.image
    uid = scene.get(compositor.PHOTO_TAG)
    if not uid or jobs.export_running() or bpy.app.is_job_running('RENDER'):
        return
    if image and image.type != 'COMPOSITING':
        return
    if not image and not edited_preview.awaiting_viewer(context):
        return
    if jobs.developing(uid):
        return ('Raw Reader' if (uid, 'preview') in jobs._active or (uid, 'preview') in jobs._pending
                else 'Raw Developer'), None
    worker = adaptive_preview._worker
    if (worker and worker.uid == uid and not worker.cancelled
            and (not worker.speculative or worker.intent == adaptive_preview._intent)):
        return ('Raw Developer' if worker.developer else 'Raw Reader'), None
    counts = viewport_tile.progress(scene, context.region) if image else None
    if counts and 0 <= counts[0] < counts[1]:
        return 'Film Simulation', counts
    label = _processing(scene)
    if label:
        return label, None
    # Blender reports the merged compositor job, not its current internal node.
    # The global flag alone does not identify the owner in a multi-window session.
    swap = adaptive_preview._swap
    if ((swap and swap[0] == scene.session_uid)
            or (bpy.app.is_job_running('COMPOSITE') and len(context.window_manager.windows) == 1)):
        return 'Compositing', None
    if edited_preview.fitting(scene):
        return 'Preparing preview', None


def _key(window, region):
    return window.as_pointer(), region.as_pointer()


def _paint(context, label, elapsed, counts):
    global _shader
    region = context.region
    scale = max(.75, context.preferences.system.ui_scale)
    left, right = gallery.visible_horizontal_span(context)
    margin, pad, height = (round(n * scale) for n in (12, 9, 38))
    width = min(round(240 * scale), right - left - 2 * margin)
    if width < 100 * scale or region.height < height + 2 * margin:
        return
    x, y = left + margin, region.height - margin - height
    span, thickness = width - 2 * pad, max(2, round(3 * scale))
    fill = _sessions[_key(context.window, region)].fraction(elapsed, counts)
    vertices, colors = [], []

    def rect(x, y, w, h, color):
        if w > 0:
            vertices.extend(((x, y), (x+w, y), (x+w, y+h), (x, y), (x+w, y+h), (x, y+h)))
            colors.extend([color] * 6)

    rect(x, y, width, height, (.035, .042, .052, .88))
    x += pad
    top = y + height - pad - thickness
    rect(x, top, span, thickness, (.26, .29, .34, .84))
    rect(x, top, fill * span, thickness, (.20, .58, 1., 1.))
    # The travelling light is an activity indicator, independent of worker
    # messages and frame rate. Wrap at the edges without a pause or jump.
    offset = (elapsed / 1.25) % 1.
    for start in (offset - 1., offset):
        a, b = max(start, 0.), min(start + .24, 1.)
        rect(x + span * a, top, (b - a) * span, thickness, (.52, .82, 1., .95))
    if _shader is None:
        _shader = gpu.shader.from_builtin('SMOOTH_COLOR')
    batch = batch_for_shader(_shader, 'TRIS', {'pos': vertices, 'color': colors})
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        _shader.bind()
        batch.draw(_shader)
        size = max(8, round(12 * scale))
        blf.size(0, size)
        info = (f'{counts[0]}/{counts[1]}   ' if counts else '') + f'{elapsed:.1f} s'
        available = span - blf.dimensions(0, info)[0]
        gallery._label(label, x, y + pad, size, (.98, .98, 1., 1.), width=available - pad)
        gallery._label(info, x + available, y + pad, size, (.74, .83, .96, 1.))
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def _draw():
    context = bpy.context
    key = _key(context.window, context.region)
    stage = _stage(context) if viewer_background.is_viewer(context) else None
    if not stage:
        _sessions.pop(key, None)
        return
    now = monotonic()
    identity = context.scene.session_uid, adaptive_preview._selection
    session = _sessions.get(key)
    if not session or session.identity != identity:
        session = _sessions[key] = _Session(identity, now)
        if not bpy.app.timers.is_registered(_pulse):
            bpy.app.timers.register(_pulse, first_interval=_INTERVAL)
    session.requested = 0.
    _paint(context, stage[0], now - session.started, stage[1])


def _pulse():
    """Only redraw the active WINDOW. Never refresh headers, sidebars or the node graph."""
    if not _sessions:
        return None
    now = monotonic()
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
                if session and (not session.requested or now - session.requested < 1.):
                    visible.add(key)
                    if not session.requested:
                        region.tag_redraw()
                        session.requested = now
    for key in _sessions.keys() - visible:
        del _sessions[key]
    return _INTERVAL if _sessions else None


@persistent
def _reset(*_):
    _sessions.clear()
    if bpy.app.timers.is_registered(_pulse):
        bpy.app.timers.unregister(_pulse)


def register():
    global _handle
    if not bpy.app.background and _handle is None:
        _handle = bpy.types.SpaceImageEditor.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
        for name in _HISTORY:
            getattr(bpy.app.handlers, name).append(_reset)


def unregister():
    global _handle, _shader
    if _handle is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_handle, 'WINDOW')
        _handle = _shader = None
        for name in _HISTORY:
            getattr(bpy.app.handlers, name).remove(_reset)
    _reset()
