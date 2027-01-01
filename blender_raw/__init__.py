# SPDX-License-Identifier: GPL-3.0-or-later
import bpy

from . import crop_editor, levels_node, levels_ui, preview_guard, retouch_node, viewer_background
from . import catalog, compositor, film_preview, filters, gallery, jobs, native_effects, node_recovery, node_status, operators


def register():
    from . import adaptive_preview, preview_progress
    if hasattr(bpy.types.Scene, 'blender_raw'):
        raise RuntimeError('Disable the other copy of the photo editor in Preferences before enabling this extension.')
    catalog.register()
    crop_editor.register()
    levels_node.register()
    levels_ui.register()
    retouch_node.register()
    compositor.register()
    operators.register()
    native_effects.register()
    gallery.register()
    node_status.register()
    node_recovery.register()
    jobs.register()
    adaptive_preview.register()
    film_preview.register()
    preview_guard.register()
    filters.register()
    viewer_background.register()
    preview_progress.register()


def unregister():
    # Clear native instanced-panel animations before any other module removes
    # a Panel class (Blender's RNA unregistration frees native instances too).
    native_effects.unregister()
    viewer_background.unregister()
    filters.unregister()
    film_preview.unregister()
    from . import adaptive_preview, preview_progress
    preview_progress.unregister()
    adaptive_preview.unregister()
    jobs.unregister()
    preview_guard.unregister()
    node_recovery.unregister()
    node_status.unregister()
    gallery.unregister()
    operators.unregister()
    compositor.unregister()
    retouch_node.unregister()
    levels_ui.unregister()
    levels_node.unregister()
    crop_editor.unregister()
    catalog.unregister()
