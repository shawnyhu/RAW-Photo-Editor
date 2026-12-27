# SPDX-License-Identifier: GPL-3.0-or-later
"""File > New > Raw Photo Editor in a real Blender window.

blender --factory-startup --enable-event-simulate --offline-mode -P tests/new_photo_editor.py
For an installed copy omit --factory-startup and use -- /path/to/pass-marker.
"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import traceback

import bpy

if '--' in sys.argv:
    from bl_ext.user_default import raw_photo_editor as addon
    marker = Path(sys.argv[sys.argv.index('--') + 1])
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import blender_raw as addon
    addon.register()
    marker = None

gallery = addon.gallery


def menu_options():
    # Capture exactly what the menu passes to Blender, without assuming
    # keyboard navigation order, DPI, localization or other installed templates.
    props = SimpleNamespace()

    def operator(name, *, text, icon):
        assert name == 'wm.read_homefile' and text == 'Raw Photo Editor'
        return props
    row = SimpleNamespace(operator=operator)
    layout = SimpleNamespace(separator=lambda: None, row=lambda: row)
    gallery._menu_new_file(SimpleNamespace(layout=layout), bpy.context)
    assert row.operator_context == 'INVOKE_DEFAULT'
    assert Path(props.filepath).is_file()
    return vars(props)


def escape(window):
    window.event_simulate(type='ESC', value='PRESS')
    window.event_simulate(type='ESC', value='RELEASE')
    yield
    yield


def check():
    assert not bpy.app.background
    bpy.context.preferences.view.show_splash = False
    window = bpy.context.window_manager.windows[0]
    yield from escape(window)
    opts = menu_options()
    assert gallery._menu_new_file in bpy.types.TOPBAR_MT_file_new.draw._draw_funcs
    assert bpy.ops.wm.call_menu(name='TOPBAR_MT_file_new') == {'INTERFACE'}
    yield
    yield from escape(window)
    bpy.context.preferences.view.use_save_prompt = True
    with TemporaryDirectory() as tmp:
        original = str(Path(tmp) / 'untouched.blend')
        bpy.ops.wm.save_as_mainfile(filepath=original)
        yield
        with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
            bpy.ops.mesh.primitive_cube_add()
            bpy.ops.ed.undo_push(message='Dirty for save prompt')
        yield
        assert bpy.data.is_dirty
        before = window.workspace, len(bpy.data.objects)
        result = bpy.ops.wm.read_homefile('INVOKE_DEFAULT', **opts)
        assert result == {'INTERFACE'}, result
        yield
        yield from escape(window)
        assert bpy.data.filepath == original and bpy.data.is_dirty
        assert before == (window.workspace, len(bpy.data.objects)) and not gallery._timers

        # The next independent New must not pick up the cancelled action.
        assert bpy.ops.wm.read_homefile('EXEC_DEFAULT', app_template='', use_factory_startup=True) == {'FINISHED'}
        yield
        yield
        assert not bpy.context.window.workspace.get('blender_raw_workspace')
        assert not gallery._timers and not bpy.data.is_dirty
        assert bpy.ops.wm.read_homefile('INVOKE_DEFAULT', **opts) == {'FINISHED'}
        # A second New before the first split timer fires must not leave an
        # old window reference or a second layout callback behind.
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            assert bpy.ops.wm.read_homefile('INVOKE_DEFAULT', **opts) == {'FINISHED'}
        yield
        window = bpy.context.window_manager.windows[0]
        for _ in range(90):
            if (window.workspace.get('blender_raw_workspace') and not gallery._timers
                    and not any(s.get('photo_editor_ui_refresh') for s in bpy.data.scenes)):
                break
            yield
        assert not bpy.data.is_dirty
        assert not bpy.data.is_saved and not bpy.data.filepath and not bpy.data.objects
        assert len(bpy.data.scenes) == len(bpy.data.workspaces) == 1
        assert not window.scene.blender_raw.photos and window.scene.blender_raw.owner
        assert 'raw_photo_editor_startup' not in window.scene
        assert window.workspace.name == gallery.WORKSPACE_NAME
        left, viewer, right = sorted(window.screen.areas, key=lambda area: area.x)
        assert left.ui_type == gallery.GALLERY_TYPE and viewer.type == 'IMAGE_EDITOR'
        assert right.type == 'PROPERTIES' and right.spaces.active.context == 'COMPOSITOR'
        # Saving and reopening must preserve later changes, without splitting again.
        window.workspace.name = 'My edited layout'
        edited = str(Path(tmp) / 'edited.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=edited) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=edited, load_ui=True, use_scripts=False) == {'FINISHED'}
        yield
        yield
        assert not gallery._timers
        assert bpy.context.window.workspace.name == 'My edited layout'
        assert len(bpy.context.window.screen.areas) == 3
        print('PASS native save prompt and cancel, General, empty untitled Raw Photo Editor', flush=True)


steps = check()


def tick():
    try:
        next(steps)
        return .22
    except StopIteration:
        if marker:
            marker.write_text('PASS')
    except BaseException:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(tick, first_interval=.85, persistent=True)
