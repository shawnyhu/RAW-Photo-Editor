# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep replaced preview images alive until Blender's compositor is idle."""
import bpy
from bpy.app.handlers import persistent


_pending = {}
detail_revision = 0
focus_revision = 0


def invalidate_focus():
    # A Reader rebind can change a completed Viewer, yet still be the
    # expected refinement of a live detail tile. Keep those lifetimes apart.
    global focus_revision
    focus_revision += 1


def invalidate_detail():
    # RNA updates may run during a composite. Only invalidate the transient
    # layer here. The main timer will dispose of its texture and scratch file.
    global detail_revision
    detail_revision += 1
    invalidate_focus()


def busy():
    return bpy.app.is_job_running('COMPOSITE') or bpy.app.is_job_running('RENDER')


def discard(image):
    if image.users or image.library:
        return
    if bpy.app.background and not busy():
        bpy.data.images.remove(image, do_unlink=False)
        return
    # An evaluated graph on a worker may still refer to the old Image even
    # after the last RNA user has been unlinked. Never hold RNA across undo.
    _pending[image.session_uid] = image.name
    if not bpy.app.timers.is_registered(_collect):
        bpy.app.timers.register(_collect, first_interval=.35)


def _collect():
    if busy():
        return .2
    for uid, name in tuple(_pending.items()):
        _pending.pop(uid)
        image = bpy.data.images.get(name)
        # Blender marks our disposable, rescaled slider drafts as dirty.
        if (image and image.session_uid == uid and not image.users and not image.library
                and (not image.is_dirty or 'photo_editor_film_draft' in image) and not image.packed_file):
            bpy.data.images.remove(image, do_unlink=False)
    return None


@persistent
def _reset(*_args):
    _pending.clear()
    if bpy.app.timers.is_registered(_collect):
        bpy.app.timers.unregister(_collect)


def register():
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        handlers.append(_reset)


def unregister():
    _reset()
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        handlers.remove(_reset)
