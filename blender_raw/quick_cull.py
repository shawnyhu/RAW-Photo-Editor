# SPDX-License-Identifier: GPL-3.0-or-later
"""Review originals without activating a scene for each candidate."""
from contextlib import ExitStack
from dataclasses import dataclass

import bpy
from bpy.app.handlers import persistent

from . import catalog, cull_draw, cull_preview, filters, gallery, viewer_background


_active = None
_KEYS = dict(LEFT_ARROW='previous', RIGHT_ARROW='next', P='pick', U='unpick',
             A='auto', C='compare', TAB='swap', ESC='cancel', RET='edit', NUMPAD_ENTER='edit')
_KEYS.update({key: str(i) for i, key in enumerate(('ZERO', 'ONE', 'TWO', 'THREE', 'FOUR', 'FIVE'))})


@dataclass(frozen=True)
class Entry:
    index: int
    uid: str
    name: str
    path: str
    rating: int
    flagged: bool

    def photo(self, lib):
        if self.index < len(lib.photos):
            photo = lib.photos[self.index]
            if (photo.uid, photo.filepath) == (self.uid, self.path):
                return photo
        raise ValueError('Gallery changed during Quick Cull')


class Review:
    """Freeze filter order and stage decisions until one undoable commit."""
    def __init__(self, shown, scene):
        self.entries = [Entry(i, p.uid, p.name, p.filepath, p.rating, p.flagged) for i, p in shown]
        self.index = next((i for i, (_, p) in enumerate(shown) if p.scene == scene), 0)
        self.reference = None
        self.direction = 1
        self.advance = True
        self.changes = {}
        self.picks = sum(item.flagged for item in self.entries)
        self.undo = []
        self.redo = []

    def values(self, index):
        item = self.entries[index]
        return self.changes.get(index, (item.rating, item.flagged))

    def neighbor(self, direction):
        pos = self.index + direction
        if pos == self.reference:
            pos += direction
        return pos if 0 <= pos < len(self.entries) else None

    def nearby(self):
        i, step = self.index, self.direction
        for pos in (i, self.reference, i+step, i-step, i+2*step, i-2*step):
            if pos is not None and 0 <= pos < len(self.entries):
                yield pos

    def move(self, direction):
        target = self.neighbor(direction)
        if target is not None:
            self.direction, self.index = direction, target

    def compare(self):
        if self.reference is not None:
            self.reference = None
        elif len(self.entries) > 1:
            self.reference = self.index
            self.move(1 if self.index+1 < len(self.entries) else -1)

    def _set(self, index, values):
        self.picks += int(values[1]) - int(self.values(index)[1])
        item = self.entries[index]
        if values == (item.rating, item.flagged):
            self.changes.pop(index, None)
        else:
            self.changes[index] = values

    def mark(self, key, shift=False):
        rating, picked = before = self.values(self.index)
        if key in ('pick', 'unpick'):
            picked = key == 'pick'
        else:
            rating = int(key)
        after = rating, picked
        if before != after:
            self.undo.append((self.index, before, after))
            self.redo.clear()
            self._set(self.index, after)
        if self.advance != shift:
            self.move(1)

    def history(self, redo):
        source, destination = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if source:
            item = source.pop()
            destination.append(item)
            self.index, before, after = item
            if self.reference == self.index:
                self.reference = None
            self._set(self.index, after if redo else before)

    def commit(self, lib, select_picks=False):
        # Validate all targets before writing any of them. A second Blender
        # window could have removed photos or edited marks during this pass.
        validate = range(len(self.entries)) if select_picks else self.changes
        for i in validate:
            item = self.entries[i]
            photo = item.photo(lib)
            if (photo.rating, photo.flagged) != (item.rating, item.flagged):
                raise ValueError('Photo ratings or flags changed in another window')
        for i, (rating, picked) in self.changes.items():
            photo = self.entries[i].photo(lib)
            photo.rating, photo.flagged = rating, picked
        if select_picks:
            picked = {item.uid for i, item in enumerate(self.entries) if self.values(i)[1]}
            for photo in lib.photos:
                if photo.selected != (photo.uid in picked):
                    photo.selected = photo.uid in picked


@persistent
def stop(*_):
    if _active:
        _active.cancel(None)


def _viewer(context):
    if viewer_background.is_viewer(context):
        return context.area
    if gallery._is_gallery(context) and context.workspace.get('blender_raw_workspace'):
        return next((area for area in context.screen.areas
                     if area.type == 'IMAGE_EDITOR' and area.spaces.active.mode == 'VIEW'), None)


def _draw():
    op = _active
    context = bpy.context
    if op and context.window == op.window and context.area == op.area and context.region == op.region:
        try:
            cull_draw.draw(op, context)
        except Exception as exc:
            op.draw_error = str(exc) or type(exc).__name__


class BR_OT_quick_cull(bpy.types.Operator):
    bl_idname = 'blender_raw.quick_cull'
    bl_label = 'Quick Cull'
    bl_description = ('Review the filtered Gallery with original previews, without effects. '
                      'Use 0–5 to rate, P/U to pick or unpick, and C to compare')
    bl_options = {'UNDO', 'BLOCKING'}

    @classmethod
    def poll(cls, context):
        return bool(not bpy.app.background and not _active and _viewer(context)
                    and not context.screen.is_animation_playing and not context.window.modal_operators
                    and context.scene and len(catalog.library(context).photos))

    def invoke(self, context, event):
        global _active
        lib = catalog.library(context)
        shown = filters.filtered(lib)
        if not shown:
            self.report({'INFO'}, 'No photos match the Gallery filters')
            return {'CANCELLED'}
        self.window, self.area = context.window, _viewer(context)
        self.region = next(r for r in self.area.regions if r.type == 'WINDOW')
        with context.temp_override(area=self.area, region=self.region):
            left, right = gallery.visible_horizontal_span(context)
        if right-left < 380 or self.region.height < 270:
            self.report({'INFO'}, 'Enlarge the photo Viewer for Quick Cull')
            return {'CANCELLED'}
        self.owner = lib.id_data
        self.discard = False
        self.review = Review(shown, context.scene)
        self.cache = cull_preview.Cache()
        self.buttons, self.textures = {}, {}
        self.draw_error = self.hover = ''
        self.drawn = None
        self.resources = ExitStack()
        self.resources.callback(self.cache.close)
        try:
            self.focus(lib)
            timer = context.window_manager.event_timer_add(.045, window=self.window)
            self.resources.callback(context.window_manager.event_timer_remove, timer)
            host = bpy.types.SpaceImageEditor
            handle = host.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
            self.resources.callback(host.draw_handler_remove, handle, 'WINDOW')
            context.window_manager.modal_handler_add(self)
        except Exception:
            self.cancel(context)
            raise
        _active = self
        self.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def focus(self, lib):
        state = self.review
        # An auto-advance must never let a second keystroke rate a frame
        # which hasn't been drawn yet. Manual arrows may still skip ahead.
        self.drawn = None
        self.buttons.clear()
        self.image_boxes = []
        self.inspect = None
        self.hover = ''
        positions = list(dict.fromkeys(state.nearby()))[:5]
        self.cache.focus(state.entries[i].photo(lib) for i in positions)
        visible = {state.entries[i].uid for i in (state.index, state.reference) if i is not None}
        self.textures = {uid: value for uid, value in self.textures.items()
                         if uid in visible and self.cache.frames.get(uid) is value[0]}

    def cancel(self, context):
        global _active
        if _active is self:
            _active = None
        self.textures.clear()
        self.resources.close()
        try:
            self.area.tag_redraw()
        except ReferenceError:
            pass

    def finish(self, context, action, lib):
        state = self.review
        if action == 'cancel':
            if state.changes and not self.discard:
                self.discard = True
                self.area.tag_redraw()
                return {'RUNNING_MODAL'}
            self.cancel(context)
            return {'CANCELLED'}
        if action == 'select' and not state.picks:
            return {'RUNNING_MODAL'}
        item = state.entries[state.index]
        if action == 'edit':
            item.photo(lib)
        state.commit(lib, select_picks=action == 'select')
        self.cancel(context)
        gallery._redraw(context)
        if action == 'edit':
            try:
                gallery._activate(context, item.index, item.photo(lib))
            except RuntimeError as exc:
                # Marks have already been committed. Keep Blender's Undo step.
                self.report({'WARNING'}, f'Marks saved. Cannot open photo · {exc}')
                return {'FINISHED'}
        if action == 'select':
            _, hidden = gallery._filter_scope(lib)
            message = '1 pick selected' if state.picks == 1 else f'{state.picks} picks selected'
            if hidden:
                message += f' · {hidden} hidden by Gallery filters'
            self.report({'WARNING'} if hidden else {'INFO'}, message)
        elif state.changes:
            self.report({'INFO'}, f'Quick Cull · {len(state.changes)} changed · {state.picks} picked')
        return {'FINISHED'}

    def modal(self, context, event):
        if _active is not self:
            return {'CANCELLED'}
        try:
            if self.draw_error:
                raise RuntimeError(self.draw_error)
            lib = self.owner.blender_raw
            if (self.area not in list(self.window.screen.areas) or self.area.type != 'IMAGE_EDITOR'
                    or self.area.spaces.active.mode != 'VIEW'):
                raise ValueError('Photo workspace changed')
            state = self.review
            if event.type == 'TIMER':
                if self.cache.tick():
                    self.area.tag_redraw()
                return {'RUNNING_MODAL'}
            action = None
            if event.type in ('MOUSEMOVE', 'LEFTMOUSE'):
                x, y = event.mouse_x - self.region.x, event.mouse_y - self.region.y
                if event.type == 'LEFTMOUSE' and event.value == 'RELEASE' and self.inspect:
                    self.inspect = None
                    self.area.tag_redraw()
                if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
                    for a, b, w, h in self.image_boxes:
                        if a <= x < a+w and b <= y < b+h:
                            self.inspect = ((x-a)/w, (y-b)/h)
                            self.area.tag_redraw()
                            return {'RUNNING_MODAL'}
                hit = next((key for key, (a, b, w, h) in self.buttons.items()
                            if a <= x < a+w and b <= y < b+h), '')
                if self.hover != hit:
                    self.hover = hit
                    self.area.tag_redraw()
                if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
                    action = hit
            elif event.value == 'PRESS' and not event.alt:
                if event.ctrl or event.oskey:
                    if event.type == 'Z':
                        action = 'redo' if event.shift else 'undo'
                else:
                    action = _KEYS.get(event.type)
                if event.is_repeat and action not in {'previous', 'next'}:
                    return {'RUNNING_MODAL'}
            if not action:
                return {'RUNNING_MODAL'}
            if action != 'cancel':
                self.discard = False
            if action in {'done', 'cancel', 'select', 'edit'}:
                if action != 'cancel' and catalog.library(context).id_data != self.owner:
                    raise ValueError('Photo library changed')
                return self.finish(context, action, lib)
            old = state.index, state.reference
            if action in ('next', 'previous'):
                state.move(1 if action == 'next' else -1)
            elif action in ('undo', 'redo'):
                state.history(action == 'redo')
            elif action == 'auto':
                state.advance = not state.advance
            elif action == 'compare':
                if state.reference is not None or self.drawn == state.index:
                    state.compare()
            elif action == 'swap' and state.reference is not None:
                state.index, state.reference = state.reference, state.index
            elif self.drawn == state.index and (action.isdigit() or action in ('pick', 'unpick')):
                item = state.entries[state.index]
                if self.cache.current(item.photo(lib)):
                    state.mark(action, event.shift)
                else:
                    self.focus(lib)
                    self.report({'WARNING'}, 'Original changed. Check the new preview before marking')
            if old != (state.index, state.reference):
                self.focus(lib)
            self.area.tag_redraw()
            return {'RUNNING_MODAL'}
        except (AttributeError, IndexError, RuntimeError, ValueError, OSError, ReferenceError) as exc:
            self.cancel(context)
            self.report({'WARNING'}, f'Quick Cull stopped · {exc}')
            return {'CANCELLED'}


def _header(self, context):
    if viewer_background.is_viewer(context) and catalog.library(context).photos:
        row = self.layout.row(align=True)
        row.operator_context = 'INVOKE_REGION_WIN'
        wide = context.area.width / context.preferences.system.ui_scale >= 620
        row.operator(BR_OT_quick_cull.bl_idname, text='Quick Cull' if wide else '', icon='SEQ_PREVIEW')


def register():
    bpy.utils.register_class(BR_OT_quick_cull)
    bpy.types.IMAGE_HT_header.append(_header)
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre,
                     bpy.app.handlers.redo_pre, bpy.app.handlers.exit_pre):
        handlers.append(stop)


def unregister():
    stop()
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre,
                     bpy.app.handlers.redo_pre, bpy.app.handlers.exit_pre):
        handlers.remove(stop)
    bpy.types.IMAGE_HT_header.remove(_header)
    bpy.utils.unregister_class(BR_OT_quick_cull)
