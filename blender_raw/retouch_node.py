# SPDX-License-Identifier: GPL-3.0-or-later
"""Portrait masks from the offline worker, full-resolution retouching in the compositor."""
from collections import Counter

import bpy
from bpy.props import EnumProperty, FloatProperty, StringProperty


from . import preview_guard, retouch_maps
from .retouch_maps import people


TYPE = 'BlenderRawRetouch'
EDIT_NODE = 'Edited Skin Mask'
CACHE_NODE = 'Portrait Mask'
_STRENGTHS = ('smoothing', 'blemishes', 'wrinkles', 'even_tone', 'dark_circles', 'whitening')
CONTROLS = (*_STRENGTHS, 'texture', 'tint')
# Small offsets relative to the pixel's own luminance. Remove their Rec.709
# luminance component below so changing the tint won't change exposure.
_TINTS = {'NATURAL': (0., 0., 0.), 'ROSE': (.085, -.018, .035),
          'COOL': (-.045, 0., .095), 'WARM': (.075, .018, -.07)}
_SCALES = {'Fine': .008, 'Detail': .068, 'Tone': .175}


def make_tree():
    tree = bpy.data.node_groups.new('.Photo Retouch', 'CompositorNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        tree.interface.new_socket(name='Image', in_out=direction, socket_type='NodeSocketColor')
    mask = tree.interface.new_socket(name='Mask', in_out='INPUT', socket_type='NodeSocketFloat')
    mask.min_value, mask.max_value, mask.default_value = 0., 1., 1.
    mask.description = 'Limit the automatic skin selection to this area'
    tree.interface.new_socket(name='Skin Mask', in_out='OUTPUT', socket_type='NodeSocketFloat')
    _build(tree)
    return tree


def _build(tree):
    link = tree.links.new

    def node(kind, name):
        item = tree.nodes.new(kind)
        item.name = item.label = name
        return item

    def connect(value, socket):
        if isinstance(value, (float, int)):
            socket.default_value = value
        else:
            link(value, socket)

    def math(name, operation, a, b=0., *, clamp=False):
        item = node('ShaderNodeMath', name)
        item.operation, item.use_clamp = operation, clamp
        connect(a, item.inputs[0])
        connect(b, item.inputs[1])
        return item.outputs[0]

    def product(name, a, b):
        return math(name, 'MULTIPLY', a, b)

    def ramp(name, value, start, end):
        item = node('ShaderNodeMapRange', name)
        item.interpolation_type = 'SMOOTHSTEP'
        link(value, item.inputs[0])
        item.inputs[1].default_value, item.inputs[2].default_value = start, end
        return item.outputs[0]

    def mix(name, a, b, factor):
        item = node('ShaderNodeMix', name)
        item.data_type = 'RGBA'
        for key, value in (('A', a), ('B', b), ('Factor', factor)):
            connect(value, next(s for s in item.inputs if s.name == key and s.enabled))
        return next(s for s in item.outputs if s.enabled)

    def scale(name, image, amount):
        item = node('ShaderNodeVectorMath', name)
        item.operation = 'SCALE'
        link(image, item.inputs[0])
        link(amount, item.inputs['Scale'])
        return item.outputs[0]

    def luma(name, image):
        item = node('CompositorNodeRGBToBW', name)
        link(image, item.inputs['Image'])
        return item.outputs[0]

    def value(name):
        return node('ShaderNodeValue', name).outputs[0]

    def weighted(name, weight):
        item = node('CompositorNodeSetAlpha', name)
        item.inputs['Type'].default_value = 'Apply Mask'
        link(image, item.inputs['Image'])
        link(weight, item.inputs['Alpha'])
        return item.outputs[0]

    def average(name, pixels, minimum):
        # Blur premultiplied samples and coverage together, then normalize.
        # Neither transparent borders nor excluded features tint adjacent skin.
        size = node('CompositorNodeRelativeToPixel', name + ' Scale')
        size.reference_dimension = 'Greater'
        link(image, size.inputs['Image'])
        radius = math(name + ' Radius', 'MAXIMUM', size.outputs[0], minimum)
        blur = node('CompositorNodeBlur', name + ' Blur')
        blur.inputs['Type'].default_value = 'Fast Gaussian'
        link(radius, blur.inputs['Size'])
        link(pixels, blur.inputs['Image'])
        straight = node('CompositorNodePremulKey', name + ' Average')
        straight.inputs['Type'].default_value = 'To Straight'
        link(blur.outputs[0], straight.inputs['Image'])
        return straight.outputs[0]

    source = node('NodeGroupInput', 'Source').outputs
    image = source['Image']
    output = node('NodeGroupOutput', 'Output')
    cache = node('CompositorNodeImage', CACHE_NODE)
    # The worker writes a centred EXR, even for translated input branches.
    info = node('CompositorNodeImageInfo', 'Canvas')
    axes = node('ShaderNodeSeparateXYZ', 'Offset')
    move = node('CompositorNodeTranslate', 'Mask Position')
    link(image, info.inputs['Image'])
    link(info.outputs['Location'], axes.inputs[0])
    link(cache.outputs['Image'], move.inputs['Image'])
    for axis in ('X', 'Y'):
        link(axes.outputs[axis], move.inputs[axis])
    detected = node('CompositorNodeSeparateColor', 'Detected Skin')
    link(move.outputs['Image'], detected.inputs['Image'])
    value('No Detection').default_value = 0.

    # Color Range is an explicit alternative for old projects and manual use.
    hsv = node('CompositorNodeSeparateColor', 'Skin HSV')
    hsv.mode = 'HSV'
    link(image, hsv.inputs['Image'])
    hue, saturation, intensity, alpha = hsv.outputs
    visible = math('Visible', 'GREATER_THAN', alpha, 1e-5)
    peak = math('Straight Value', 'DIVIDE', product('Visible Value', intensity, visible), alpha)
    offset = math('Warm Hue', 'SUBTRACT', hue, .06)
    warm = ramp('Skin Hues', math('Hue Distance', 'PINGPONG', offset, .5), .083, .033)
    chromatic = ramp('Protect Neutrals', saturation, .08, .25)
    muted = ramp('Protect Vivid Colors', saturation, .96, .77)
    color = product('Skin Color', warm, product('Skin Saturation', chromatic, muted))
    low = ramp('Protect Blacks', peak, .004, .035)
    high = ramp('Protect Highlights', peak, 1.08, .82)
    selection = product('Skin Selection', color, product('Tonal Range', low, high))
    skin = math('Skin Mask', 'MULTIPLY', selection, source['Mask'], clamp=True)
    link(skin, output.inputs['Skin Mask'])
    orbital = product('Eye Coverage', detected.outputs['Blue'], 1.)

    # Split the luminance into fine texture, uneven detail and large-scale
    # modelling. Attenuate the middle band without replacing pores by noise.
    pixels = weighted('Selected Pixels', skin)
    fine = average('Fine', pixels, 2.)
    local = average('Detail', pixels, 9.)
    original = luma('Source Luminance', image)
    fine_y = luma('Fine Luminance', fine)
    local_y = luma('Local Luminance', local)
    mid = math('Middle Band', 'SUBTRACT', local_y, fine_y)
    residual = math('Relative Residual', 'DIVIDE', mid, local_y)
    magnitude = math('Contrast Magnitude', 'ABSOLUTE', residual)
    detail = math('Original Texture', 'SUBTRACT', product('Covered Fine', fine_y, alpha), original)
    contrast = math('Fine Contrast', 'DIVIDE', detail, original)
    edge = ramp('Protect Edges', math('Fine Magnitude', 'ABSOLUTE', contrast), .32, .06)
    structure = ramp('Preserve Shape', magnitude, .52, .18)
    safe = product('Preserve Contours', edge, structure)

    # Match luminance first so freckles of light and shade alone are not
    # interpreted as shifts in colour. Test both a spot and a wider patch.
    def color_cast(name, sample, light):
        gain = math(name + ' Gain', 'DIVIDE', fine_y, light)
        target = scale(name + ' Chroma', sample, gain)
        dist = node('ShaderNodeVectorMath', name + ' Distance')
        dist.operation = 'DISTANCE'
        link(fine, dist.inputs[0])
        link(target, dist.inputs[1])
        return math(name + ' Difference', 'DIVIDE', dist.outputs['Value'], fine_y)

    cast = ramp('Color Anomaly', color_cast('Local', local, local_y), .035, .19)
    spot = math('Spot Confidence', 'MAXIMUM', cast, ramp('Tonal Anomaly', magnitude, .025, .115))
    heal = product('Spot Repair', product('Spots', spot, safe), value('Blemishes'))
    ridge = ramp('Dark Creases', residual, .008, .067)
    lines = product('Line Repair', ridge, value('Wrinkles'))
    amount = math('Detail Repair', 'ADD', lines, value('Smoothing'), clamp=True)
    repair = math('Luminance Repair', 'MAXIMUM', product('Contour Guard', safe, amount), heal)
    # Estimate a cleaner reference from surrounding skin. Do not let a dark
    # eye socket or a red patch dominate its own replacement colour.
    outlier = math('Outliers', 'MAXIMUM', orbital, spot)
    trust = math('Sample Confidence', 'SUBTRACT', 1., product('Rejection', outlier, .93))
    broad = average('Tone', weighted('Reference Samples', product('Reference Weight', skin, trust)), 17.)
    broad_y = luma('Reference Luminance', broad)
    # A wider spot biases the middle band's reference. Only compensate
    # where *both* neighbourhoods agree on the sign of the correction, and
    # limit the extra gain to prevent flattening facial modelling.
    remaining = math('Residual Bias', 'SUBTRACT', broad_y, local_y)
    bias = math('Relative Bias', 'DIVIDE', remaining, mid, clamp=True)
    extra = product('Recover Spots', math('Limit Bias', 'MINIMUM', bias, .65), heal)
    strength = math('Combined Repair', 'ADD', repair, extra)
    mid_delta = product('Correct Detail', product('Covered Detail', mid, alpha), strength)
    texture = product('Texture Strength', edge, value('Texture Reduction'))
    corrected = math('Recovered Luminance', 'ADD', original,
                     math('Dodge and Burn', 'ADD', mid_delta, product('Reduce Texture', detail, texture)))

    shade = math('Shadow Ratio', 'DIVIDE', broad_y, fine_y)
    shadow = math('Under-eye Shadow', 'SUBTRACT', shade, 1., clamp=True)
    eye = product('Under-eye Strength', orbital, value('Dark Circles'))
    recovery = product('Under-eye Lift', eye, math('Limit Lift', 'MINIMUM', shadow, .65))
    brightness = product('Balanced Light', corrected, math('Eye Gain', 'ADD', recovery, 1.))
    base = scale('Restore Texture', image, math('Light Gain', 'DIVIDE', brightness, original))
    skin_tone = scale('Matched Skin Tone', broad, math('Match Luminance', 'DIVIDE', brightness, broad_y))
    patch = ramp('Patch Anomaly', color_cast('Broad', broad, broad_y), .075, .32)
    anomaly = math('Color Deviation', 'MAXIMUM', cast, patch)
    cast_fix = product('Whitening Correction', anomaly, value('Color Repair'))
    tone_fix = math('Tone Repair', 'MAXIMUM', value('Even Tone'), cast_fix)
    selective = math('Selective Color Repair', 'MAXIMUM', heal, eye)
    balance = math('Color Strength', 'MAXIMUM', tone_fix, selective)
    balanced = mix('Balance Color', base, skin_tone, balance)

    # Neutralize some chroma before applying a luminance-neutral tint. The
    # same headroom curve tapers the lift and tint away from highlights.
    headroom = math('Highlight Headroom', 'SUBTRACT', 1., peak, clamp=True)
    lift = product('Lift', headroom, value('Whitening'))
    boost = math('Brighten', 'ADD', lift, 1.)
    neutral = product('Desaturate', lift, .25)
    lightened = mix('Soften Chroma', balanced, brightness, neutral)
    tint = node('ShaderNodeVectorMath', 'Tint')
    tint.operation = 'ADD'
    link(lightened, tint.inputs[0])
    offset = node('ShaderNodeVectorMath', 'Tint Offset')
    offset.operation = 'SCALE'
    link(product('Tint Amount', lift, brightness), offset.inputs['Scale'])
    link(offset.outputs[0], tint.inputs[1])
    rgb = scale('Bright Skin', tint.outputs[0], boost)
    selected = mix('Apply Selection', image, rgb, skin)
    restore = node('CompositorNodeSetAlpha', 'Original Alpha')
    restore.inputs['Type'].default_value = 'Replace Alpha'
    link(selected, restore.inputs['Image'])
    link(alpha, restore.inputs['Alpha'])
    switch = node('CompositorNodeSwitch', 'Retouch')
    link(image, switch.inputs['Off'])
    link(restore.outputs[0], switch.inputs['On'])
    link(switch.outputs[0], output.inputs['Image'])

    # Arrange the private graph by topological depth for inspection.
    depths, counts = {}, Counter()
    for item in (*[n for n in tree.nodes if n != output], output):
        depth = 1 + max((depths.get(l.from_node, -1) for s in item.inputs for l in s.links), default=-1)
        depths[item] = depth
        item.location = (depth * 205, -counts[depth] * 370)
        counts[depth] += 1


def empty_mask_switch(node):
    """Find the stock bypass only where a zero detection guarantees identity."""
    from . import native_preview
    tree = node.node_tree
    if (not tree or not native_preview.private(node) or not tree.is_editable or tree.animation_data
            or node.id_data.animation_data or node.mask_edits or node.selection not in {'AUTO', 'FACE'}
            or node.outputs['Skin Mask'].is_linked or node.inputs['Mask'].is_linked):
        return None
    nodes = tree.nodes
    required = {
        'Retouch': 'CompositorNodeSwitch', 'Source': 'NodeGroupInput', 'Output': 'NodeGroupOutput',
        'Skin Selection': 'ShaderNodeMath', 'Skin Mask': 'ShaderNodeMath',
        'Apply Selection': 'ShaderNodeMix', 'Original Alpha': 'CompositorNodeSetAlpha',
        'Skin HSV': 'CompositorNodeSeparateColor', 'Detected Skin': 'CompositorNodeSeparateColor',
        'Mask Position': 'CompositorNodeTranslate', CACHE_NODE: 'CompositorNodeImage',
    }
    for name, kind in required.items():
        n = nodes.get(name)
        if not n or n.bl_idname != kind or n.mute:
            return None
    switch = nodes['Retouch']
    mix = nodes['Apply Selection']
    alpha = nodes['Original Alpha']
    if (not nodes['Output'].is_active_output or switch.inputs['Switch'].is_linked
            or nodes['Detected Skin'].mode != 'RGB'
            or mix.data_type != 'RGBA' or mix.blend_type != 'MIX'
            or mix.clamp_result or alpha.inputs['Type'].is_linked
            or alpha.inputs['Type'].default_value != 'Replace Alpha'
            or nodes['Skin Selection'].operation != 'MULTIPLY' or nodes['Skin Mask'].operation != 'MULTIPLY'):
        return None
    source = nodes['Source'].outputs['Image']
    for output, socket in (
            (source, switch.inputs['Off']), (alpha.outputs[0], switch.inputs['On']),
            (switch.outputs[0], nodes['Output'].inputs['Image']),
            (source, nodes['Skin HSV'].inputs['Image']),
            (nodes['Skin HSV'].outputs['Alpha'], alpha.inputs['Alpha']),
            (nodes['Mask Position'].outputs['Image'], nodes['Detected Skin'].inputs['Image']),
            (nodes['Skin Selection'].outputs[0], nodes['Skin Mask'].inputs[0]),
            (nodes['Skin Mask'].outputs[0], next(s for s in mix.inputs if s.enabled and s.name == 'Factor')),
            (source, next(s for s in mix.inputs if s.enabled and s.name == 'A')),
            (next(s for s in mix.outputs if s.enabled), alpha.inputs['Image'])):
        if (len(socket.links) != 1 or socket.links[0].from_socket != output
                or socket.links[0].is_muted or not socket.links[0].is_valid):
            return None
    return switch.inputs['Switch']


def _render_path(nodes, zeroes, operations):
    """Only fold constants on the known, unmodified compositor paths."""
    for name in zeroes:
        value = nodes.get(name)
        if (not value or value.bl_idname != 'ShaderNodeValue' or value.mute
                or value.outputs[0].default_value != 0):
            return False
    for name, operation, sources in operations:
        item = nodes.get(name)
        if not item or item.mute:
            return False
        if operation == 'MIX':
            if (item.bl_idname != 'ShaderNodeMix' or item.data_type != 'RGBA'
                    or item.blend_type != 'MIX' or item.clamp_result):
                return False
        else:
            vector = operation == 'SCALE' or name == 'Tint'
            kind = 'ShaderNodeVectorMath' if vector else 'ShaderNodeMath'
            if item.bl_idname != kind or item.operation != operation:
                return False
        inputs = [s for s in item.inputs if s.enabled]
        if len(inputs) < len(sources):
            return False
        for socket, expected in zip(inputs, sources):
            if isinstance(expected, str):
                links = socket.links
                if (len(links) != 1 or not links[0].is_valid or links[0].is_muted
                        or not links[0].from_socket.enabled or links[0].from_node.name != expected):
                    return False
            elif socket.is_linked or (expected is not None and socket.default_value != expected):
                return False
    return True


def _skip_tone(node):
    # With no spot, eye or tone correction the three uses of the broad
    # reference all have zero weight. Smoothing and fine lines still need
    # the Fine and Detail neighborhoods at their original resolutions.
    if node.blemishes or node.dark_circles or node.even_tone:
        return False
    switch = empty_mask_switch(node)
    if switch is None or not switch.default_value:
        return False
    return _render_path(node.node_tree.nodes, ('Blemishes', 'Dark Circles', 'Even Tone'), (
            ('Spot Repair', 'MULTIPLY', ('Spots', 'Blemishes')),
            ('Luminance Repair', 'MAXIMUM', ('Contour Guard', 'Spot Repair')),
            ('Recover Spots', 'MULTIPLY', ('Limit Bias', 'Spot Repair')),
            ('Combined Repair', 'ADD', ('Luminance Repair', 'Recover Spots')),
            ('Under-eye Strength', 'MULTIPLY', ('Eye Coverage', 'Dark Circles')),
            ('Under-eye Lift', 'MULTIPLY', ('Under-eye Strength', 'Limit Lift')),
            ('Eye Gain', 'ADD', ('Under-eye Lift', 1.)),
            ('Selective Color Repair', 'MAXIMUM', ('Spot Repair', 'Under-eye Strength')),
            ('Color Strength', 'MAXIMUM', ('Tone Repair', 'Selective Color Repair')),
            ('Restore Texture', 'SCALE', ('Source', 'Light Gain')),
            ('Matched Skin Tone', 'SCALE', ('Tone Average', 'Match Luminance')),
            ('Balance Color', 'MIX', ('Color Strength', 'Restore Texture', 'Matched Skin Tone'))))


def prepare_render(node, stack):
    """Bypass zero-weight branches during an isolated export."""
    from . import native_preview
    tree = node.node_tree
    if (node.whitening or not tree or not native_preview.private(node) or not tree.is_editable
            or tree.animation_data or node.id_data.animation_data):
        return
    nodes = tree.nodes
    if not _render_path(nodes, ('No Detection', 'Color Repair', 'Whitening'), (
            ('Whitening Correction', 'MULTIPLY', ('Color Deviation', 'Color Repair')),
            ('Tone Repair', 'MAXIMUM', ('Even Tone', 'Whitening Correction')),
            ('Lift', 'MULTIPLY', ('Highlight Headroom', 'Whitening')),
            ('Brighten', 'ADD', ('Lift', 1.)),
            ('Desaturate', 'MULTIPLY', ('Lift', .25)),
            ('Soften Chroma', 'MIX', ('Desaturate', 'Balance Color', 'Balanced Light')),
            ('Tint Amount', 'MULTIPLY', ('Lift', 'Balanced Light')),
            ('Tint Offset', 'SCALE', (None, 'Tint Amount')),
            ('Tint', 'ADD', ('Soften Chroma', 'Tint Offset')),
            ('Bright Skin', 'SCALE', ('Tint', 'Brighten')),
            ('Apply Selection', 'MIX', ('Skin Mask', 'Source', 'Bright Skin')))):
        return
    zero = nodes['No Detection'].outputs[0]
    balanced = next(s for s in nodes['Soften Chroma'].inputs if s.enabled and s.name == 'A').links[0].from_socket
    selected = next(s for s in nodes['Apply Selection'].inputs if s.enabled and s.name == 'B')
    changes = [(nodes['Tone Repair'].inputs[1], zero), (selected, balanced)]
    if _skip_tone(node):
        # Keep the color mix and its implicit vector-to-RGBA conversion.
        # Feed the same color on both sides at factor zero. No consumer
        # now needs the third full-frame blur or its sample-weight graph.
        mix = {s.name: s for s in nodes['Balance Color'].inputs if s.enabled}
        changes.extend(((nodes['Luminance Repair'].inputs[1], zero),
                        (nodes['Combined Repair'].inputs[1], zero),
                        (nodes['Eye Gain'].inputs[0], zero),
                        (mix['Factor'], zero), (mix['B'], mix['A'].links[0].from_socket)))
    # Register each restoration before replacing its edge, including on failure.
    for target, source in changes:
        stack.callback(tree.links.new, target.links[0].from_socket, target)
        tree.links.new(source, target)


def configure_image(image, path):
    import OpenImageIO as oiio
    if image.colorspace_settings.name != 'Non-Color':
        image.colorspace_settings.name = 'Non-Color'
    buf = oiio.ImageBuf(str(path))
    spec = buf.spec()
    image['retouch_people'] = spec.get_string_attribute('retouch:people', '[]')
    image['retouch_faces'] = spec.get_int_attribute('retouch:faces', 0)
    image['retouch_skin'] = spec.get_int_attribute('retouch:skin', 0)
    image['retouch_scale'] = spec.get_float_attribute('retouch:scale', .30)


def edited_image(node):
    edited = node.node_tree.nodes.get(EDIT_NODE)
    return edited.image if edited else None


def set_edits(node, text):
    """Commit a complete edit session. Never mutate the shared detector image."""
    cache = node.node_tree.nodes.get(CACHE_NODE)
    original = cache.image if cache else None
    edited = retouch_maps.preview(original, text)
    bind_preview(node, original, edited)
    node.mask_edits = text


def bind_preview(node, image, edited):
    previous = edited_image(node)
    apply_result(node, image, edited)
    if (previous and previous != edited and previous.get('photo_editor_decode_cache')
            and not previous.library and not previous.users):
        preview_guard.discard(previous)


def apply_result(node, image, edited=None):
    """Use one packed mask for both area modes. No result means no correction."""
    tree = node.node_tree
    nodes = tree.nodes
    if CACHE_NODE not in nodes:  # An unedited, color-only beta.1 graph.
        return
    cache = nodes[CACHE_NODE]
    if cache.image != image:
        cache.image = image
    custom = nodes.get(EDIT_NODE)
    if edited and not custom:
        custom = nodes.new('CompositorNodeImage')
        custom.name = custom.label = EDIT_NODE
        custom.location = cache.location.x - 225, cache.location.y
    if custom and custom.image != edited:
        custom.image = edited
    feed = (custom if edited else cache).outputs['Image']
    inlet = nodes['Mask Position'].inputs['Image']
    if not inlet.links or inlet.links[0].from_socket != feed:
        tree.links.new(feed, inlet)
    auto = node.selection != 'COLOR'
    scale = .30
    zero = nodes['No Detection'].outputs[0]
    source = zero if auto else nodes['Skin Color'].outputs[0]
    eye = zero
    if auto and image:
        channels = nodes['Detected Skin'].outputs
        source = channels['Red' if node.selection == 'FACE' else 'Green']
        eye = channels['Blue']
        scale = image.get('retouch_scale', .30)
    for name, output in (('Skin Selection', source), ('Eye Coverage', eye)):
        target = nodes[name].inputs[0]
        if not target.links or target.links[0].from_socket != output:
            tree.links.new(output, target)
    for name, fraction in _SCALES.items():
        nodes[name + ' Scale'].inputs['Float Value'].default_value = scale * fraction


def sync(node, _context=None):
    preview_guard.invalidate_detail()
    if not node.node_tree:
        return
    nodes = node.node_tree.nodes
    if CACHE_NODE not in nodes:
        # Keep the beta.1 graph until the first edit. Reuse its interface so
        # animation, external links and the manual Mask stay with this instance.
        nodes.clear()
        _build(node.node_tree)
        apply_result(node, None)
    smooth = node.smoothing * .0085
    white = node.whitening * .01
    eye = node.dark_circles * .0085
    for name, strength in (
            ('Smoothing', smooth), ('Texture Reduction', smooth * (1 - node.texture * .01)),
            ('Blemishes', node.blemishes * .0095), ('Wrinkles', node.wrinkles * .008),
            ('Even Tone', node.even_tone * .009), ('Color Repair', white * .53),
            ('Dark Circles', eye + (1 - eye) * white * .45), ('Whitening', white * .55)):
        nodes[name].outputs[0].default_value = strength
    tint = _TINTS[node.tint]
    y = sum(a*b for a, b in zip(tint, (.2126, .7152, .0722)))
    nodes['Tint Offset'].inputs[0].default_value = tuple((v-y) / .55 for v in tint)
    nodes['Retouch'].inputs['Switch'].default_value = enabled(node)


def enabled(node):
    return any(getattr(node, key) > 0 for key in _STRENGTHS
               if key != 'dark_circles' or node.selection != 'COLOR')


def detection_summary(node, image):
    """Report a completed analysis even when the selected area is empty."""
    if not image.get('retouch_skin'):
        return 'No skin detected'
    count = image.get('retouch_faces', 0)
    if not count:
        return 'Skin only · No face detected' if node.selection == 'AUTO' else 'No face detected'
    return f"{count} face{'s' if count != 1 else ''} detected"


def select_area(node, context):
    sync(node, context)
    if node.node_tree:
        apply_result(node, node.node_tree.nodes[CACHE_NODE].image, edited_image(node))


def reset(node, _context=None):
    if node.mask_edits:
        set_edits(node, '')
    for key in CONTROLS:
        node.property_unset(key)
    node.selection = 'AUTO'


class BR_OT_natural_retouch(bpy.types.Operator):
    bl_idname = 'blender_raw.natural_retouch'
    bl_label = 'Natural Retouch'
    bl_description = 'Apply a gentle starting point to the selected skin area and retain fine skin texture'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        node = getattr(context, 'retouch_node', None)
        if not node or node.bl_idname != TYPE:
            return {'CANCELLED'}
        node.smoothing, node.texture = 8., 98.
        node.blemishes, node.wrinkles = 10., 4.
        node.even_tone, node.whitening = 8., 0.
        node.dark_circles = 10. if node.selection != 'COLOR' else 0.
        node.tint = 'NATURAL'
        return {'FINISHED'}


class BR_NODE_retouch(bpy.types.CompositorNodeCustomGroup):
    bl_idname = TYPE
    bl_label = 'Retouch'
    bl_icon = 'IMAGE_DATA'
    bl_width_default = 270

    # Old saved nodes without this property continue in Color Range. init()
    # explicitly selects Face & Body for every newly added node.
    selection: EnumProperty(name='Selection', items=(
        ('AUTO', 'Face & Body', 'Automatically identify exposed skin and protect facial features'),
        ('FACE', 'Face Only', 'Only use skin inside confirmed face outlines'),
        ('COLOR', 'Color Range', 'Select warm hues without running person detection')),
        default='COLOR', update=select_area)
    mask_edits: StringProperty(options={'HIDDEN'})
    status: StringProperty(options={'SKIP_SAVE', 'HIDDEN'})
    smoothing: FloatProperty(name='Skin Smoothing', subtype='PERCENTAGE', min=0, max=100, update=sync,
                             description='Reduce uneven mid-scale shading while protecting contours')
    texture: FloatProperty(name='Keep Texture', subtype='PERCENTAGE', min=0, max=100, default=85., update=sync,
                           description='Retain original pore-scale luminance detail during smoothing')
    blemishes: FloatProperty(name='Blemishes', subtype='PERCENTAGE', min=0, max=100, update=sync,
                             description='Correct local color and contrast outliers using surrounding skin')
    wrinkles: FloatProperty(name='Fine Lines', subtype='PERCENTAGE', min=0, max=100, update=sync,
                            description='Soften narrow shadow lines without lifting the whole face')
    even_tone: FloatProperty(name='Even Skin Tone', subtype='PERCENTAGE', min=0, max=100, update=sync,
                             description='Reduce skin color variation at constant luminance')
    dark_circles: FloatProperty(name='Dark Circles', subtype='PERCENTAGE', min=0, max=100, update=sync,
                               description='Restore under-eye color and soften shadows using nearby skin')
    whitening: FloatProperty(name='Whitening', subtype='PERCENTAGE', min=0, max=100, update=sync,
                             description='Balance uneven color and under-eye shadows and brighten midtones')
    tint: EnumProperty(name='Whitening Tint', items=(
        ('NATURAL', 'Natural', 'Keep the original color balance'),
        ('ROSE', 'Rosy', 'Subtle rosy pink'),
        ('COOL', 'Cool', 'Subtle cool porcelain'),
        ('WARM', 'Warm', 'Subtle warm gold')), update=sync)

    @classmethod
    def poll(cls, tree):
        return tree.bl_idname == 'CompositorNodeTree'

    def init(self, _context):
        self.node_tree = make_tree()
        self.selection = 'AUTO'

    def copy(self, source):
        from . import adjustments
        if not adjustments.borrowing_groups() and not self.id_data.is_runtime_data and source.node_tree:
            self.node_tree = source.node_tree.copy()

    def draw_buttons(self, _context, layout):
        layout.prop(self, 'selection')
        layout.context_pointer_set('retouch_node', self)
        if self.selection != 'COLOR':
            from . import film_preview
            row = layout.row(align=True)
            row.use_property_split = False
            button = row.row(align=True)
            cache = self.node_tree.nodes.get(CACHE_NODE) if self.node_tree else None
            button.enabled = bool(cache and (cache.image or film_preview.can_request_mask(self)) and not self.mute)
            button.operator_context = 'INVOKE_DEFAULT'
            op = button.operator('blender_raw.edit_skin_mask', text='Edit Skin Mask', icon='BRUSH_DATA',
                                 depress=bool(self.mask_edits))
            op.tree_name, op.node_name = self.id_data.name, self.name
            if self.mask_edits:
                row.operator('blender_raw.reset_skin_mask', text='', icon='LOOP_BACK')
        layout.operator(BR_OT_natural_retouch.bl_idname)
        layout.separator()
        for key in ('smoothing', 'texture', 'blemishes', 'wrinkles'):
            layout.prop(self, key, slider=True)
        layout.separator()
        layout.prop(self, 'even_tone', slider=True)
        if self.selection != 'COLOR':
            layout.prop(self, 'dark_circles', slider=True)
        layout.prop(self, 'whitening', slider=True)
        layout.prop(self, 'tint')

    draw_buttons_ext = draw_buttons


def register():
    from . import retouch_editor
    retouch_editor.register()
    bpy.utils.register_class(BR_OT_natural_retouch)
    bpy.utils.register_class(BR_NODE_retouch)


def unregister():
    from . import retouch_editor
    retouch_editor.unregister()
    bpy.utils.unregister_class(BR_NODE_retouch)
    bpy.utils.unregister_class(BR_OT_natural_retouch)
