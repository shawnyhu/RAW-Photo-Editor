# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing and hit targets for the skin mask editor. No compositor connections are touched."""
from math import cos, sin, tau

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader
import numpy as np

from . import gallery


_TEXT = (.94, .95, .97, 1)
_MUTED = (.65, .70, .75, 1)
_PANEL = (.115, .127, .145, 1)
_ACCENT = (.13, .39, .52, 1)
_ACTIVE = (.32, .87, .97, 1)
_DARK = (.065, .072, .085, 1)
_MODES = ('PICK', 'ADD', 'ERASE', 'RESTORE')
VIEWS = ('Overlay', 'B&W', 'Photo')


def _shader():
    # Separate the linear reference (bottom-up) from the top-down float mask.
    # No readback of high-resolution RAW pixels is needed during painting.
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', 'mvp')
    info.push_constant('VEC4', 'tint')
    info.push_constant('FLOAT', 'gain')
    info.push_constant('INT', 'mode')
    info.sampler(0, 'FLOAT_2D', 'photo')
    info.sampler(1, 'FLOAT_2D', 'coverage')
    info.vertex_in(0, 'VEC2', 'pos')
    info.vertex_in(1, 'VEC2', 'uv')
    varying = gpu.types.GPUStageInterfaceInfo('mask_varyings')
    varying.smooth('VEC2', 'texCoord')
    info.vertex_out(varying)
    info.fragment_out(0, 'VEC4', 'outColor')
    info.vertex_source("""
        void main() {
            texCoord = uv;
            gl_Position = mvp * vec4(pos, 0.0, 1.0);
        }
    """)
    info.fragment_source("""
        void main() {
            float m = clamp(texture(coverage, vec2(texCoord.x, 1.0-texCoord.y)).r, 0.0, 1.0);
            vec4 source = texture(photo, texCoord);
            vec3 rgb = source.rgb * gain;
            float peak = max(rgb.r, max(rgb.g, rgb.b)) / max(source.a, 0.00001);
            // The compositor protects the deepest blacks, highlights and invisible RGB.
            m *= (source.a > 0.00001 ? 1.0 : 0.0) * smoothstep(0.004, 0.035, peak)
                * (1.0 - smoothstep(0.82, 1.08, peak));
            vec3 c = clamp(rgb, 0.0, 1.0);
            c = mix(12.92*c, 1.055*pow(c, vec3(1.0/2.4)) - 0.055, step(vec3(0.0031308), c));
            if (mode == 0) c = mix(c, tint.rgb, tint.a * m);
            if (mode == 1) c = vec3(m);
            outColor = vec4(c, 1.0);
        }
    """)
    return gpu.shader.create_from_info(info)


def _photo(op):
    if op.shader is None:
        op.shader = _shader()
    if op.dirty:
        values = np.ascontiguousarray(op.mask, dtype=np.float32)
        h, w = values.shape
        data = gpu.types.Buffer('FLOAT', w*h, values.ravel())
        op.texture = gpu.types.GPUTexture((w, h), format='R32F', data=data)
        op.dirty = False
    corners = ((0, 1), (1, 1), (1, 0), (0, 0))
    _draw_image(op, [op.screen_point(*point) for point in corners], corners, 2 if op.peek else op.view)


def _draw_image(op, vertices, corners, mode):
    shader = op.shader
    batch = batch_for_shader(shader, 'TRI_FAN', {
        'pos': vertices,
        'uv': [(min(1., max(0., u)), 1-min(1., max(0., v))) for u, v in corners],
    })
    shader.bind()
    shader.uniform_float('mvp', gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix())
    shader.uniform_float('gain', op.gain)
    shader.uniform_float('tint', (*op.tint, op.opacity))
    shader.uniform_int('mode', mode)
    shader.uniform_sampler('photo', gpu.texture.from_image(op.image))
    shader.uniform_sampler('coverage', op.texture)
    batch.draw(shader)


def _line(points, color, width=1.5):
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINE_STRIP', {'pos': [(x, y, 0.) for x, y in points]})
    shader.bind()
    shader.uniform_float('viewportSize', gpu.state.viewport_get()[2:])
    for thickness, shade in ((width+2, (.02, .02, .02, .7)), (width, color)):
        shader.uniform_float('lineWidth', thickness)
        shader.uniform_float('color', shade)
        batch.draw(shader)


def _thumbnails(op, x, top, width, rect, text):
    """Use the same GPU texture as the photo, even when the main view is monochrome."""
    s = op.unit
    columns = 4
    size = (width - (columns-1)*5*s) / columns
    rows = min(3, 1 + max(0, int((op.region.height-650*s)/(size+5*s))))
    count = columns * rows
    first = max(0, op.target) // count * count
    left_edge = x
    y = top-size
    w, h = op.size
    for i in range(first, min(first+count, len(op.faces))):
        row, col = divmod(i-first, columns)
        if row and col == 0:
            top -= size+5*s
            y = top-size
        x = left_edge + col*(size+5*s)
        x0, y0, x1, y1 = op.faces[i]['box']
        r = .69 * max(w*(x1-x0), h*(y1-y0))
        left = min(max(0., (x0+x1)/2 - r/w), max(0., 1-2*r/w))
        upper = min(max(0., (y0+y1)/2 - r/h), max(0., 1-2*r/h))
        right, lower = left+2*r/w, upper+2*r/h
        box = (x, y, size, size)
        op.buttons[i] = box
        weight = op.edits['weights'][i]
        shade = _ACTIVE if i == op.target else _TEXT if op.inside(box) else _DARK
        rect(x-1.5*s, y-1.5*s, size+3*s, size+3*s, shade)
        _draw_image(op, [(x, y), (x+size, y), (x+size, top), (x, top)],
                    [(left, lower), (right, lower), (right, upper), (left, upper)], 2)
        if not weight:
            rect(*box, (.03, .04, .05, .6))
        rect(x, y, (8+6*len(str(i+1)))*s, 15*s, _ACCENT if i == op.target else _DARK)
        text(str(i+1), x+4*s, y+4*s, 10*s, _TEXT)
        rect(x, y, size*weight, 2*s, _ACTIVE)
    return y-8*s


def _controls(op, rect, text):
    s, h, x = op.unit, op.region.height, op.canvas
    w = op.region.width - x
    rect(x, 0, w, h, _PANEL)
    x, w = x+12*s, w-24*s
    y = h - 24*s
    text('Skin Mask', x, y, 16*s, _TEXT)
    text(f'{len(op.faces)} faces' if len(op.faces) != 1 else '1 face', x+w-56*s, y, 12*s, _MUTED)
    y -= 10*s
    op.buttons = {}

    def row(*entries, height=26):
        nonlocal y
        y -= height*s
        width = (w - (len(entries)-1)*4*s) / len(entries)
        for i, (action, label, active) in enumerate(entries):
            left = x + i*(width+4*s)
            box = (left, y, width, height*s)
            hover = op.inside(box)
            if active is not None:
                op.buttons[action] = box
            bg = _ACCENT if active else (.27, .29, .33, 1) if hover and active is not None else (.19,.21,.24,1)
            rect(*box, bg)
            size = max(8, round(12*s))
            blf.size(0, size)
            tw = blf.dimensions(0, label)[0]
            text(label, left+max(2, (width-tw)*.5), y+(height-9)*.5*s, size,
                 _TEXT if active is not None else (.48,.51,.55,1), width-3)
        y -= 5*s

    def heading(label):
        nonlocal y
        y -= 17*s
        text(label, x, y, 11*s, _MUTED)
        y -= 8*s

    def slider(action, label, fraction, value, enabled=True):
        nonlocal y
        y -= 25*s
        if enabled:
            op.buttons[action] = (x, y, w, 25*s)
        rect(x, y, w, 25*s, _DARK)
        rect(x, y, w*fraction, 25*s, (.17, .30, .37, 1) if enabled else _PANEL)
        color = _TEXT if enabled else _MUTED
        text(label, x+7*s, y+8*s, 12*s, color)
        text(value, x+w-43*s, y+8*s, 12*s, color)
        y -= 5*s

    row(*[(name, name, op.view == i) for i, name in enumerate(VIEWS)])
    slider('opacity', 'Overlay opacity', op.opacity, f'{op.opacity:.0%}')
    row(('TINT', 'Color', False), ('GUIDES', 'Guides', op.guides), ('FIT', 'Fit photo', False))
    focused = op.target >= 0
    heading('FACE SELECTION' if op.faces else 'NO FACE FOUND   /   PAINT MANUALLY')
    if op.faces:
        y = _thumbnails(op, x, y, w, rect, text)
        row(('PREV', '<', False), ('PICK', f'#{op.target+1}' if focused else 'Pick', op.tool == 'PICK'),
            ('NEXT', '>', False), ('ZOOM', 'Zoom', False if focused else None))
        row(('ONLY', 'Only this face', False if focused else None), ('ALL', 'All faces', False))
        weight = op.edits['weights'][op.target] if focused else 0
        slider('weight', f'Face {op.target+1} strength' if focused else 'Pick a face first',
               weight, f'{weight:.0%}' if focused else '—', focused)
    row(('REST', 'Body skin', bool(op.edits['rest']) if op.node.selection == 'AUTO' else None),
        ('NONE', 'Start blank', False))
    heading('BRUSH   /   ' + (f'FACE {op.target+1} ONLY' if focused else 'WHOLE PHOTO'))
    row(('GLOBAL', 'Whole photo', not focused and op.tool != 'PICK'), ('PICK_FACE', 'Pick face', op.tool == 'PICK' if op.faces else None))
    row(*[(tool, title, op.tool == tool) for tool, title in zip(_MODES[1:], ('Add','Erase','Restore'))])
    slider('radius', 'Radius', op.radius/160, f'{round(op.radius)} px')
    slider('strength', 'Strength', op.strength, f'{op.strength:.0%}')
    slider('hardness', 'Hardness', op.hardness, f'{op.hardness:.0%}')
    heading(f"{len(op.edits['strokes'])} STROKES")
    row(('UNDO', 'Undo', False if op.undo else None), ('REDO', 'Redo', False if op.redo else None),
        ('RESET', 'Reset', False))
    y = min(y, 48*s)
    row(('CANCEL', 'Cancel', False), ('APPLY', 'Apply', True), height=34)


def draw(op):
    if bpy.context.area != op.area or bpy.context.region != op.region or bpy.context.window != op.window:
        return
    solid = gpu.shader.from_builtin('UNIFORM_COLOR')

    def rect(x, y, w, h, color):
        gallery._rectangle(solid, (x, y, w, h), color)

    text = gallery._label
    prev = gpu.state.blend_get()
    gpu.state.blend_set('ALPHA')
    try:
        rect(0, 0, op.region.width, op.region.height, _DARK)
        _photo(op)
        s = op.unit
        if op.guides and not op.peek and op.view != 2:
            if op.tool == 'PICK':
                for i, face in enumerate(op.faces):
                    x0, y0, x1, y1 = face['box']
                    x, top = op.screen_point(x0, y0)
                    right, bottom = op.screen_point(x1, y1)
                    if right < 0 or x > op.canvas or bottom > op.region.height or top < 0:
                        continue
                    weight = op.edits['weights'][i]
                    color = _ACTIVE if i == op.target else (_TEXT if weight else (.93, .57, .41, 1))
                    _line([(x,top), (right,top), (right,bottom), (x,bottom), (x,top)], color,
                          (2.5 if i == op.target else 1)*s)
                    label = f'{i+1}' + ('' if weight == 1 else f' · {weight:.0%}')
                    y = min(top+2*s, op.region.height-20*s)
                    rect(x, y, (9+8*len(label))*s, 18*s, _ACCENT if i == op.target else _DARK)
                    text(label, x+4*s, y+5*s, 12*s, color)
            elif op.target >= 0:
                oval = op.faces[op.target]['oval']
                _line([op.screen_point(*pt) for pt in (*oval, oval[0])], _ACTIVE, s)
        if op.tool != 'PICK' and op.on_canvas() and not op.peek and not op.pan:
            x, y = op.mouse
            for r in (op.radius, op.radius * op.hardness):
                if r > 1:
                    _line([(x+r*cos(a*tau/64), y+r*sin(a*tau/64)) for a in range(65)], _TEXT, 1.)
        hint = ('Pick a face   ·   Shift-click toggles   ·   Double-click or click a portrait to zoom'
                if op.tool == 'PICK' else 'Drag to paint   ·   Alt reverses   ·   [ ] size   ·   Ctrl Z undo')
        if op.target >= 0 and not op.edits['weights'][op.target] and op.tool != 'PICK':
            hint = f'Face {op.target+1} is off. Raise its strength to paint.'
        if op.node.inputs['Mask'].is_linked or op.node.inputs['Mask'].default_value != 1:
            hint = 'Before external Mask   ·   ' + hint
        rect(0, 0, op.canvas, 43*s, _PANEL)
        text(hint, 12*s, 25*s, 12*s, _TEXT, op.canvas-18*s)
        text('Wheel zoom   ·   Middle drag pan   ·   Hold Space for photo   ·   Enter apply   ·   Esc cancel',
             12*s, 8*s, 11*s, _MUTED, op.canvas-18*s)
        _controls(op, rect, text)
    finally:
        gpu.state.blend_set(prev)
