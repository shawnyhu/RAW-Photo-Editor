# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the preview chart in a local screen recording with FFmpeg and Python 3.

Example: python tools/measure_preview.py clip.mov --center 900 520 --event 1.2 zoom
Use elapsed seconds from the first frame. This tool never sends the recording anywhere.
"""
import argparse
from bisect import bisect_left
import csv
import math
from pathlib import Path
import re
import subprocess
import sys

WIDTH, HEIGHT = 48, 8
FRAME = WIDTH * HEIGHT * 3
TARGETS = {'zoom': 'vertical', 'pan': 'horizontal', 'back': 'vertical', 'red': 'red', 'blue': 'blue',
           'pin-red': 'horizontal', 'pin-blue': 'vertical'}


def samples(video, center, end):
    """Read a small physical-pixel patch and its presentation timestamps, including VFR."""
    x, y = center
    if min(x - WIDTH // 2, y - HEIGHT // 2) < 0:
        raise ValueError("Sample rectangle starts outside the recording")
    # Crop after conversion so chroma subsampling cannot shift the sample origin.
    # An oversize requested center would silently clamp in crop. Make the width
    # invalid in this case so it is reported as an error instead.
    crop = (f"crop=w='if(gte(iw,{x+WIDTH//2}),{WIDTH},iw+1)':"
            f"h='if(gte(ih,{y+HEIGHT//2}),{HEIGHT},ih+1)':x={x-WIDTH//2}:y={y-HEIGHT//2}")
    # Read integer microseconds. showinfo's formatted pts_time can lose
    # precision later in a recording, especially with older FFmpeg builds.
    command = ['ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-xerror', '-loglevel', 'info',
               '-protocol_whitelist', 'file', '-i', str(video.resolve(strict=True)), '-map', '0:v:0',
               '-vf', f'setpts=PTS-STARTPTS,settb=AVTB,trim=end={end},format=rgb24,{crop},showinfo',
               '-vsync', '0', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    result = subprocess.run(command, capture_output=True)
    messages = result.stderr.decode(errors='replace')
    if result.returncode:
        raise ValueError(messages[-900:])
    stamps = [int(t) / 1_000_000 for t in re.findall(r'\bn:\s*\d+\s+pts:\s*(-?\d+)\s+pts_time:', messages)]
    if (not stamps or stamps[0] != 0 or len(stamps) * FRAME != len(result.stdout)
            or any(b <= a for a, b in zip(stamps, stamps[1:]))):
        raise ValueError('Missing, ambiguous or out-of-order frame timestamps')
    return [(t, classify(result.stdout[i*FRAME:(i+1)*FRAME])) for i, t in enumerate(stamps)]


def classify(pixels):
    red, blue = pixels[::3], pixels[2::3]
    delta = (sum(red) - sum(blue)) / len(red)

    def difference(dx, dy):
        offset = dx + dy * WIDTH
        return sum(abs(red[y + x] - red[y + x + offset])
                   for y in range(0, (HEIGHT - dy) * WIDTH, WIDTH) for x in range(WIDTH - dx)
                   ) / ((HEIGHT - dy) * (WIDTH - dx) * 255)

    def striped(dx, dy):
        contrast = difference(2 * dx, 2 * dy)
        return contrast > .16 and difference(4 * dx, 4 * dy) < contrast * .5

    vertical, horizontal = striped(1, 0), striped(0, 1)
    if vertical and horizontal:
        return 'other'  # Ambiguous pattern, e.g. a checkerboard.
    if vertical or horizontal:
        return 'vertical' if vertical else 'horizontal'
    if abs(delta) > 32:
        return 'red' if delta > 0 else 'blue'
    return 'other'


def measure(frames, start, end, action, *, legacy=False):
    """Report the first of two matching frames after observing a non-target image."""
    target = 'vertical' if legacy and action == 'pan' else TARGETS[action]
    first = bisect_left(frames, start, key=lambda frame: frame[0])
    if first == 0:
        return 'no baseline', '', ''
    if first == len(frames) or frames[first][0] >= end:
        return 'unresolved', '', ''
    previous, baseline = frames[first - 1]
    # An overlay briefly hiding the same target must not count as a change.
    # Only the old chart used identical patterns on both sides of a pan.
    if baseline == target and not (legacy and action in ('pan', 'back')):
        return 'already visible', '', ''
    if target in ('red', 'blue') and baseline not in ('red', 'blue'):
        return 'no baseline', '', ''
    if action.startswith('pin-') and baseline not in ('vertical', 'horizontal'):
        return 'no baseline', '', ''
    armed = baseline != target
    candidate = None
    for index in range(first, len(frames)):
        t, kind = frames[index]
        if t >= end:
            break
        if kind != target:
            candidate = None
            armed = True
        elif armed:
            if candidate is not None:
                return 'visible', *candidate
            candidate = round((t - start)*1000, 3), round((t - previous)*1000, 3)
        previous = t
    return ('unresolved' if armed else 'already visible'), '', ''


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('recording', type=Path)
    cli.add_argument('--center', nargs=2, type=int, required=True, metavar=('X', 'Y'))
    cli.add_argument('--event', nargs=2, action='append', required=True, metavar=('SECONDS', 'ACTION'),
                     help='Repeat actions in time order. Choices are ' + ', '.join(TARGETS))
    cli.add_argument('--timeout', type=float, default=120.)
    cli.add_argument('--legacy', action='store_true',
                     help='Use only for old recordings with vertical stripes on both sides')
    args = cli.parse_args()
    try:
        events = [(float(t), name) for t, name in args.event]
        if (any(not math.isfinite(t) or t <= 0 or name not in TARGETS
                for t, name in events) or any(b[0] <= a[0] for a, b in zip(events, events[1:]))
                or not 0 < args.timeout <= 600):
            raise ValueError('Check actions, increasing positive event times and a timeout up to 600 seconds')
        end = events[-1][0] + args.timeout
        frames = samples(args.recording, args.center, end)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(['action', 'event_s', 'state', 'latency_ms', 'frame_interval_ms'])
    for i, (start, name) in enumerate(events):
        stop = min(events[i+1][0] if i+1 < len(events) else end, start + args.timeout)
        writer.writerow([name, start, *measure(frames, start, stop, name, legacy=args.legacy)])


if __name__ == '__main__':
    main()
