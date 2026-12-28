# SPDX-License-Identifier: GPL-3.0-or-later
"""Interactive skin selection in a temporary overlay on the photo workspace."""
from contextlib import ExitStack

import bpy
from bpy.app.handlers import persistent
from bpy.props import StringProperty

from . import crop_node, film_bake, retouch_draw, retouch_maps, retouch_mask, retouch_node

_active = None
_SPACES = {'IMAGE_EDITOR': bpy.types.SpaceImageEditor, 'NODE_EDITOR': bpy.types.SpaceNodeEditor,
           'VIEW_3D': bpy.types.SpaceView3D}
_COLORS = ((.03, .86, 1.), (1., .18, .23), (.63, 1., .15))
_SLIDERS = {'radius', 'strength', 'hardness', 'opacity', 'weight'}


@persistent
def stop(*_):
    if _active:
        _active.cancel(None)


def editing(node):
    return _active is not None and _active.key == (node.id_data.session_uid, node.as_pointer())


def _draw():
    if _active:
        retouch_draw.draw(_active)


class BR_OT_reset_skin_mask(bpy.types.Operator):
    bl_idname = 'blender_raw.reset_skin_mask'
    bl_label = 'Reset Skin Mask'
    bl_description = 'Restore automatic selection for every face. Keep all retouch strengths'
    bl_options = {'UNDO'}

    def execute(self, context):
        node = getattr(context, 'retouch_node', None)
        if not node or node.bl_idname != retouch_node.TYPE:
            return {'CANCELLED'}
        retouch_node.set_edits(node, '')
        return {'FINISHED'}


class BR_OT_edit_skin_mask(bpy.types.Operator):
    bl_idname = 'blender_raw.edit_skin_mask'
    bl_label = 'Edit Skin Mask'
    bl_description = 'Inspect detected skin, pick faces and paint corrections over the Retouch input'
    bl_options = {'UNDO', 'BLOCKING'}
    tree_name: StringProperty(options={'HIDDEN'})
    node_name: StringProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        global _active
        from . import film_preview
        tree = bpy.data.node_groups.get(self.tree_name)
        self.node = tree.nodes.get(self.node_name) if tree else None
        if not self.node or self.node.bl_idname != retouch_node.TYPE or not tree.is_editable:
            return {'CANCELLED'}
        self.source = self.node.node_tree.nodes[retouch_node.CACHE_NODE].image
        if (self.node.selection == 'COLOR' or self.node.mute
                or (not self.source and not film_preview.can_request_mask(self.node))):
            self.report({'WARNING'}, 'Enable automatic skin detection and wait for its preview')
            return {'CANCELLED'}
        stop()
        self.window, self.screen, self.scene = context.window, context.screen, context.scene
        self.key = tree.session_uid, self.node.as_pointer()
        self.selection = self.node.selection
        self.resources = ExitStack()
        if not self.source:
            # Keep the UI responsive while the ordinary preview worker runs.
            # The same click opens the brush once the current map is bound.
            self.buttons = {}
            timer = context.window_manager.event_timer_add(.1, window=self.window)
            self.resources.callback(context.window_manager.event_timer_remove, timer)
        elif not self.open_mask(context):
            return {'CANCELLED'}
        _active = self
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def open_mask(self, context):
        try:
            candidates = [a for a in self.screen.areas if a.type in _SPACES]
            if not candidates:
                raise ValueError('Open an Image Editor or Compositor for the mask')
            self.area = max(candidates, key=lambda a: a.width*a.height*(2 if a.type == 'IMAGE_EDITOR' else 1))
            self.region = next(r for r in self.area.regions if r.type == 'WINDOW')
            if self.region.width < 380 or self.region.height < 350:
                raise ValueError('Enlarge the photo viewer to edit the mask')
            self.space_type = self.area.type
            direct = film_bake.direct_raw_image(self.scene, self.node)
            if direct:
                self.image, exposure = direct
                self.gain = 2.**exposure
            else:
                self.image = self.resources.enter_context(crop_node.reference(self.scene, self.node))
                self.gain = 1.
            self.size = tuple(self.image.size)
            if self.size != tuple(self.source.size) or not all(self.size):
                raise ValueError('Wait for skin detection to finish updating the photo')
            self.faces = retouch_maps.people(self.source)
            channel = 0 if self.selection == 'FACE' else 1
            self.detected = retouch_maps.read(self.source, side=2048)[..., channel].copy()
            self.edits = retouch_mask.decode(self.node.mask_edits, self.faces)
            self.initial = retouch_mask.encode(self.edits)
            self.cache, self.buttons, self.undo, self.redo = {}, {}, [], []
            self.tool, self.target = ('PICK' if self.faces else 'ADD'), -1
            self.radius, self.strength, self.hardness = 28., 1., .45
            self.opacity, self.tint, self.view, self.peek = .55, _COLORS[0], 0, False
            self.brush = self.pan = self.drag = self.shader = self.texture = None
            self.mouse = (-1, -1)
            self.ui_scale = context.preferences.system.ui_scale
            self.guides = True
            self.fit()
            self.refresh()
            host = _SPACES[self.space_type]
            handle = host.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')
            self.resources.callback(host.draw_handler_remove, handle, 'WINDOW')
            self.window.cursor_modal_set('CROSSHAIR')
            self.resources.callback(self.window.cursor_modal_restore)
            self.area.tag_redraw()
            return True
        except (RuntimeError, ValueError, OSError, ReferenceError) as exc:
            self.cancel(context)
            self.report({'WARNING'}, str(exc))
            return False

    def cancel(self, context):
        global _active
        if _active is self:
            _active = None
        self.texture = self.shader = None
        self.resources.close()
        try:
            self.area.tag_redraw()
        except (AttributeError, ReferenceError):
            pass

    @property
    def unit(self):
        return min(self.ui_scale, self.region.height / 650, self.region.width / 550)

    @property
    def canvas(self):
        return self.region.width - 236*self.unit

    def inside(self, box):
        x, y, w, h = box
        a, b = self.mouse
        return x <= a < x+w and y <= b < y+h

    def on_canvas(self):
        x, y = self.mouse
        return 0 <= x < self.canvas and 43*self.unit < y < self.region.height

    def fit(self, target=-1):
        x0, y0, x1, y1 = self.faces[target]['box'] if target >= 0 else (0, 0, 1, 1)
        w, h = self.size
        height = self.region.height - 43*self.unit
        self.zoom = min(self.canvas / max(1, (x1-x0)*w), height / max(1, (y1-y0)*h))
        self.zoom *= .64 if target >= 0 else .96
        self.left = (self.canvas - (x0+x1)*w*self.zoom)/2
        self.top = self.region.height - (height - (y0+y1)*h*self.zoom)/2

    def screen_point(self, u, v):
        return self.left + u*self.zoom*self.size[0], self.top - v*self.zoom*self.size[1]

    def uv(self):
        x, y = self.mouse
        return (x-self.left)/(self.size[0]*self.zoom), (self.top-y)/(self.size[1]*self.zoom)

    def refresh(self):
        self.base = retouch_mask.base(self.detected, self.faces, self.edits, cache=self.cache)
        self.mask = self.base.copy()
        for stroke in self.edits['strokes']:
            i = stroke['target']
            weight = self.edits['weights'][i] if i >= 0 else 1.
            retouch_mask.paint(self.mask, self.base, self.faces, stroke, weight, cache=self.cache)
        self.dirty = True

    def checkpoint(self):
        # Finished strokes are immutable. Share them between history entries.
        self.undo.append(dict(self.edits, weights=self.edits['weights'][:], strokes=self.edits['strokes'][:]))
        del self.undo[:-80]
        self.redo.clear()

    def history(self, action):
        src, dst = (self.undo, self.redo) if action == 'UNDO' else (self.redo, self.undo)
        if src:
            dst.append(self.edits)
            self.edits = src.pop()
            self.refresh()

    def select(self, event):
        u, v = self.uv()
        hits = []
        for i, face in enumerate(self.faces):
            x0, y0, x1, y1 = face['box']
            if x0 <= u < x1 and y0 <= v < y1:
                hits.append((((2*u-x0-x1)/(x1-x0))**2 + ((2*v-y0-y1)/(y1-y0))**2, i))
        if not hits:
            self.target = -1
            return
        self.focus(min(hits)[1], event.shift, event.value == 'DOUBLE_CLICK')

    def focus(self, index, toggle, zoom):
        self.target = index
        if toggle:
            self.checkpoint()
            weights = self.edits['weights']
            weights[self.target] = 0. if weights[self.target] else 1.
            self.refresh()
        elif zoom:
            self.fit(self.target)

    def point(self):
        if not self.on_canvas():
            return
        x, y = (round(value, 7) for value in self.uv())
        points = self.edits['strokes'][-1]['points']
        if not points or points[-1] != (x, y):
            points.append((x, y))
            self.brush.point(x, y)
            self.dirty = True

    def start_brush(self, event):
        if not all(0 <= v <= 1 for v in self.uv()):
            return
        weight = self.edits['weights'][self.target] if self.target >= 0 else 1.
        if not weight or not self.strength:
            return
        if self.view == 2:
            self.view = 0
        mode = self.tool
        if event.alt:
            mode = 'ADD' if mode == 'ERASE' else 'ERASE'
        radius = min(1., self.radius / (self.zoom * max(self.size)))
        stroke = dict(mode=mode, target=self.target, radius=radius, strength=self.strength,
                      hardness=self.hardness, points=[])
        self.checkpoint()
        self.edits['strokes'].append(stroke)
        self.brush = retouch_mask.Brush(self.mask, self.base, self.faces, stroke, weight, cache=self.cache)
        self.point()

    def slider(self):
        left, _, width, _ = self.buttons[self.drag]
        fraction = min(1., max(0., (self.mouse[0] - left) / width))
        fraction = round(fraction, 2)
        if self.drag == 'weight':
            if self.edits['weights'][self.target] == fraction:
                return
            self.edits['weights'][self.target] = fraction
            self.refresh()
        elif self.drag == 'radius':
            self.radius = max(1., fraction * 160)
        else:
            setattr(self, self.drag, fraction)

    def action(self, name):
        if name in _SLIDERS:
            if name == 'weight':
                self.checkpoint()
            self.drag = name
            self.slider()
        elif name in retouch_draw.VIEWS:
            self.view = retouch_draw.VIEWS.index(name)
        elif name == 'GUIDES':
            self.guides = not self.guides
        elif name == 'TINT':
            self.tint = _COLORS[(_COLORS.index(self.tint)+1) % len(_COLORS)]
            self.view = 0
        elif name in {'ADD', 'ERASE', 'RESTORE'}:
            self.tool = name
            if self.view == 2:
                self.view = 0
        elif name == 'GLOBAL':
            self.target = -1
            if self.tool == 'PICK':
                self.tool = 'ADD'
        elif name in {'PICK', 'PICK_FACE'}:
            self.tool = 'PICK'
            self.guides = True
            if self.view == 2:
                self.view = 0
        elif name in {'PREV', 'NEXT'} and self.faces:
            step = 1 if name == 'NEXT' else -1
            self.target = ((self.target + step) % len(self.faces) if self.target >= 0
                           else (0 if step == 1 else len(self.faces)-1))
            self.fit(self.target)
        elif name in {'ZOOM', 'FIT'}:
            self.fit(self.target if name == 'ZOOM' else -1)
        elif name in {'UNDO', 'REDO'}:
            self.history(name)
        elif name in {'ONLY', 'ALL', 'NONE', 'RESET', 'REST'}:
            self.checkpoint()
            if name == 'RESET':
                self.edits = retouch_mask.new(self.faces)
                self.target, self.tool = -1, 'PICK' if self.faces else 'ADD'
            elif name == 'REST':
                self.edits['rest'] = float(not self.edits['rest'])
            elif name == 'NONE':
                self.edits.update(weights=[0.] * len(self.faces), rest=0., strokes=[])
                self.target, self.tool = -1, 'ADD'
            elif name == 'ONLY':
                self.edits.update(weights=[float(i == self.target) for i in range(len(self.faces))], rest=0.)
            elif name == 'ALL':
                self.edits['weights'] = [1.] * len(self.faces)
            self.refresh()

    def modal(self, context, event):
        try:
            if (_active is not self or context.window.screen != self.screen or context.window.scene != self.scene
                    or self.node.selection != self.selection or self.node.mute):
                self.cancel(context)
                return {'CANCELLED'}
            if not self.source:
                from . import film_preview, scene_pipeline
                if event.type == 'ESC':
                    self.cancel(context)
                    return {'CANCELLED'}
                # A pending brush owns navigation just like an open brush.
                # Letting bare arrows through would change Blender's frame.
                if (event.type in {'LEFT_ARROW', 'RIGHT_ARROW'} and not
                        (event.shift or event.ctrl or event.alt or event.oskey)):
                    return {'RUNNING_MODAL'}
                if event.type != 'TIMER':
                    return {'PASS_THROUGH'}
                effect = scene_pipeline.effect_for_node(self.scene, self.node)
                phase, message = film_preview.preview_status(self.node)
                if (not effect or not effect.enable_for_preview or phase == 'ERROR'
                        or (phase == 'IDLE' and message != film_preview._DEFERRED)):
                    self.cancel(context)
                    return {'CANCELLED'}
                if phase != 'READY':
                    return {'PASS_THROUGH'}
                self.resources.close()
                self.source = film_preview._result_image(self.node)
                return {'RUNNING_MODAL'} if self.open_mask(context) else {'CANCELLED'}
            if (self.area.type != self.space_type
                    or self.node.node_tree.nodes[retouch_node.CACHE_NODE].image != self.source):
                self.cancel(context)
                return {'CANCELLED'}
            self.mouse = event.mouse_x-self.region.x, event.mouse_y-self.region.y
            kind, press = event.type, event.value in {'PRESS', 'DOUBLE_CLICK'}
            action = None
            if kind in {'LEFTMOUSE', 'MOUSEMOVE'}:
                if self.brush:
                    self.point()
                elif self.drag:
                    self.slider()
                elif kind == 'LEFTMOUSE' and press and not self.peek:
                    action = next((name for name, box in self.buttons.items() if self.inside(box)), None)
                    if isinstance(action, int):
                        self.focus(action, event.shift, True)
                        action = None
                    elif not action and self.on_canvas():
                        if self.tool == 'PICK':
                            self.select(event)
                        else:
                            self.start_brush(event)
                elif self.pan:
                    x, y = self.mouse
                    self.left += x-self.pan[0]
                    self.top += y-self.pan[1]
                    self.pan = self.mouse
                if kind == 'LEFTMOUSE' and not press:
                    self.drag = self.brush = None
            elif kind == 'SPACE':
                self.peek = press
            elif kind == 'WINDOW_DEACTIVATE':
                self.pan = self.brush = self.drag = None
                self.peek = False
            elif kind == 'ESC':
                action = 'CANCEL'
            elif not self.brush and not self.drag:
                if kind == 'MIDDLEMOUSE':
                    self.pan = self.mouse if press and self.on_canvas() else None
                elif kind in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} and self.on_canvas():
                    step = 1.22 if kind == 'WHEELUPMOUSE' else 1/1.22
                    x, y = self.mouse
                    if 24 < self.zoom * step * max(self.size) < 128 * max(self.size):
                        self.zoom *= step
                        self.left, self.top = x+(self.left-x)*step, y+(self.top-y)*step
                elif press:
                    if kind == 'Z' and (event.ctrl or event.oskey):
                        action = 'REDO' if event.shift else 'UNDO'
                    elif kind in {'LEFT_BRACKET', 'RIGHT_BRACKET'}:
                        self.radius = max(1., min(160., self.radius*(1.22 if kind == 'RIGHT_BRACKET' else 1/1.22)))
                    elif kind == 'M':
                        self.view = (self.view+1) % len(retouch_draw.VIEWS)
                    else:
                        action = {'RET':'APPLY', 'NUMPAD_ENTER':'APPLY', 'B':'ADD', 'E':'ERASE', 'R':'RESTORE',
                                  'F':'PICK', 'H':'GUIDES', 'HOME':'FIT', 'LEFT_ARROW':'PREV', 'RIGHT_ARROW':'NEXT'}.get(kind)
            if action == 'APPLY':
                text = retouch_mask.encode(self.edits)
                if text != self.initial:
                    retouch_node.set_edits(self.node, text)
                self.cancel(context)
                return {'FINISHED'}
            if action == 'CANCEL':
                self.cancel(context)
                return {'CANCELLED'}
            if action:
                self.action(action)
            if not kind.startswith('TIMER'):
                self.area.tag_redraw()
        except (RuntimeError, ValueError, OSError, ReferenceError) as exc:
            self.cancel(context)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


def register():
    bpy.utils.register_class(BR_OT_reset_skin_mask)
    bpy.utils.register_class(BR_OT_edit_skin_mask)
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        handlers.append(stop)


def unregister():
    stop()
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        handlers.remove(stop)
    bpy.utils.unregister_class(BR_OT_edit_skin_mask)
    bpy.utils.unregister_class(BR_OT_reset_skin_mask)
