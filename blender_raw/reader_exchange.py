# SPDX-License-Identifier: GPL-3.0-or-later
"""Bound full-float Reader cache transport without changing the decode key."""

from pathlib import Path
import sys


# A 33 MP RGB float scan is under 400 MiB including scanline headers.
# One Film request can already hold a budget issued before this decode.
# Leave room for it and the next scan. The host also deducts the active
# Reader reservation from any new Film request until poll/retirement.
_LIMIT = 400 << 20
_MARKER = 'reader-uncompressed'


def offer(req):
    """Host only. Restrict this to adaptive, original-size JPEG and AUTO RAW."""
    if sys.platform not in {'darwin', 'win32'} or req.get('mode') != 'preview':
        return 0
    settings = req.get('settings', {})
    if (settings.get('preview') or 'preview_limit' in settings or 'preview_percent' in settings
            or settings.get('temporary_output') or settings.get('prefetch')):
        return 0
    from . import film_preview, raster
    kind = settings.get('camera_input')
    if kind != 'AUTO' and not (kind == 'IMAGE' and Path(req['source']).suffix.lower() in raster.JPEG_EXTENSIONS):
        return 0
    if film_preview._exchange_budget() < 3 * _LIMIT:
        return 0
    return _LIMIT


def use_plain(path, width, height, budget):
    """Decoder only. Check real dimensions, free space and private staging."""
    if sys.platform not in {'darwin', 'win32'} or not 0 < budget <= _LIMIT:
        return False
    if __package__:
        from . import film_backend
    else:
        import film_backend
    folder = Path(path).parent
    if not folder.name.startswith('.refine-') or not film_backend._quick_exchange(path, width, height, budget):
        return False
    try:
        (folder / _MARKER).touch(exist_ok=False)
    except OSError:
        return False
    return True


def published(work):
    """Host only. Count only an uncompressed file newly placed in the cache."""
    from . import film_preview
    try:
        (Path(work.staging.name) / _MARKER).stat()
    except FileNotFoundError:
        return  # The worker used normal ZIP.
    except OSError:
        size = work.reader_budget
    else:
        try:
            size = work.destination.stat().st_size
        except OSError:
            size = work.reader_budget
    film_preview._exchange_bytes += size
