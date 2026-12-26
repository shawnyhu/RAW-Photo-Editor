"""Blender 5.3 background regression for the grouped Developer controls and saved inputs."""
from copy import copy
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import bpy

if 'bl_ext.user_default.raw_photo_editor' in bpy.context.preferences.addons:
    from bl_ext.user_default.raw_photo_editor import catalog, compositor, metering, native_effects
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from blender_raw import catalog, compositor, metering, native_effects
    catalog.register()
    compositor.register()
    native_effects.register()


class Controls:
    """Capture RNA bindings passed to the shared node/card layout."""
    def __init__(self, split=False):
        self.use_property_split = split
        self.property_split_factor = .4
        self.parent = None
        self.bindings = {}
        self.decorators = []
        self.steps_parent = []
        self.enabled = True
        self.parent_enabled = True
        self.labels = []
        self.props = []
        self.ops = []
        self.steps = []
        self.items = []

    def column(self, **_kwargs):
        # Rows share the capture lists, but a disabled parent disables every child.
        child = copy(self)
        child.parent = self
        child.parent_enabled = self.parent_enabled and self.enabled
        child.enabled = True
        return child

    row = column
    split = column

    def separator(self):
        pass

    def label(self, *, text, **_kwargs):
        self.labels.append(text)
        self.items.append(text)

    def prop(self, owner, prop, **_kwargs):
        self.props.append((owner, prop, self.parent_enabled and self.enabled))
        self.bindings[prop] = self
        self.items.append(prop)

    def prop_decorator(self, owner, prop):
        self.decorators.append((owner, prop))

    def operator(self, name, **kwargs):
        self.ops.append(name)
        op = SimpleNamespace()
        if name == 'blender_raw.step_exposure':
            self.steps.append((op, self.parent_enabled and self.enabled))
            self.steps_parent.append(self.parent)
            self.items.append(kwargs['text'])
        return op


def draw(node, effect=None):
    controls = Controls(split=bool(effect))
    node.draw_controls(controls, effect=effect)
    assert [x for x in controls.labels if x in headings] == headings
    assert [op.step for op, enabled in controls.steps] == [-1, 0, 1]
    if 'Exposure (linked)' not in controls.labels:
        owner, key = controls.decorators[0]
        assert any(prop[:2] == (owner, key) for prop in controls.props)
        assert all(parent is controls.bindings[key] for parent in controls.steps_parent)
    if effect:
        assert (node, 'as_shot', True) in controls.props
        assert (node, 'meter_mode', not node.as_shot) in controls.props
    assert any(label.startswith('Auto exposure:') for label in controls.labels) == (not node.as_shot)
    if node.as_shot:
        assert 'auto exposure off' not in controls.labels
        assert 'blender_raw.pick_meter' not in controls.ops and 'spot_radius' not in controls.items
    return controls


def step(node, delta, *, effect=None, enabled=True):
    op, active = draw(node, effect).steps[delta + 1]
    assert active == enabled and (op.tree_name, op.node_name) == (node.id_data.name, node.name)
    result = bpy.ops.blender_raw.step_exposure(**vars(op))
    assert result == ({'FINISHED'} if enabled else {'CANCELLED'})


headings = ['Camera & Look', 'White Balance', 'Auto Exposure']
mode_numbers = {'AS_SHOT': 0, 'GLOBAL': 1, 'CENTER': 2, 'HIGHLIGHTS': 3, 'SHADOWS': 4,
                'FILM_CENTER': 5, 'FILM_MEDIAN': 6, 'SPOT': 7, 'SMART': 8}
assert dict((i[0], i[3]) for i in metering.STORED_MODES) == mode_numbers
scene = bpy.context.scene
photo = catalog.library(bpy.context).photos.add()
photo.uid = photo.name = 'Developer controls'
scene[compositor.PHOTO_TAG] = photo.uid
scene[compositor.STUDIO_TAG] = True
photo.scene = scene
native_effects.create_effect(scene, compositor.READER_TYPE, photo=photo)
effect = native_effects.create_effect(scene, compositor.DEVELOPER_TYPE, photo=photo)
node = native_effects.effect_node(effect)
native_value = native_effects.input_property(effect, 'Exposure')
wrapper = effect.node_group.interface.items_tree['Exposure']
assert wrapper.hide_in_modifier and node.inputs['Exposure'].is_linked
controls = draw(node, effect)
group = controls.items.index('Auto Exposure')
manual = ['Exposure', 'value', '-1/3', '0', '+1/3', 'as_shot', 'meter_mode']
assert controls.items[group + 1:] == manual
assert (native_value, 'value', True) in controls.props
assert node.as_shot and node.meter_mode == 'SPOT'

# Both views update the native input, including fractional offsets and limits.
for direction in (-1, 1):
    for _ in range(3):
        step(node, direction, effect=effect)
    assert native_value.value == node.exposure == direction
    for _ in range(3):
        step(node, -direction)
    assert native_value.value == 0
    native_value.value = direction * 11.9
    step(node, direction)
    assert native_value.value == direction * 12
    step(node, 0, effect=effect)
    assert native_value.value == 0 and node.as_shot

node.as_shot = False
assert node.auto_exposure == node.meter_mode == 'SPOT'
controls = draw(node, effect)
assert controls.items[group + 1:group + 1 + len(manual)] == manual
assert (native_value, 'value', True) in controls.props
assert 'blender_raw.pick_meter' in controls.ops and (node, 'spot_radius', True) in controls.props
assert [x[0] for x in metering.mode_items(node, None)] == [
    'SPOT', 'SMART', 'GLOBAL', 'CENTER', 'HIGHLIGHTS', 'SHADOWS']
assert 'blender_raw.smart_exposure' in controls.ops
for mode in ('SMART', 'GLOBAL', 'CENTER', 'HIGHLIGHTS', 'SHADOWS'):
    node.meter_mode = mode
    assert node.auto_exposure == mode and not node.as_shot
    assert 'blender_raw.pick_meter' not in draw(node, effect).ops
    meter = node.node_tree.nodes['Meter Offset'].inputs[1]
    meter.default_value = -0.75
    native_value.value = 0.17
    step(node, 1, effect=effect)
    assert abs(compositor.developer_exposure(node) - (0.17 + 1/3 - 0.75)) < 1e-6
    step(node, 0)
    assert node.auto_exposure == mode and native_value.value == 0
    assert compositor.developer_exposure(node) == -0.75
node.as_shot = True
assert (native_value, 'value', True) in draw(node, effect).props
node.as_shot = False
assert node.auto_exposure == 'SPOT'

# A free Developer binds to its own socket (including its existing animation).
tree = bpy.data.node_groups.new('Standalone developer', 'CompositorNodeTree')
tree.use_fake_user = True
plain = tree.nodes.new(compositor.DEVELOPER_TYPE)
socket = plain.inputs['Exposure']
assert socket.hide_value and socket.enabled and not socket.hide
controls = draw(plain)
assert (socket, 'default_value', True) in controls.props
assert (plain, 'as_shot', False) in controls.props and (plain, 'meter_mode', False) in controls.props
step(plain, -1)
assert abs(socket.default_value + 1/3) < 1e-6
socket.driver_add('default_value')
step(plain, 0, enabled=False)
assert socket.driver_remove('default_value')
socket.default_value = -1.5
assert socket.keyframe_insert(data_path='default_value', frame=1)
source = tree.nodes.new('ShaderNodeValue')
tree.links.new(source.outputs[0], socket)
assert 'Exposure (linked)' in draw(plain).labels
step(plain, 1, enabled=False)
assert socket.default_value == -1.5 and socket.is_linked

# Simulate the public v1.0.2-beta.2 interface before the grouped GUI was introduced.
wrapper.hide_in_modifier = False
plain.node_tree.interface.items_tree['Exposure'].hide_value = False
identifier = wrapper.identifier
# Changing the interface invalidates Blender's generated RNA property wrappers.
native_value = native_effects.input_property(effect, 'Exposure')
native_path = native_value.path_from_id('value')
native_value.value = -1.25
assert native_value.keyframe_insert(data_path='value', frame=1)
native_value.value = 2
assert native_value.keyframe_insert(data_path='value', frame=2)
scene.frame_set(3)
scene.tool_settings.use_keyframe_insert_auto = True
step(node, 1, effect=effect)
scene.tool_settings.use_keyframe_insert_auto = False
scene.frame_set(2)
step(node, 0)
assert native_value.value == 0
scene.frame_set(3)
assert abs(native_value.value - (2 + 1/3)) < 1e-6
scene.frame_set(2)
assert native_value.value == 2
node.auto_exposure = 'FILM_MEDIAN'
assert node.meter_mode == 'FILM_MEDIAN'
assert metering.mode_items(node, None)[-1][0] == 'FILM_MEDIAN'
copied = native_effects.duplicate_effect(scene, effect)
copy_node = native_effects.effect_node(copied)
assert copy_node.auto_exposure == node.auto_exposure and copy_node.exposure == node.exposure
copy_node.as_shot = True
copy_node.exposure = 3
assert node.auto_exposure == 'FILM_MEDIAN' and node.exposure == 2

# Round-trip every stored enum, including legacy values that are shown only when active.
for mode in mode_numbers:
    persistent = tree.nodes.new(compositor.DEVELOPER_TYPE)
    persistent.name = mode
    persistent.auto_exposure = mode
names = scene.name, effect.name, tree.name, plain.name
with tempfile.TemporaryDirectory(prefix='raw-developer-controls-') as folder:
    blend = str(Path(folder) / 'controls.blend')
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    scene = bpy.data.scenes[names[0]]
    effect = scene.compositor_effects[names[1]]
    node = native_effects.effect_node(effect)
    wrapper = effect.node_group.interface.items_tree['Exposure']
    native_value = native_effects.input_property(effect, 'Exposure')
    assert wrapper.hide_in_modifier and wrapper.identifier == identifier and node.inputs['Exposure'].is_linked
    assert native_value.path_from_id('value') == native_path
    tree = bpy.data.node_groups[names[2]]
    socket = tree.nodes[names[3]].inputs['Exposure']
    assert socket.hide_value and socket.is_linked and socket.default_value == -1.5
    for mode in mode_numbers:
        saved = tree.nodes[mode]
        assert saved.auto_exposure == mode and saved.as_shot == (mode == 'AS_SHOT')
    for frame, ev in ((1, -1.25), (2, 2)):
        scene.frame_set(frame)
        assert native_value.value == node.exposure == ev, (frame, ev, native_value.value, node.exposure)
    assert node.auto_exposure == 'FILM_MEDIAN' and not node.as_shot

print('DEVELOPER_METER_CONTROLS_PASS: node/card steps, bounds, links, drivers, Spot, Smart, nine modes, native keys, copies, save/reopen')
