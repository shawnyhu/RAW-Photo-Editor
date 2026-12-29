# SPDX-License-Identifier: GPL-3.0-or-later
"""blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/gallery_filter_scope.py"""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bpy


installed = "bl_ext.user_default.raw_photo_editor" in bpy.context.preferences.addons
if installed:
    from bl_ext.user_default import raw_photo_editor as addon
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import blender_raw as addon


def check_header(lib):
    gallery = addon.gallery
    context = SimpleNamespace(space_data=SimpleNamespace(show_region_ui=False),
                              preferences=SimpleNamespace(system=SimpleNamespace(ui_scale=1)),
                              area=SimpleNamespace(width=600))
    with (patch.object(addon.catalog, 'library', return_value=lib),
          patch.object(gallery, '_filtered', side_effect=AssertionError("header scanned gallery"))):
        for width in (600, 340, 155):
            context.area.width = width
            header = Mock()
            gallery._gallery_header(header, context)
            buttons = {op.args[0]: op.kwargs for op in header.layout.row.return_value.operator.call_args_list}
            active = gallery._filters_active(lib)
            assert buttons['blender_raw.gallery_filter']['depress'] == active
            assert ('blender_raw.clear_gallery_filters' in buttons) == (active and width != 155)


def run():
    gallery = addon.gallery
    lib = addon.catalog.library(bpy.context)
    clear = bpy.ops.blender_raw.clear_gallery_filters
    select = bpy.ops.blender_raw.select_visible_photos
    assert not lib.photos and gallery._filter_scope(lib) == (0, 0)
    assert select() == {'CANCELLED'}
    for i in range(90):
        photo = lib.photos.add()
        photo.uid = str(i)
        photo.name = 'same.JPG' if i % 2 else 'same.DNG'
        photo.capture_date, photo.capture_date_indexed = '2026-01-02', True
        photo.tags, photo.flagged, photo.rating = 'Portrait', i % 3 == 0, i % 5
        photo.selected = i in {0, 3, 4, 89}
    lib.active_index = 4
    scene = bpy.context.scene
    lib.thumbnail_scale = 'L'

    def selected():
        return {i for i, photo in enumerate(lib.photos) if photo.selected}

    original = selected()
    check_header(lib)
    for key, value in (('query', 'Portrait'), ('min_rating', 2), ('flag_filter', 'FLAGGED'),
                       ('format_filter', 'JPG'), ('date_filter', 'UNKNOWN')):
        setattr(lib, key, value)
        assert gallery._filters_active(lib)
        assert clear() == {'FINISHED'} and not gallery._filters_active(lib)
        assert selected() == original

    lib.date_start, lib.date_end = '2026-01-02', '2026-01-02'
    lib.query = '   '
    assert not gallery._filters_active(lib)  # Date bounds are dormant under All Dates.
    lib.query, lib.min_rating = 'portrait', 3
    lib.flag_filter, lib.format_filter, lib.date_filter = 'FLAGGED', 'JPG', 'RANGE'
    matches = {i for i in range(90) if i % 2 and i % 3 == 0 and i % 5 >= 3}
    assert gallery._filter_scope(lib) == (len(matches), 3)
    check_header(lib)
    layout = Mock()
    gallery._filter_ui(layout, lib)
    assert any('3 selected but hidden' == c.kwargs['text'] for c in layout.label.call_args_list)
    assert select() == {'FINISHED'} and selected() == matches
    assert gallery._filter_scope(lib) == (len(matches), 0)
    assert lib.active_index == 4 and bpy.context.scene == scene

    lib.date_end = '2026-01-01'
    assert gallery._filter_scope(lib) == (0, len(matches))
    assert select() == {'CANCELLED'} and selected() == matches
    assert clear() == {'FINISHED'} and selected() == matches
    assert not gallery._filters_active(lib) and not lib.date_start and not lib.date_end
    assert gallery._filter_scope(lib) == (90, 0)
    assert lib.active_index == 4 and bpy.context.scene == scene and lib.thumbnail_scale == 'L'
    assert all((p.rating, p.flagged, p.tags) == (i % 5, i % 3 == 0, 'Portrait')
               for i, p in enumerate(lib.photos))
    assert select() == {'FINISHED'} and selected() == set(range(90))
    print('PASS Gallery filter indicator, clear, hidden selections, exact matches and empty result protection')


if not installed:
    addon.register()
try:
    run()
finally:
    if not installed:
        addon.unregister()
