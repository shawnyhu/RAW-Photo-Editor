# SPDX-License-Identifier: GPL-3.0-or-later
"""Experiment on the installed beta.13 under Windows. Do not ship this override."""
import sys
from bl_ext.user_default.raw_photo_editor import film_tile
from pathlib import Path
import types
assert sys.platform=='win32'
scope=types.ModuleType('test_bounds')
source=Path(film_tile.__file__).read_text()
target='padding = ceil(4 * sigma) + 2 if active else 0'
assert source.count(target)==1
exec(source.replace(target, target+'\n    if grain and active:\n        padding = min(256, ceil(3 * sigma)) + 2'),scope.__dict__)
original=film_tile.plan
seen=set()
def plan(*args,**kwargs):
    a=original(*args,**kwargs)
    b=scope.plan(*args,**kwargs)
    if b and a and b['padded']!=a['padded']:
        assert a['box']==b['box']
        key=(a['padded'],b['padded'])
        if key not in seen:
            print('VULKAN_ROI',*key,flush=True)
            seen.add(key)
    return b
film_tile.plan=plan
