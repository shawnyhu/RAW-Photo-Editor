# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional external watchdog for adaptive_preview_ui. No bpy calls or image data."""
import json
import mmap
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
from time import monotonic, sleep


_thread_time = getattr(time, 'thread_time', None)


# Only print fixed categories. Raw symbols, names, paths and addresses stay private.
# The numbers overlap. For example a driver wait can also have a display ancestor.
_FRAMES = {
    'present': r'nextDrawable|presentDrawable|swapBuffers|swap_buffers|displaySync|CAMetalLayer',
    'command': r'waitUntilCompleted|waitUntilScheduled|MTLCommandBuffer|MTLCommandQueue|GPU_finish|flushCommandBuffer',
    'metal': r'IOAccel|IOGPU|AGXMetal|AppleParavirt|ParavirtualizedGraphics|\bMTL[A-Z]|\(in Metal\)',
    'lock': r'__ulock_wait|os_unfair_lock|semaphore_wait|pthread_cond_wait|dispatch_group_wait|__psynch',
    'event': r'mach_msg|CFRunLoop|nextEventMatchingMask',
    'python': r'PyEval_|PyObject_Call|PyRun_|\(in Python\)',
    'draw': r'wm_draw|ED_region_do_draw|GHOST_Context|draw_update',
    'io': r'\b(?:pread|read|fcntl|fsync|mmap)\b|OpenImageIO',
}
_BEAT = struct.Struct('=d')


def main_stack(text):
    """Highest sampled count per frame category on the main thread, not a time breakdown."""
    active = False
    peaks = {}
    for line in text.splitlines():
        if not active:
            if 'com.apple.main-thread' in line and 'Thread_' in line:
                active = True
                count = re.search(r'\d+', line)
                peaks['samples'] = int(count[0]) if count else 0
            continue
        if re.search(r'Thread_\d+|Total number in stack|Sort by top|Binary Images:', line):
            break
        match = re.match(r'^[\s+!:|]*(\d+)\s+(.+)', line)
        if match:
            for key, expression in _FRAMES.items():
                if re.search(expression, match[2]):
                    peaks[key] = max(peaks.get(key, 0), int(match[1]))
    return peaks


def collected(task, record, destination, timeout=0.):
    try:
        task.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        task.kill()
        task.wait()
    record['exit'] = task.returncode
    record['end'] = monotonic()
    if not task.returncode and destination.is_file():
        record['main'] = main_stack(destination.read_text(errors='replace'))
    destination.unlink(missing_ok=True)


def watch(folder, parent):
    """The only target is this child's own parent. Stop on teardown or loss of heartbeats."""
    data = dict(wakes=0, delays=[], captures=[])
    destination = folder / 'sample.txt'
    task = previous = None
    with (folder / 'beat').open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as clock:
        started = last = monotonic()
        while True:
            now = monotonic()
            beat, = _BEAT.unpack_from(clock)
            if beat < 0 or now - (beat or started) > 60:
                break
            if sys.platform == 'darwin' and os.getppid() != parent:
                break
            data['wakes'] += 1
            if now - last > .1:
                data['delays'].append((last, now))
            last = now
            if task is not None and (task.poll() is not None or now - record['start'] > 5):
                collected(task, record, destination)
                task = None
            if (sys.platform == 'darwin' and beat and now - beat >= .6 and beat != previous
                    and task is None and len(data['captures']) < 4):
                previous = beat
                record = dict(beat=beat, start=now)
                data['captures'].append(record)
                try:
                    task = subprocess.Popen(['/usr/bin/sample', str(parent), '1', '40', '-file', str(destination)],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError:
                    record['exit'] = -1
            sleep(.05)
    if task is not None:
        # Only after the measured loop has finished. Avoid losing a sample
        # of the last gap or starting another one during the digest checks.
        collected(task, record, destination, timeout=2.)
    (folder / 'observer.json').write_text(json.dumps(data), encoding='utf-8')


class Monitor:
    def __init__(self, folder):
        self.folder = folder
        self.cpu = []
        with (folder / 'beat').open('w+b') as f:
            f.truncate(_BEAT.size)
            self.clock = mmap.mmap(f.fileno(), 0)
        self.task = subprocess.Popen([sys.executable, '-I', '-S', __file__, str(folder), str(os.getpid())],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def pulse(self, beat):
        self.cpu.append(_thread_time() if _thread_time else None)
        _BEAT.pack_into(self.clock, 0, beat)

    def finish(self, beats, states):
        _BEAT.pack_into(self.clock, 0, -1.)
        self.clock.close()
        try:
            self.task.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.task.kill()
            self.task.wait()
        if self.task.returncode:
            print('PERF_STALL_OBSERVER', json.dumps(dict(exit=self.task.returncode)), flush=True)
            return
        data = json.loads((self.folder / 'observer.json').read_text(encoding='utf-8'))
        print('PERF_STALL_OBSERVER', json.dumps(dict(wakes=data['wakes'], captures=len(data['captures']),
                                                      delayed_wakes=len(data['delays']))), flush=True)
        # Keep every capture even when it was shorter than the worst dozen.
        captured = {sample['beat'] for sample in data['captures']}
        for rank, i in enumerate(sorted(range(len(beats)-1), key=lambda i: beats[i]-beats[i+1])):
            if rank >= 12 and beats[i] not in captured:
                continue
            a, b = beats[i:i+2]
            delayed = [end-start for start, end in data['delays'] if start < b and end > a]
            row = dict(start=round(a-beats[0], 4), phase=states[i][0], gap_ms=round(1000*(b-a), 2),
                       main_cpu_ms=round(1000*(self.cpu[i+1]-self.cpu[i]), 2) if _thread_time else None,
                       observer_delay_ms=round(1000*max(delayed, default=0.), 2))
            for sample in data['captures']:
                if sample['beat'] == a:
                    row.update(sample_exit=sample['exit'], main=sample.get('main', {}),
                               remaining_ms=round(1000*(b-sample['start']), 2),
                               ended_in_gap=sample.get('end', float('inf')) <= b)
            print('PERF_STALL', json.dumps(row), flush=True)


if __name__ == '__main__':
    watch(Path(sys.argv[1]), int(sys.argv[2]))
