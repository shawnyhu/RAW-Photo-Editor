# SPDX-License-Identifier: GPL-3.0-or-later
"""RGB scopes and five draggable input levels for native Auto Level."""
import time
from dataclasses import dataclass

import bpy
import bpy.utils.previews
from bpy.app.handlers import persistent
from bpy.props import EnumProperty, FloatProperty, StringProperty
import numpy as np

from . import levels_math, levels_node, preview_guard

_cache = {}
_interests = {}
_previews = None
_registered = False
_dragging = None
_items = []
_capturing = False
_needs_redraw = False


@dataclass
class Scope:
    signature: object
    sample: object
    error: str = ''
    drawing: object = None
    dirty: bool = False
    scene_uid: int = 0
    retry_at: float = 0.
    retry_delay: float = 0.
    plot_key: object = None
    plot: object = None


def key(node):
    return node.id_data.session_uid, node.as_pointer()


def signature(scene, node):
    from . import film_preview
    return film_preview._signature(node, scene, inputs_only=True)


def points(node, sample):
    if node.auto_level:
        return (levels_math.auto_points(sample.low, sample.high) if sample else None) or (0., 1.)
    return node.black_point, node.white_point


def domain(sample, black, white):
    # Auto uses the visible interval; manual endpoints can expand this axis.
    return min(0., black), max(1., white)


_LABELS = ('Black', 'Shadows', 'Midtones', 'Highlights', 'White')
_FIELDS = ('level_black', 'level_shadows', 'level_midtones', 'level_highlights', 'level_white')
_COLORS = ((1., .33, .31), (.22, .86, .52), (.24, .60, 1.))
_SCOPES = ('RGB', 'Red', 'Green', 'Blue')


def handles(node, sample):
    # Auto is still a single black/white stretch. Interior points only become
    # independent when the user explicitly moves them in Manual.
    if node.auto_level:
        return levels_math.even_points(*points(node, sample))
    return levels_node.handles(node)


def _move_handle(node, original, index, value):
    """Keep local proportions when moving a boundary, including the midpoint."""
    if not np.isfinite(value) or value == float(np.float32(original[index])):
        return
    black, white = original[0], original[-1]
    gap = max(1e-7, (white-black)*1e-6)
    if index in (0, 4):
        start = min(value, white-gap) if index == 0 else black
        end = max(value, black+gap) if index == 4 else white
        if original == levels_math.even_points(black, white):
            levels_node.apply_points(node, start, end)
        else:
            slope = (end-start)/(white-black)
            inner = (start+(point-black)*slope for point in original[1:-1])
            levels_node.apply_handles(node, (start, *inner, end))
        return
    if index == 2:
        # The two sides may have been edited independently. Retain each
        # handle's position within its own half, including on a drag back.
        if white-black <= 4*gap:
            return
        middle = max(black+2*gap, min(value, white-2*gap))
        shadow = black + (original[1]-black)/(original[2]-black)*(middle-black)
        highlight = white - (white-original[3])/(white-original[2])*(white-middle)
        levels_node.apply_handles(node, (black, shadow, middle, highlight, white))
        return
    values = list(original)
    left, right = values[index-1], values[index+1]
    if right-left <= 2*gap:
        return
    values[index] = max(left+gap, min(value, right-gap))
    levels_node.apply_handles(node, values)


def _handle_property(index, label):
    # Transient proxies show the live automatic values without writing preview
    # measurements into the recipe or changing what a pasted Auto node measures.
    def get(node):
        entry = _cache.get(key(node))
        return handles(node, entry.sample if entry else None)[index]

    def set_value(node, value):
        entry = _cache.get(key(node))
        if node.auto_level and (not entry or not entry.sample or entry.error or entry.dirty):
            return
        try:
            _move_handle(node, handles(node, entry.sample if entry else None), index, value)
        except ValueError:
            return  # Invalid or unrepresentable float32 range. Keep the last valid curve.

    return FloatProperty(name=label, precision=3, step=.1, soft_min=0., soft_max=1.,
                         options={'SKIP_SAVE'}, get=get, set=set_value,
                         description=f'Input mapped to {index*25}% in all RGB channels. Editing switches Auto off')


def _curves(node, sample, limits, bins=256):
    """Keep the three source distributions on a shared scale, independent of edits."""
    channels = range(3) if node.level_scope == 'RGB' else (_SCOPES.index(node.level_scope)-1,)
    raw = {}
    for channel in channels:
        values = sample.rgb[:, channel] if sample.rgb is not None else sample.values
        counts = np.histogram(np.clip(values, *limits), bins=bins, range=limits)[0]
        raw[channel] = np.convolve(counts, (.15, .7, .15), mode='same')
    peak = max(1., max(c.max() for c in raw.values()))
    return tuple((i, np.sqrt(counts / peak)) for i, counts in raw.items())


def _scene(context, node):
    from . import native_effects
    owner = native_effects.owner_effect(node)
    return owner[0] if owner else context.scene


def _store(ident, scope):
    _cache.pop(ident, None)
    _cache[ident] = scope
    # Bound memory when browsing a large photo library, including failed reads.
    while len(_cache) > 8:
        stale = next(iter(_cache))
        del _cache[stale]
        if _previews is not None and str(stale) in _previews:
            del _previews[str(stale)]


def refresh(scene, node, *, input_state=None):
    """Refresh display data only. Automatic processing lives in the native graph."""
    global _capturing
    from . import film_node, film_preview, retouch_node, scene_pipeline
    sig, missing = input_state or signature(scene, node)
    if missing:
        raise ValueError('Waiting for the input preview')
    effect, parents = scene_pipeline.instance_for_node(scene, node, 'PREVIEW')
    if not effect:
        raise ValueError('Enable this card for preview to show its histogram')
    for _, upstream, _ in scene_pipeline.upstream(scene, (node.inputs['Image'],), effect=effect, parents=parents):
        if (upstream.bl_idname == retouch_node.TYPE and upstream.selection != 'COLOR'
                and (retouch_node.enabled(upstream) or upstream.outputs['Skin Mask'].is_linked)
                and not film_preview._result_image(upstream)
                and film_preview.preview_status(upstream)[0] != 'ERROR'):
            raise ValueError('Waiting for the upstream skin selection')
        if upstream.bl_idname in film_node.FILM_TYPES and upstream.live_preview:
            state, _ = film_preview.preview_status(upstream)
            # After a long composite the image can be decoded one tick before
            # Film's worker observes it. Do not render the temporary bypass.
            if state in {'QUEUED', 'PROCESSING'} or (
                    state == 'IDLE' and upstream.status == film_preview._WAITING_RAW):
                raise ValueError('Waiting for the upstream film preview')
    _capturing = True
    try:
        sample = levels_node.capture(scene, node)
    finally:
        _capturing = False
    _store(key(node), Scope(sig, sample, scene_uid=scene.session_uid))
    return sample


def current(scene, node):
    cached = _cache.get(key(node))
    sig, missing = signature(scene, node)
    if cached and cached.signature == sig and not cached.dirty and not missing and not cached.error:
        return cached.sample
    return refresh(scene, node, input_state=(sig, missing))


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'PROPERTIES', 'NODE_EDITOR', 'IMAGE_EDITOR'}:
                area.tag_redraw()


def _tick():
    global _needs_redraw
    if not _registered:
        return None
    if preview_guard.busy():
        return .25
    if _needs_redraw:
        _needs_redraw = False
        _redraw()
    now = time.monotonic()
    for ident, (scene_name, tree_name, node_name, seen) in list(_interests.items()):
        cached = _cache.get(ident)
        # A slow decode or composite can keep the UI busy for several seconds.
        # Recheck visible pending cards after the stall instead of losing them.
        if now - seen > 2.:
            _interests.pop(ident, None)
            if not cached or cached.dirty or cached.error:
                _redraw()
            continue
        # Never keep RNA objects across timer ticks, deletions or file loads.
        scene = bpy.data.scenes.get(scene_name)
        tree = bpy.data.node_groups.get(tree_name)
        node = tree.nodes.get(node_name) if tree else None
        if (not scene or not node or key(node) != ident
                or not any(window.scene == scene for window in bpy.context.window_manager.windows)):
            _interests.pop(ident, None)
            continue
        sig = None
        if cached and cached.signature is None and now < cached.retry_at:
            continue
        try:
            sig, missing = signature(scene, node)
            if cached and cached.signature == sig and not cached.dirty and not missing:
                if not cached.error or now < cached.retry_at:
                    continue
            if missing and cached and cached.error and now < cached.retry_at:
                continue
            refresh(scene, node, input_state=(sig, missing))
        except ReferenceError:
            _interests.pop(ident, None)
            _cache.pop(ident, None)
            continue
        except Exception as exc:
            # An exception escaping a Blender timer would disable all scopes
            # for the rest of this session. Report unexpected failures once.
            message = str(exc) or 'Could not read histogram input'
            repeated = cached and cached.error == message and cached.signature == sig
            if not repeated and not isinstance(exc, (RuntimeError, ValueError, OSError)):
                import traceback
                traceback.print_exc()
            # Errors may be transient even when the input signature is stable.
            # Back off on repeated failures, but keep polling an upstream job.
            delay = min(8., cached.retry_delay * 2) if repeated else 1.
            if message.startswith('Waiting'):
                delay = .5
            _store(ident, Scope(sig, None, message, scene_uid=scene.session_uid,
                                retry_at=time.monotonic()+delay, retry_delay=delay))
        if ident in _interests:
            _interests[ident] = _interests.pop(ident)  # Fair to other waiting cards.
        _redraw()
        break  # At most one whole-frame scope capture per timer tick.
    return .25 if _interests else .5


@persistent
def _composited(scene, *_args):
    global _needs_redraw
    # Generated/painted image buffers have no stable file identity. A completed
    # native recomposition is their invalidation signal; never poll pixels at idle.
    if _capturing:
        return
    for cached in _cache.values():
        if cached.scene_uid == scene.session_uid and cached.signature and not cached.signature[1]:
            cached.dirty = True
            _needs_redraw = True


@persistent
def _images_changed(_scene, graph):
    global _needs_redraw
    if not _capturing and any(isinstance(update.id, bpy.types.Image) for update in graph.updates):
        for cached in _cache.values():
            cached.dirty = True
        if _cache:
            _needs_redraw = True


def _histogram_image(node, sample, values, width, height):
    """The fixed output marks connect to the five moving input positions."""
    entry = _cache.get(key(node))
    limits = domain(sample, values[0], values[-1])
    margin = width // 32
    w, h = width - 2*margin, height - 6
    plot_key = (node.level_scope, limits, width, height)
    if entry and entry.sample is sample and entry.plot_key == plot_key:
        pixels = entry.plot.copy()
    else:
        pixels = np.zeros((height, width, 4), dtype=np.float32)
        graph = pixels[:h, margin:margin+w]
        graph[:] = (.235, .235, .235, 1.)
        yy = np.arange(h, dtype=np.float32)[:, None]
        lines = np.zeros_like(graph[:, :, :3])
        for channel, curve in _curves(node, sample, limits):
            # The same amount of each primary adds up to translucent white
            # wherever all three overlap, regardless of their drawing order.
            top = np.interp(np.linspace(0, len(curve)-1, w), np.arange(len(curve)), curve)*(h-14)
            graph[..., channel] += np.clip(top-yy+.5, 0., 1.)*.265
            prev, after = np.r_[top[0], top[:-1]], np.r_[top[1:], top[-1]]
            lower = (top + np.minimum(top, np.minimum(prev, after)))*.5
            upper = (top + np.maximum(top, np.maximum(prev, after)))*.5
            stroke = np.clip(2.1 - np.maximum(yy-upper, lower-yy), 0., 1.)
            np.maximum(lines, stroke[..., None]*_COLORS[channel], out=lines)
        np.maximum(graph[..., :3], lines, out=graph[..., :3])
        if entry and entry.sample is sample:
            entry.plot_key, entry.plot = plot_key, pixels.copy()
    # Draw anti-aliased lines over the source, independent of metering. The
    # bottom is input, the top is output, so untouched levels are vertical.
    x = np.arange(w, dtype=np.float32)[None, :]
    graph = pixels[:h, margin:margin+w, :3]
    for i, value in enumerate(values):
        start = (w-1)*(value-limits[0])/(limits[1]-limits[0])
        end = (w-1)*i*.25
        cursor = np.linspace(start, end, h, dtype=np.float32)[:, None]
        weight = np.clip(1.7-np.abs(x-cursor), 0., 1.)[..., None]*.34
        graph += (.62-graph)*weight
        if i in (1, 2, 3):
            center = margin + round(end)
            for d in range(16):
                half = round(.6*d)
                pixels[h-13+d, center-half:center+half+1] = (.44, .44, .44, 1.)
    return pixels


def _make_handles():
    """Transient icons for the five separate native buttons below the plot."""
    _items[:] = [('IDLE', 'Levels', '', 0, 0)]
    y, x = np.ogrid[:32, :32]
    for i, name in enumerate(_LABELS):
        icon = _previews.new(name)
        image = np.zeros((32, 32, 4), dtype=np.float32)
        radius = 13 if i == 2 else 11
        r = np.hypot(x-15.5, y-12)
        image[(r <= radius) | ((y >= 14) & (abs(x-15.5) <= (31-y)*.63))] = (.58, .58, .58, 1.)
        if i in (0, 4):
            image[r <= 6] = (i*.25, i*.25, i*.25, 1.)
        icon.icon_size = icon.image_size = (32, 32)
        icon.icon_pixels_float = icon.image_pixels_float = image.ravel()
        _items.append((name, name, f'Drag to set {name}. Shift for precision, Esc to cancel', icon.icon_id, i+1))


def _draw_handles(layout, context, node, sample, width, axis):
    """Split the native row at the marker positions, retaining five hit targets."""
    values = handles(node, sample)
    low, high = domain(sample, values[0], values[-1])
    button = min(20., width/5)
    # Spread only the hit targets of near-coincident handles. The chart and
    # readouts always show the exact values, even with a narrow input range.
    centers = []
    for i, value in enumerate(values):
        x = .5*width + ((value-low)/(high-low)-.5)*axis
        centers.append(min(width-(4.5-i)*button, max(x, centers[-1]+button if i else button/2)))
    row = layout.row(align=True)
    row.alignment = 'CENTER'
    row.emboss = 'NONE'
    row.context_pointer_set('photo_levels_owner', node)
    row.context_string_set('photo_levels_width', str(axis))
    row.scale_y = .85

    def space(distance):
        if distance > .5:
            blank = row.column(align=True)
            blank.ui_units_x = distance/20.
            blank.label(text='')

    left = 0.
    for i, x in enumerate(centers):
        space(x - button/2 - left)
        item = row.column(align=True)
        item.ui_units_x = button/20.
        if _dragging == key(node):
            # Replace the pressed control during a gesture so Blender releases
            # its pending enum selection before the next press.
            item.label(text='', icon_value=_items[i+1][3])
        else:
            item.prop_enum(context.window_manager, 'photo_levels_handle', _LABELS[i], text='')
        left = x + button/2
    space(width-left)


def _preview(node, sample):
    entry = _cache[key(node)]
    values = handles(node, sample)
    drawing = (node.level_scope, *values)
    name = str(key(node))
    image = _previews.get(name) or _previews.new(name)
    if entry.drawing != drawing:
        # Blender reserves a square for a native preview. Keep the lower
        # portion transparent and reuse it for the controls in the next rows.
        size = 512
        pixels = np.zeros((size, size, 4), dtype=np.float32)
        pixels[size//2:] = _histogram_image(node, sample, values, size, size//2)
        image.image_size = (size, size)
        image.image_pixels_float = pixels.ravel()
        entry.drawing = drawing
    return image.icon_id


def draw(layout, node, context):
    scene = _scene(context, node)
    _interests[key(node)] = scene.name, node.id_data.name, node.name, time.monotonic()
    layout = layout.column(align=True)
    layout.use_property_split = False
    layout.use_property_decorate = False
    row = layout.row(align=True)
    row.prop(node, 'level_scope', text='')
    toggle = row.operator('blender_raw.levels_action', text='Auto', depress=node.auto_level,
                          icon='CHECKBOX_HLT' if node.auto_level else 'CHECKBOX_DEHLT')
    toggle.tree_name, toggle.node_name = node.id_data.name, node.name
    entry = _cache.get(key(node))
    sample = entry.sample if entry else None
    ui_scale = context.preferences.system.ui_scale
    available = node.width-16. if context.area.type == 'NODE_EDITOR' else context.region.width/ui_scale-33.
    if sample and _previews is not None:
        width = min(480., max(128., available-4.))
        row = layout.row(align=True)
        row.alignment = 'CENTER'
        row.ui_units_y = width/40.
        row.template_icon(icon_value=_preview(node, sample), scale=width/20.)
        _draw_handles(layout, context, node, sample, width, (width-7.)*15/16)
    else:
        if preview_guard.busy():
            message = 'Waiting for the input preview…'
        else:
            message = entry.error if entry and entry.error else 'Reading input histogram…'
        layout.label(text=message, icon='INFO')
    fields = layout.row(align=True)
    fields.enabled = not node.auto_level or bool(sample and not entry.dirty)
    labels = _LABELS if available >= 286 else ('Black', 'Darks', 'Mid', 'Lights', 'White')
    weights = (18, 20, 21, 23, 18) if labels is _LABELS else (20,)*5
    for field, label, weight in zip(_FIELDS, labels, weights):
        cell = fields.column(align=True)
        cell.ui_units_x = weight/7
        heading = cell.row()
        heading.alignment = 'CENTER'
        heading.label(text=label)
        cell.prop(node, field, text='', slider=True)
    if sample and node.auto_level and levels_math.auto_points(sample.low, sample.high) is None:
        layout.label(text='No visible range — kept unchanged', icon='INFO')


def _target(op):
    tree = bpy.data.node_groups.get(op.tree_name)
    node = tree.nodes.get(op.node_name) if tree else None
    if not node or node.bl_idname != levels_node.TYPE or not tree.is_editable:
        raise ValueError('This Auto Level card is no longer available')
    return node


def _toggle(scene, node):
    if node.auto_level:
        sample = current(scene, node)
        levels_node.apply_points(node, *(levels_math.auto_points(sample.low, sample.high) or (0., 1.)))
    else:
        node.auto_level = True


def _press(wm, context):
    name = wm.photo_levels_handle
    if name == 'IDLE':
        return
    wm.photo_levels_handle = 'IDLE'
    node = getattr(context, 'photo_levels_owner', None)
    if node and _dragging is None:
        bpy.ops.blender_raw.drag_level('INVOKE_DEFAULT', tree_name=node.id_data.name,
                                       node_name=node.name, handle=name)


class BR_OT_drag_level(bpy.types.Operator):
    """Adjust one input by dragging its marker, without leaving the card."""
    bl_idname = 'blender_raw.drag_level'
    bl_label = 'Drag Level'
    bl_options = {'UNDO', 'BLOCKING', 'INTERNAL'}
    tree_name: StringProperty(options={'HIDDEN'})
    node_name: StringProperty(options={'HIDDEN'})
    handle: StringProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        global _dragging
        if event.type != 'LEFTMOUSE' or event.value != 'PRESS' or self.handle not in _LABELS:
            return {'CANCELLED'}
        node = _target(self)
        entry = _cache.get(key(node))
        if not entry or not entry.sample or entry.error or (node.auto_level and entry.dirty):
            return {'CANCELLED'}
        self.initial = handles(node, entry.sample)
        self.previous = levels_node.handles(node)
        self.auto = node.auto_level
        self.index = _LABELS.index(self.handle)
        self.bounds = domain(entry.sample, self.initial[0], self.initial[-1])
        width = float(context.photo_levels_width)*context.preferences.system.ui_scale
        if context.area.type == 'NODE_EDITOR':
            view = context.region.view2d
            width *= view.view_to_region(100., 0., clip=False)[0] - view.view_to_region(0., 0., clip=False)[0]
            width /= 100.
        self.speed = (self.bounds[1]-self.bounds[0])/max(1., width)
        self.x = event.mouse_x
        self.value = self.initial[self.index]
        self.moved = False
        _dragging = key(node)
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        global _dragging
        _dragging = None
        if self.moved:
            try:
                node = _target(self)
                levels_node.apply_handles(node, self.previous)
                if self.auto:
                    node.auto_level = True
            except (ReferenceError, ValueError):
                pass
        _redraw()

    def modal(self, context, event):
        global _dragging
        if event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}:
            self.cancel(context)
            return {'CANCELLED'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            if self.moved and levels_node.handles(_target(self)) == self.initial:
                self.cancel(context)
                return {'CANCELLED'}
            _dragging = None
            _redraw()
            return {'FINISHED'} if self.moved else {'CANCELLED'}
        if event.type == 'MOUSEMOVE' and event.mouse_x != self.x:
            self.value += (event.mouse_x-self.x)*self.speed*(.1 if event.shift else 1.)
            self.x = event.mouse_x
            self.value = max(self.bounds[0], min(self.bounds[1], self.value))
            try:
                node = _target(self)
                if self.moved and np.float32(self.value) == np.float32(self.initial[self.index]):
                    levels_node.apply_handles(node, self.initial)
                else:
                    _move_handle(node, self.initial, self.index, self.value)
                self.moved = self.moved or not node.auto_level
            except ValueError:
                pass
            _redraw()
        return {'RUNNING_MODAL'}


class BR_OT_levels_action(bpy.types.Operator):
    bl_idname = 'blender_raw.levels_action'
    bl_label = 'Auto Level'
    bl_description = 'Fit black and white to each photo. Turn off to keep the current levels for manual edits'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    tree_name: StringProperty(options={'HIDDEN'})
    node_name: StringProperty(options={'HIDDEN'})

    def execute(self, context):
        try:
            node = _target(self)
            _toggle(_scene(context, node), node)
            _redraw()
            return {'FINISHED'}
        except (ValueError, RuntimeError, OSError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}


@persistent
def clear(*_args):
    global _dragging, _needs_redraw
    _dragging = None
    _needs_redraw = False
    _cache.clear()
    _interests.clear()
    if _previews is not None:
        for name in list(_previews):
            if name not in _LABELS:
                del _previews[name]


def register():
    global _previews, _registered
    cls = levels_node.BR_NODE_auto_level
    for index, (field, label) in enumerate(zip(_FIELDS, _LABELS)):
        setattr(cls, field, _handle_property(index, label))
    cls.level_scope = EnumProperty(
        name='Histogram', items=[(name, name, f'Display {name} in the scope. The five levels affect RGB together')
                                 for name in _SCOPES], options={'SKIP_SAVE'})
    bpy.utils.register_class(BR_OT_levels_action)
    if not bpy.app.background:
        _previews = bpy.utils.previews.new()
        _make_handles()
        bpy.utils.register_class(BR_OT_drag_level)
        bpy.types.WindowManager.photo_levels_handle = EnumProperty(
            items=lambda wm, context: _items, default=0, update=_press, options={'HIDDEN', 'SKIP_SAVE'})
        _registered = True
        # load_pre clears the old graph references. Keep the reader running
        # for the new file even when the extension stays enabled.
        bpy.app.timers.register(_tick, first_interval=.25, persistent=True)
    bpy.app.handlers.load_pre.append(clear)
    bpy.app.handlers.undo_post.append(clear)
    bpy.app.handlers.redo_post.append(clear)
    bpy.app.handlers.composite_post.append(_composited)
    bpy.app.handlers.depsgraph_update_post.append(_images_changed)


def unregister():
    global _previews, _registered
    _registered = False
    clear()
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _previews is not None:
        del bpy.types.WindowManager.photo_levels_handle
        bpy.utils.unregister_class(BR_OT_drag_level)
        _items.clear()
        bpy.utils.previews.remove(_previews)
        _previews = None
    bpy.app.handlers.undo_post.remove(clear)
    bpy.app.handlers.redo_post.remove(clear)
    bpy.app.handlers.composite_post.remove(_composited)
    bpy.app.handlers.depsgraph_update_post.remove(_images_changed)
    bpy.app.handlers.load_pre.remove(clear)
    bpy.utils.unregister_class(BR_OT_levels_action)
    for field in (*_FIELDS, 'level_scope'):
        delattr(levels_node.BR_NODE_auto_level, field)
