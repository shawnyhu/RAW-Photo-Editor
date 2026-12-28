# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with Python 3 and FFmpeg. Synthetic frames only, no app timings."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from measure_preview import HEIGHT, WIDTH, classify, samples, measure

with TemporaryDirectory() as directory:
    video = Path(directory) / 'chart.mkv'
    red = bytes((200, 50, 30)) * 64 * 32
    blue = bytes((30, 50, 200)) * 64 * 32
    lines = (bytes([25]*6 + [230]*6)) * 16 * 32
    data = red * 10 + lines * 5 + red + lines * 8 + blue * 9 + red * 7
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                    '-s', '64x32', '-r', '50', '-i', '-', '-c:v', 'ffv1', str(video)], input=data, check=True)
    frames = samples(video, (32, 16), 1.)
    assert len(frames) == 40
    assert measure(frames, .10, .28, 'zoom') == ('visible', 100., 20.)
    # The vertical area disappears then reappears. A pan to the left
    # requires horizontal stripes unless this is an old chart recording.
    assert measure(frames, .28, .46, 'pan')[0] == 'unresolved'
    assert measure(frames, .28, .46, 'back')[0] == 'already visible'
    assert measure(frames, .24, .29, 'pan', legacy=True)[0] == 'already visible'
    assert measure(frames, .28, .46, 'pan', legacy=True) == ('visible', 40., 20.)
    assert measure(frames, .28, .46, 'back', legacy=True) == ('visible', 40., 20.)
    assert measure(frames, .4, .6, 'blue')[0] == 'no baseline'
    assert measure(frames, .55, .8, 'red') == ('visible', 110., 20.)
    assert measure(frames, .55, .66, 'red')[0] == 'unresolved'
    assert measure(frames, .2, .21, 'zoom')[0] == 'unresolved'
    assert measure(frames, .9, 1., 'red')[0] == 'unresolved'
    assert measure(frames, 0., 1., 'blue')[0] == 'no baseline'
    for center in ((0, 0), (63, 31)):
        try:
            samples(video, center, 1.)
        except ValueError:
            continue
        raise AssertionError('Out-of-bounds sample accepted')

    # Both directions briefly show an overlay followed by the original area.
    oriented = Path(directory) / 'oriented.mkv'
    horizontal = (bytes([25, 25, 25]) * 64 * 2 + bytes([230, 230, 230]) * 64 * 2) * 8
    checker = bytes(25 if (x // 2 + y // 2) % 2 else 230
                    for y in range(HEIGHT) for x in range(WIDTH) for _ in range(3))
    assert classify(checker) == 'other'
    blank = bytes(len(red))
    data = lines * 3 + blank + lines * 2 + horizontal * 6 + blank + horizontal * 4 + lines * 4
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                    '-s', '64x32', '-r', '50', '-i', '-', '-c:v', 'ffv1', str(oriented)], input=data, check=True)
    frames = samples(oriented, (32, 16), 1.)
    assert frames[0][1] == 'vertical' and frames[6][1] == 'horizontal'
    assert measure(frames, .04, .20, 'pan') == ('visible', 80., 20.)
    assert measure(frames, .16, .33, 'back')[0] == 'unresolved'
    assert measure(frames, .16, .40, 'back') == ('visible', 180., 20.)
    assert measure(frames, .16, .33, 'pan')[0] == 'already visible'
    assert measure(frames, .11, .18, 'pan') == ('visible', 10., 20.)
    assert measure(frames, .33, .40, 'back') == ('visible', 10., 20.)
    assert measure(frames, .04, .20, 'pin-red') == ('visible', 80., 20.)
    assert measure(frames, .16, .40, 'pin-blue') == ('visible', 180., 20.)
    assert measure(frames, .16, .33, 'pin-red')[0] == 'already visible'
    assert measure(frames, .07, .20, 'pin-red')[0] == 'no baseline'
    assert measure(frames, .16, .36, 'pin-blue')[0] == 'unresolved'
    # Clip starts at a nonzero timestamp. Three frames are missing immediately
    # before blue appears, then a loading overlay briefly hides the same blue.
    vfr = Path(directory) / 'vfr.mkv'
    data = red * 10 + blue * 4 + bytes(len(blue)) + blue * 4 + red * 3
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                    '-s', '64x32', '-r', '50', '-i', '-', '-vf', r'setpts=PTS+5+3*gte(N\,10)',
                    '-vsync', '0', '-c:v', 'ffv1', str(vfr)], input=data, check=True)
    frames = samples(vfr, (32, 16), 1.)
    assert len(frames) == 22 and frames[0] == (0., 'red') and frames[10] == (.26, 'blue')
    assert measure(frames, .15, .32, 'blue') == ('visible', 110., 80.)
    assert measure(frames, .31, .42, 'blue')[0] == 'already visible'
    assert measure(frames, .35, .42, 'blue')[0] == 'no baseline'
    assert measure(frames, .39, .45, 'red')[0] == 'unresolved'
    assert measure(frames, .39, .5, 'red') == ('visible', 50., 20.)
    print('PASS variable frame timestamps, oriented and legacy pans, stale content, switches and invalid rectangles')
