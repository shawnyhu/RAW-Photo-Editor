# SPDX-License-Identifier: GPL-3.0-or-later
import os
from bl_ext.user_default.raw_photo_editor import viewport_tile as tile
limit = float(os.environ['LIMIT'])
if limit != 2.5:
    def wait(now):
        detail = tile._detail
        if not tile.staged() or now - detail.started >= limit:
            return False
        if not detail.first_paint or detail.warm_pan or (len(detail.tiles)>1 and detail.tiles[-1].texture is None):
            return True
        if len(detail.tiles)==1:
            return now - detail.first_paint < .12
        return now - detail.pan_paint < .075
    tile.wait_for_paint = wait
