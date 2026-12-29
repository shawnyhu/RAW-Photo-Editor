# SPDX-License-Identifier: GPL-3.0-or-later
"""Quick Cull's comparison surface, confined to the invoking Viewer."""
import blf
import gpu
from gpu_extras.batch import batch_for_shader
import numpy as np

from . import gallery

_BG = (.064, .066, .075, 1)
_PANEL = (.112, .118, .133, 1)
_BUTTON = (.195, .204, .225, 1)
_TEXT = (.94, .95, .97, 1)
_DIM = (.68, .70, .75, 1)
_BLUE = (.16, .38, .66, 1)
_GOLD = (1., .78, .30, 1)


def _texture(op, item, lib):
    data = op.cache.frames.get(item.uid)
    if data is None:
        if item.uid in op.cache.changed:
            return None, ''
        return gallery._texture(item.photo(lib), original_only=True), 'Thumbnail'
    cached = op.textures.get(item.uid)
    if cached is None:
        h, w = data.shape[:2]
        rgba = np.empty((h, w, 4), dtype=np.float32)
        np.multiply(data[::-1], 1/255., out=rgba[..., :3], dtype=np.float32)
        rgba[..., 3] = 1.
        pixels = gpu.types.Buffer('FLOAT', rgba.size, rgba.ravel())
        texture = gpu.types.GPUTexture((w, h), format='RGBA8', data=pixels)
        cached = op.textures[item.uid] = data, (texture, w, h)
    return cached[1], ''


def _image(packed, box, inspect):
    texture, w, h = packed
    x, y, width, height = box
    fit = min(width / w, height / h)
    x += (width - w*fit) / 2
    y += (height - h*fit) / 2
    right, top = x+w*fit, y+h*fit
    # Identical normalized coordinates across differently framed portraits.
    d = .4 if inspect else 1.
    u, v = (max(0., min(1.-d, c-d/2)) for c in (inspect or (.5, .5)))
    shader = gpu.shader.from_builtin('IMAGE')
    batch = batch_for_shader(shader, 'TRI_FAN', {
        'pos': ((x, y), (right, y), (right, top), (x, top)),
        'texCoord': ((u, v), (u+d, v), (u+d, v+d), (u, v+d))})
    shader.bind()
    shader.uniform_sampler('image', texture)
    batch.draw(shader)
    return x, y, w*fit, h*fit


def draw(op, context):
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        _canvas(op, context)
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def _canvas(op, context):
    state = op.review
    region = op.region
    left, right = gallery.visible_horizontal_span(context)
    s = max(.5, min(context.preferences.system.ui_scale, (right-left)/466, region.height/290))
    w, h = (right-left)/s, region.height/s
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    buttons = {}

    def rect(x, y, width, height, color, radius=0):
        bounds = (left+x*s, y*s, width*s, height*s)
        if radius:
            gallery._scroll_shape(*bounds, min(1., 2*radius/height), color, shader=shader)
        else:
            gallery._rectangle(shader, bounds, color)
        return bounds

    def text(label, x, y, width, size=12, color=_TEXT, centered=False):
        if centered:
            blf.size(0, max(8, round(size*s)))
            offset = max(0, (width*s-blf.dimensions(0, label)[0])*.5)
        else:
            offset = 0
        gallery._label(label, left+x*s+offset, y*s, size*s, color, width*s)

    def button(action, label, x, y, width, *, on=False, enabled=True, primary=False):
        color = _BLUE if primary else (.16, .29, .45, 1) if on else _BUTTON
        if enabled and op.hover == action:
            color = tuple(min(1., c + .09) for c in color)
        box = rect(x, y, width, 26, color if enabled else _PANEL, 5)
        text(label, x, y+9, width, color=_TEXT if enabled else (.45, .47, .5, 1), centered=True)
        if enabled:
            buttons[action] = box

    rect(-left/s, 0, region.width/s, h, _BG)
    rect(0, h-38, w, 38, _PANEL)
    text('Quick Cull', 12, h-24, 80, 14)
    text(f'{state.index+1} / {len(state.entries)}', 98, h-24, 90, 13, _DIM)
    if op.discard:
        text(f'Discard changes ({len(state.changes)})?' if w > 552 else 'Discard changes?',
             162, h-24, w-367, 12, _GOLD, True)
        button('keep', 'Go back', w-192, h-32, 76)
        button('cancel', 'Discard  Esc', w-111, h-32, 100)
    else:
        title = 'Original previews · Edits hidden' if w > 560 else 'Edits hidden'
        text(title, 191, h-24, w-292, 12, _DIM, True)
        button('cancel', 'Cancel  Esc', w-91, h-32, 80)
    rect(0, h-40, w * (state.index+1) / len(state.entries), 2, _BLUE)

    lib = op.owner.blender_raw
    op.image_boxes = []
    comparing = state.reference is not None
    width = (w-24) / 2 if comparing else w-16
    op.drawn = None
    for i, x in ((state.reference, 8), (state.index, w/2+4 if comparing else 8)):
        if i is None:
            continue
        item = state.entries[i]
        reference = i == state.reference
        packed, note = _texture(op, item, lib)
        if packed:
            bounds = _image(packed, (left+x*s, 140*s, width*s, (h-187)*s), op.inspect)
            op.image_boxes.append(bounds)
            if not reference:
                op.drawn = i
        else:
            note = ''
            label = 'Preview unavailable · Open in editor' if item.uid in op.cache.frames else 'Loading preview…'
            text(label, x, (h+70)/2, width, 13, _DIM, True)
        prefix = ('Reference   ' if reference else 'Candidate   ') if comparing else ''
        if note:
            note = ' · ' + note
        stars, flag = state.values(i)
        badge = ('P  ' if flag else '') + ('★' * stars)
        text(prefix + item.name, x+4, 98, width-10-60-int(bool(note))*65, 13, _DIM if reference else _TEXT)
        text(note, x+width-131, 98, 70, 11, _DIM)
        text(badge, x+width-62, 98, 62, 11, _GOLD, True)

    help_text = {
        'select': 'Replace selection with picks from this review, including existing picks',
        'auto': 'Advance after marking · Hold Shift to reverse for one photo',
        'edit': 'Save marks and develop the current photo',
        'done': 'Save marks and keep the original selection',
        'compare': 'Pin this photo on the left · Rate the photo on the right',
        'swap': 'Make the candidate the new reference',
        'undo': 'Undo the last mark · Ctrl/Cmd Z',
    }.get(op.hover, 'Hold on a photo to zoom both previews' if comparing else 'Hold on the photo to zoom the preview')
    if op.inspect:
        help_text = 'Preview ×2.5 · Release to fit'
    text(help_text, 10, 120, w-20, 11, _DIM, True)

    # Use one consistent position for scoring in single and comparison views.
    rect(0, 0, w, 88, _PANEL)
    start = (w-430)/2
    can_mark = op.drawn == state.index
    rating, picked = state.values(state.index)
    button('previous', '←', start, 51, 32, enabled=state.neighbor(-1) is not None)
    button('0', '0', start+39, 51, 24, enabled=can_mark)
    for star in range(1, 6):
        x = start+67+(star-1)*25
        lit = star <= rating
        if op.hover in ('1', '2', '3', '4', '5'):
            lit = star <= int(op.hover)
        text('★' if lit else '☆', x, 57, 25, 19, _GOLD if lit else _DIM, True)
        if can_mark:
            buttons[str(star)] = (left+x*s, 51*s, 25*s, 26*s)
    button('unpick' if picked else 'pick', 'Unpick  U' if picked else 'Pick  P', start+198, 51, 76,
           on=picked, enabled=can_mark)
    button('auto', 'Auto Next  A', start+280, 51, 110, on=state.advance)
    button('next', '→', start+398, 51, 32, enabled=state.neighbor(1) is not None)
    button('compare', 'Single  C' if comparing else 'Compare  C', 10, 12, 84,
           on=comparing, enabled=comparing or (len(state.entries) > 1 and can_mark))
    if comparing:
        button('swap', 'Swap' if w < 555 else 'Swap  Tab', 99, 12, 51 if w < 555 else 77)
    if w >= 555 or not comparing:
        button('undo', 'Undo', 181 if comparing else 99, 12, 52, enabled=bool(state.undo))
    button('select', f'Select Picks ({state.picks})', w-289, 12, 119, enabled=bool(state.picks))
    button('edit', 'Edit  ↵', w-164, 12, 73)
    button('done', 'Done', w-85, 12, 75, primary=True)
    op.buttons = buttons
