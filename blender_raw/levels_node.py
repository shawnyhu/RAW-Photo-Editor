# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent shared RGB levels in Blender's native compositor effect stack."""
import math

import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty

from . import levels_math, preview_guard


TYPE = 'BlenderRawAutoLevel'
GRAPH_VERSION = 2
VERSION_TAG = 'photo_levels_graph_version'
_applying = False
_migrating = False


def upgrade_tree(tree):
    """Bound automatic endpoints without rebuilding a saved private graph.

    Negative grain/gamut values must not lift visible black, and super-white
    values must not pull visible white down. Manual values stay unrestricted.
    """
    if (not tree or not tree.is_editable or tree.bl_idname != 'CompositorNodeTree'
            or tree.get(VERSION_TAG, 1) >= GRAPH_VERSION):
        return False
    sources = (
        ('Input Minimum', 'Minimum', 'Auto Black Bound', 'MAXIMUM', 0.0),
        ('Input Maximum', 'Maximum', 'Auto White Bound', 'MINIMUM', 1.0),
    )
    # Leave unrelated or user-replaced graphs untouched. Known beta.7 graphs
    # have these two reduction outputs; all their consumers must see the fix.
    if any(not tree.nodes.get(name) or tree.nodes[name].bl_idname != 'CompositorNodeLevels'
           or socket not in tree.nodes[name].outputs
           or (tree.nodes.get(bound) and tree.nodes[bound].bl_idname != 'ShaderNodeMath')
           for name, socket, bound, *_ in sources):
        return False
    for name, socket_name, bound_name, operation, limit in sources:
        source = tree.nodes[name].outputs[socket_name]
        bound = tree.nodes.get(bound_name)
        if bound is None:
            bound = tree.nodes.new('ShaderNodeMath')
            bound.name = bound.label = bound_name
            bound.location = (tree.nodes[name].location.x + 170.0, tree.nodes[name].location.y)
        # Snapshot destinations before adding the new input link, which would
        # otherwise be redirected back to the bound itself on a partial retry.
        destinations = [link.to_socket for link in source.links if link.to_node != bound]
        bound.operation, bound.use_clamp = operation, True
        bound.inputs[1].default_value = limit
        tree.links.new(source, bound.inputs[0])
        for destination in destinations:
            tree.links.new(bound.outputs[0], destination)
    tree[VERSION_TAG] = GRAPH_VERSION
    return True


@persistent
def migrate_graphs(*_args):
    """Upgrade loaded/imported/undone beta.7 nodes before UI or worker renders."""
    global _migrating
    if _migrating or not hasattr(bpy.data, 'node_groups'):
        return None
    _migrating = True
    try:
        seen = set()
        for owner in bpy.data.node_groups:
            if owner.bl_idname != 'CompositorNodeTree':
                continue
            for node in owner.nodes:
                if node.bl_idname != TYPE or not node.node_tree or node.node_tree in seen:
                    continue
                seen.add(node.node_tree)
                upgrade_tree(node.node_tree)
    finally:
        _migrating = False
    return None


def make_tree():
    tree = bpy.data.node_groups.new('.Photo Auto Level', 'CompositorNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        tree.interface.new_socket(name='Image', in_out=direction, socket_type='NodeSocketColor')

    def node(kind, name, x, y):
        value = tree.nodes.new(kind)
        value.name, value.label, value.location = name, name, (x, y)
        return value

    link = tree.links.new

    def math_node(name, operation, a, b=0.0, *, clamp=False, x=500, y=0):
        item = node('ShaderNodeMath', name, x, y)
        item.operation, item.use_clamp = operation, clamp
        for socket, value in zip(item.inputs, (a, b)):
            if isinstance(value, (int, float)):
                socket.default_value = value
            else:
                link(value, socket)
        return item.outputs[0]

    def value(name, default, x, y):
        item = node('ShaderNodeValue', name, x, y)
        item.outputs[0].default_value = default
        return item.outputs[0]

    def mix(name, a, b, factor, data_type='FLOAT', *, x=900, y=0):
        item = node('ShaderNodeMix', name, x, y)
        item.data_type = data_type
        item.clamp_result = False
        for name, source in (('Factor', factor), ('A', a), ('B', b)):
            socket = next(s for s in item.inputs if s.name == name and s.enabled)
            if isinstance(source, (int, float)):
                socket.default_value = source
            else:
                link(source, socket)
        return next(s for s in item.outputs if s.enabled)

    def statistics(name, image, x, y):
        item = node('CompositorNodeLevels', name, x, y)
        item.inputs['Channel'].default_value = 'Red'
        link(image, item.inputs['Image'])
        return item.outputs

    source = node('NodeGroupInput', 'Source', 0, 200)
    output = node('NodeGroupOutput', 'Output', 1900, 200)
    separate = node('CompositorNodeSeparateColor', 'Premultiplied RGBA', 180, 200)
    combine = node('CompositorNodeCombineColor', 'Levels RGBA', 1500, 200)
    link(source.outputs['Image'], separate.inputs['Image'])
    alpha = separate.outputs['Alpha']
    link(alpha, combine.inputs['Alpha'])
    straight = [math_node(channel + ' Straight', 'DIVIDE', separate.outputs[channel], alpha,
                          x=360, y=200-index*180)
                for index, channel in enumerate(('Red', 'Green', 'Blue'))]
    visible = math_node('Visible Pixels', 'GREATER_THAN', alpha, levels_math.ALPHA_EPSILON,
                        x=360, y=-400)
    statistics_alpha = mix('Measurement Alpha', 1.0, alpha, visible, x=360, y=-650)
    measured = []
    for index, channel in enumerate(('Red', 'Green', 'Blue')):
        masked = math_node(channel + ' Visible RGB', 'MULTIPLY', separate.outputs[channel], visible,
                           x=360, y=-850-index*180)
        measured.append(math_node(channel + ' Measured RGB', 'DIVIDE', masked, statistics_alpha,
                                  x=500, y=-850-index*180))
    pixel_min = math_node('Minimum RG', 'MINIMUM', measured[0], measured[1], y=500)
    pixel_min = math_node('Minimum RGB', 'MINIMUM', pixel_min, measured[2], x=640, y=500)
    pixel_max = math_node('Maximum RG', 'MAXIMUM', measured[0], measured[1], y=700)
    pixel_max = math_node('Maximum RGB', 'MAXIMUM', pixel_max, measured[2], x=640, y=700)
    # Both endpoints are clamped to [0, 1] by upgrade_tree. Invisible
    # samples can therefore contribute 1 to min and 0 to max without
    # affecting either endpoint. All invisible gives a nonpositive span,
    # so the constant bypass still preserves the entire input. These
    # bounds are exact in half precision and need no preliminary reductions.
    minimum = mix('Mask Minimum', 1., pixel_min, visible, x=800, y=500)
    maximum = mix('Mask Maximum', 0., pixel_max, visible, x=800, y=700)
    auto_black = statistics('Input Minimum', minimum, 1000, 500)['Minimum']
    auto_white = statistics('Input Maximum', maximum, 1000, 700)['Maximum']
    auto_range = math_node('Automatic Range', 'SUBTRACT', auto_white, auto_black, x=1170, y=700)
    valid = math_node('Nonconstant Input', 'GREATER_THAN', auto_range, 0.0, x=1310, y=700)
    automatic = value('Automatic', 1.0, 650, -650)
    manual_black = value('Manual Black', 0.0, 650, -850)
    manual_white = value('Manual White', 1.0, 650, -1050)
    black = mix('Effective Black', manual_black, auto_black, automatic, x=1000, y=-600)
    white = mix('Effective White', manual_white, auto_white, automatic, x=1000, y=-800)
    span = math_node('Effective Range', 'SUBTRACT', white, black, x=1170, y=-600)
    for index, channel in enumerate(('Red', 'Green', 'Blue')):
        y = 120 - index * 200
        shifted = math_node(channel + ' Black', 'SUBTRACT', straight[index], black, x=1050, y=y)
        mapped = math_node(channel + ' Range', 'DIVIDE', shifted, span, clamp=True, x=1200, y=y)
        premultiplied = math_node(channel + ' Premultiply', 'MULTIPLY', mapped, alpha, x=1350, y=y)
        link(premultiplied, combine.inputs[channel])
    # A constant or completely transparent input has no range to stretch.
    # Preserve it exactly in Auto; the explicit manual map remains available.
    apply_range = mix('Apply Valid Range', 1.0, valid, automatic, x=1450, y=900)
    result = mix('Automatic Constant Bypass', source.outputs['Image'], combine.outputs['Image'],
                 apply_range, 'RGBA', x=1700, y=200)
    link(result, output.inputs['Image'])
    upgrade_tree(tree)
    return tree


def handles(node):
    """Manual points, independent of whether Auto is presently enabled."""
    black, white = node.black_point, node.white_point
    if not node.is_property_set('manual_curve'):
        return levels_math.even_points(black, white)
    stored = tuple(node.manual_curve)
    if (black, white) == (stored[0], stored[-1]):
        return stored
    # Legacy scripts and F-curves only know the two endpoint properties.
    # Keep the inner handles in the same relative positions without repeatedly
    # quantizing them when a script animates one endpoint.
    scale = (white - black) / (stored[-1] - stored[0])
    inner = tuple(black + (value - stored[0]) * scale for value in stored[1:-1])
    try:
        return levels_math.validate_handles((black, *inner, white))
    except ValueError:
        # Old two-point ranges can be narrower than five distinct float32s.
        return levels_math.even_points(black, white)


def _build_manual_branch(tree):
    """Sum four clamped linear ramps, each contributing one quarter of RGB.

    Build this branch only on the first nonlinear edit. It shares the original
    unpremultiply stage and needs no histogram, sampled curve or texture LUT.
    """
    def node(kind, name, x, y):
        item = tree.nodes.new(kind)
        item.name = item.label = name
        item.location = (x, y)
        return item

    link = tree.links.new
    straight = node('ShaderNodeCombineXYZ', 'Manual Straight RGB', 720, -1550)
    for i, channel in enumerate(('Red', 'Green', 'Blue')):
        link(tree.nodes[channel + ' Straight'].outputs[0], straight.inputs[i])

    total = None
    for i in range(4):
        ramp = node('ShaderNodeMapRange', 'Level Segment ' + str(i+1), 950, -1400 - 330*i)
        ramp.data_type = 'FLOAT_VECTOR'
        ramp.clamp = True
        link(straight.outputs[0], ramp.inputs['Vector'])
        ramp.inputs['To Max'].default_value = (.25,) * 3
        if total is None:
            total = ramp.outputs['Vector']
        else:
            add = node('ShaderNodeVectorMath', 'Level Sum ' + str(i+1), 1070 + 175*i, -1500 - 160*i)
            add.operation = 'ADD'
            link(total, add.inputs[0])
            link(ramp.outputs['Vector'], add.inputs[1])
            total = add.outputs['Vector']
    result = node('CompositorNodeSetAlpha', 'Manual Curve RGBA', 1800, -1550)
    result.inputs['Type'].default_value = 'Apply Mask'
    link(total, result.inputs['Image'])
    link(tree.nodes['Premultiplied RGBA'].outputs['Alpha'], result.inputs['Alpha'])


def _animated_endpoints(node):
    """Inspect only this node's owner and its assigned animation slots."""
    animation = node.id_data.animation_data
    if not animation:
        return False
    paths = {node.path_from_id(p) for p in ('black_point', 'white_point')}
    if any(f.data_path in paths for f in animation.drivers):
        return True
    sources = [animation]
    strips = [s for track in animation.nla_tracks for s in track.strips]
    while strips:
        strip = strips.pop()
        sources.append(strip)
        strips.extend(strip.strips)
    return any(f.data_path in paths
               for source in sources if source.action and source.action_slot
               for layer in source.action.layers for strip in layer.strips
               if (bag := strip.channelbag(source.action_slot))
               for f in bag.fcurves)


def _drive_endpoints(node):
    """Use native drivers: animation evaluation does not call RNA update callbacks.

    Keep driver targets on the same owner as their sockets. Blender remaps
    self-references when duplicating a group or transferring adjustments.
    """
    tree = node.node_tree
    for name, prop in (('Animated Black', 'black_point'), ('Animated White', 'white_point')):
        interface = tree.interface.new_socket(name=name, in_out='INPUT', socket_type='NodeSocketFloat')
        interface.hide_value = True
        interface.hide_in_modifier = True
        socket = node.inputs[name]
        socket.hide = True
        driver = socket.driver_add('default_value').driver
        driver.type = 'AVERAGE'
        variable = driver.variables.new()
        variable.type = 'SINGLE_PROP'
        target = variable.targets[0]
        target.id_type = 'NODETREE'
        target.id = node.id_data
        target.data_path = node.path_from_id(prop)

    source = tree.nodes['Source'].outputs
    previous = source['Animated Black']
    for i in range(1, 5):
        upper = source['Animated White']
        if i < 4:
            mix = tree.nodes.new('ShaderNodeMix')
            mix.name = mix.label = 'Animated Handle ' + str(i)
            mix.location = (450, -1550 - 260*i)
            mix.data_type = 'FLOAT'
            tree.links.new(source['Animated Black'], mix.inputs['A'])
            tree.links.new(upper, mix.inputs['B'])
            upper = mix.outputs['Result']
        ramp = tree.nodes['Level Segment ' + str(i)]
        tree.links.new(previous, ramp.inputs['From Min'])
        tree.links.new(upper, ramp.inputs['From Max'])
        previous = upper


def _manual_branch(node, curve):
    tree = node.node_tree
    if 'Manual Curve RGBA' not in tree.nodes:
        _build_manual_branch(tree)
    if 'Animated Black' not in node.inputs and _animated_endpoints(node):
        _drive_endpoints(node)
    if 'Animated Black' in node.inputs:
        stored = node.manual_curve
        for i in range(1, 4):
            factor = (stored[i] - stored[0]) / (stored[-1] - stored[0])
            tree.nodes['Animated Handle ' + str(i)].inputs['Factor'].default_value = factor
        return tree.nodes['Manual Curve RGBA'].outputs['Image']
    # Only write the intervals affected by this edit.
    for i, (low, high) in enumerate(zip(curve, curve[1:]), start=1):
        ramp = tree.nodes['Level Segment ' + str(i)]
        for key, value in (('From Min', low), ('From Max', high)):
            socket = ramp.inputs[key]
            if socket.default_value[0] != value:
                socket.default_value = (value,) * 3
    return tree.nodes['Manual Curve RGBA'].outputs['Image']


def sync(node):
    preview_guard.invalidate_detail()
    tree = node.node_tree
    if not tree:
        return
    upgrade_tree(tree)
    black, white = levels_math.points(node.black_point, node.white_point)
    for key, value in (('Manual Black', black), ('Manual White', white), ('Automatic', float(node.auto_level))):
        socket = tree.nodes[key].outputs[0]
        if socket.default_value != value:
            socket.default_value = value
    # Keep the original linear and automatic render path bit-for-bit. Switching
    # the output link also prunes every statistics reduction on nonlinear edits.
    curve = None if node.auto_level else handles(node)
    if curve and curve != levels_math.even_points(black, white):
        source = _manual_branch(node, curve)
    elif 'Manual Curve RGBA' in tree.nodes:
        source = next(s for s in tree.nodes['Automatic Constant Bypass'].outputs if s.enabled)
    else:
        return
    output = tree.nodes['Output'].inputs['Image']
    if not output.is_linked or output.links[0].from_socket != source:
        tree.links.new(source, output)


def edited(node, _context):
    if not _applying:
        sync(node)


def points_edited(node, _context):
    if not _applying:
        if node.auto_level:
            node.auto_level = False
        else:
            sync(node)


def _black(node, value, _stored_value, _is_set):
    if _applying:
        return value
    if not math.isfinite(value):
        return node.black_point
    return min(value, float(np.nextafter(np.float32(node.white_point), np.float32(-np.inf))))


def _white(node, value, _stored_value, _is_set):
    if _applying:
        return value
    if not math.isfinite(value):
        return node.white_point
    return max(value, float(np.nextafter(np.float32(node.black_point), np.float32(np.inf))))


def apply_points(node, black, white):
    """The historical two-endpoint API always applies a linear range."""
    apply_handles(node, levels_math.even_points(black, white))


def apply_handles(node, values):
    """Validate all five inputs first, then commit one manual node update."""
    global _applying
    curve = levels_math.validate_handles(values)
    black, white = curve[0], curve[-1]
    was_applying = _applying
    _applying = True
    try:
        node.black_point, node.white_point = black, white
        if curve == levels_math.even_points(black, white):
            node.property_unset('manual_curve')
        else:
            node.manual_curve = curve
        node.auto_level = False
    finally:
        _applying = was_applying
    sync(node)


def reset(node, _context=None):
    apply_points(node, 0.0, 1.0)
    node.auto_level = True


def _scope_image(scene, node, output, *, allow_unloaded=False):
    """Resolve a direct linear input. Only the crop identity check may
    inspect an unloaded file. Histogram sampling needs resident pixels.
    """
    from . import compositor, film_bake, film_node
    # An Image node's Alpha output, for instance, requires conversion to gray.
    if not output or output.name != 'Image' or bpy.data.colorspace.working_space != 'Linear Rec.709':
        return None
    source = output.node
    if source.bl_idname == compositor.DEVELOPER_TYPE:
        # Share the film path's checks for an untouched linear Reader image.
        # Nonzero exposure still goes through the actual Blender operation.
        direct = film_bake.direct_raw_image(scene, node)
        if direct and direct[1] == 0. and direct[0].is_float and all(direct[0].size):
            return direct[0]
        return None
    if source.bl_idname in film_node.FILM_TYPES and source.node_tree:
        # The completed scan only restores its canvas position. No need to
        # re-render every upstream card to collect a position-independent scope.
        tree = source.node_tree
        end = film_bake.group_output(tree)
        offset = tree.nodes.get('Film Position')
        cache = tree.nodes.get('Film Result')
        if (not end or not offset or not cache or tree.animation_data
                or offset.bl_idname != 'CompositorNodeTranslate' or cache.bl_idname != 'CompositorNodeImage'
                or offset.mute or cache.mute or 'Image' not in end.inputs
                or not any(link.from_socket == offset.outputs['Image']
                           for link in film_bake.active_input_links(end.inputs['Image']))
                or not any(link.from_socket == cache.outputs['Image']
                           for link in film_bake.active_input_links(offset.inputs['Image']))):
            return None
        source = cache
    image = source.image if source.bl_idname == 'CompositorNodeImage' else None
    unloaded = allow_unloaded and image and image.source == 'FILE' and not image.has_data
    if (image and image.source in {'FILE', 'GENERATED'} and image.type == 'IMAGE'
            and (unloaded or image.is_float) and image.alpha_mode == 'PREMUL' and not image.use_multiview
            and image.colorspace_settings.name == 'Linear Rec.709' and (unloaded or all(image.size))):
        return image
    return None


def capture(scene, node):
    """Measure the whole current preview input, before this card is applied."""
    from contextlib import closing
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from . import film_bake, scene_pipeline

    if preview_guard.busy():
        raise ValueError('Waiting for the input preview')
    effect, parents = scene_pipeline.instance_for_node(scene, node, 'PREVIEW')
    if not effect:
        raise ValueError('Enable this card for preview to measure its input')
    _, output, _ = scene_pipeline.source_socket(scene, node.inputs['Image'], effect=effect,
                                               parents=parents, mode='PREVIEW', require_type='RGBA')
    image = _scope_image(scene, node, output)
    if image:
        from . import film_scope
        measured = film_scope.lookup(image)
        if measured is not None:
            return measured
        width, height = image.size
        rgba = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(rgba)
        return levels_math.analyze(rgba.reshape(height, width, 4))

    # The temporary File Output is already premultiplied in the working
    # space. Read it directly without creating/removing an Image datablock
    # or invalidating every other scope via the depsgraph.
    import OpenImageIO as oiio
    with TemporaryDirectory(prefix='photo-levels-') as folder:
        path = film_bake._capture(scene, effect.node_group, node, parents, Path(folder),
                                  mode='PREVIEW', colorspace=bpy.data.colorspace.working_space)
        source = oiio.ImageInput.open(str(path))
        if not source:
            raise RuntimeError('Could not open histogram input')
        with closing(source):
            rgba = source.read_image(format=oiio.FLOAT)
        if rgba is None:
            raise RuntimeError('Could not read histogram input')
        return levels_math.analyze(rgba)


class BR_NODE_auto_level(bpy.types.CompositorNodeCustomGroup):
    bl_idname = TYPE
    bl_label = 'Auto Level'
    bl_icon = 'IMAGE_DATA'
    bl_width_default = 280
    auto_level: BoolProperty(name='Auto Level', default=True, update=edited,
                             description='Fit one RGB range to the visible input of each photograph')
    black_point: FloatProperty(name='Black Point', description='Input value mapped to black in all RGB channels',
                               default=0.0, soft_min=0.0, soft_max=1.0, precision=5,
                               set_transform=_black, update=points_edited)
    white_point: FloatProperty(name='White Point', description='Input value mapped to white in all RGB channels',
                               default=1.0, soft_min=0.0, soft_max=1.0, precision=5,
                               set_transform=_white, update=points_edited)

    manual_curve: FloatVectorProperty(size=5, options={'HIDDEN'},
                                      default=(0., .25, .5, .75, 1.))

    @classmethod
    def poll(cls, tree):
        return tree.bl_idname == 'CompositorNodeTree'

    def init(self, _context):
        self.node_tree = make_tree()
        sync(self)

    def copy(self, source):
        from . import adjustments
        if not adjustments.borrowing_groups() and not self.id_data.is_runtime_data and source.node_tree:
            self.node_tree = source.node_tree.copy()

    def draw_buttons(self, context, layout):
        from . import levels_ui
        levels_ui.draw(layout, self, context)

    draw_buttons_ext = draw_buttons


def register():
    bpy.utils.register_class(BR_NODE_auto_level)
    for name in ('load_post', 'blend_import_post', 'undo_post', 'redo_post'):
        getattr(bpy.app.handlers, name).append(migrate_graphs)
    if hasattr(bpy.data, 'node_groups'):
        migrate_graphs()
    else:
        # Extension enable can run with RestrictBlend over an existing file.
        bpy.app.timers.register(migrate_graphs, first_interval=0.0)


def unregister():
    if bpy.app.timers.is_registered(migrate_graphs):
        bpy.app.timers.unregister(migrate_graphs)
    for name in ('load_post', 'blend_import_post', 'undo_post', 'redo_post'):
        handlers = getattr(bpy.app.handlers, name)
        if migrate_graphs in handlers:
            handlers.remove(migrate_graphs)
    bpy.utils.unregister_class(BR_NODE_auto_level)
