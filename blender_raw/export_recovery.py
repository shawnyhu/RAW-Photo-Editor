# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in, local recovery of an interrupted Blender export snapshot."""
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import time
import tomllib
import uuid

import bpy


def _root(create=False):
    base = bpy.utils.user_resource('DATAFILES', create=create)
    if not base:
        raise OSError('The Blender user data folder is unavailable')
    root = Path(base) / 'RawPhotoEditorExports'
    if create:
        root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.is_junction():
        raise ValueError('The export recovery folder cannot be a link')
    return root


def _folder(key):
    if not re.fullmatch('[0-9a-f]{32}', key):
        raise ValueError('Invalid export recovery ID')
    path = _root() / key
    if not path.is_dir() or path.is_symlink() or path.is_junction():
        raise ValueError('Export recovery folder not found')
    return path


def _file(folder, name):
    path = folder / name
    if path.is_symlink() or path.is_junction():
        raise ValueError('Unexpected link in export recovery folder')
    return path


@contextmanager
def _lock(folder, name):
    # OS locks are released even if Blender crashes. A background Blender can
    # outlive its parent, so both processes have independent leases.
    with _file(folder, name).open('a+b') as stream:
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('This export is still in use by another Blender process') from exc
        yield


def worker_lock(folder):
    return _lock(folder, 'worker.lock')


def claim(stack, key):
    folder = _folder(key)
    stack.enter_context(_lock(folder, 'parent.lock'))
    with worker_lock(folder):
        # Check before starting another worker or discarding an old snapshot.
        if not _file(folder, 'plan.json').is_file():
            raise ValueError('This recovery record has already been cleared')
    return folder


def create(stack):
    folder = _root(create=True) / uuid.uuid4().hex
    folder.mkdir(mode=0o700)
    stack.enter_context(_lock(folder, 'parent.lock'))
    return folder


def _version():
    with Path(__file__).with_name('blender_manifest.toml').open('rb') as manifest:
        return [tomllib.load(manifest)['version'], *bpy.app.version[:2]]


def _signature(path):
    try:
        stat = path.stat()
        return [stat.st_size, stat.st_mtime_ns]
    except FileNotFoundError:
        return None


def save(folder, directory, request):
    # Persist only export data. Worker code, interpreter paths, package name,
    # staging, report and overwrite policy are always set by this installation.
    files = set()
    for binding in request['bindings'].values():
        files.add(binding['source'])
        files.update(binding['profiles'].values())
        files.update(binding['luts'].values())
    plan = dict(version=_version(), project=bpy.data.filepath, directory=str(directory),
                created=time.strftime('%Y-%m-%d %H:%M'), request=request,
                snapshot=_signature(folder / 'gallery.blend'),
                sources={name: _signature(Path(name)) for name in files if name})
    data = json.dumps(plan, ensure_ascii=False).encode()
    temporary = folder / 'plan.tmp'
    temporary.write_bytes(hashlib.sha256(data).hexdigest().encode() + b'\n' + data)
    os.replace(temporary, folder / 'plan.json')
    entries.cache_clear()


def _read(folder):
    checksum, _, data = _file(folder, 'plan.json').read_bytes().partition(b'\n')
    if hashlib.sha256(data).hexdigest().encode() != checksum:
        raise ValueError('Damaged recovery record. Start a new export.')
    return json.loads(data)


@lru_cache(maxsize=1)
def entries():
    """Read small summaries once per project load or batch, never every redraw."""
    results = []
    try:
        root = _root()
        if not root.is_dir():
            return ()
        for entry in root.glob('*/plan.json'):
            key = entry.parent.name
            try:
                folder = _folder(key)
            except (OSError, ValueError):
                continue
            try:
                plan = _read(folder)
                project = Path(plan['project']).name or 'Untitled'
                label = f"{project} · {plan['created']}"
                destination = plan['directory']
            except (OSError, ValueError, KeyError, TypeError):
                label, destination = 'Damaged recovery record', ''
            results.append((key, label, destination))
    except (OSError, ValueError):
        pass
    return tuple(results)


def _saved(folder):
    # Each attempt has its own journal. A truncated final event cannot corrupt
    # subsequent attempts, and a published file is also protected by lexists.
    completed = set()
    for report in folder.glob('report-*.jsonl'):
        with _file(folder, report.name).open('rb') as stream:
            for line in stream:
                if line.endswith(b'\n'):
                    event = json.loads(line)
                    if event.get('ok'):
                        completed.add(event['path'])
    return completed


def remaining(folder):
    plan = _read(folder)
    if plan['version'] != _version():
        raise ValueError('Use the original Blender and extension versions to resume this export')
    snapshot = _file(folder, 'gallery.blend')
    if not snapshot.is_file() or _signature(snapshot) != plan['snapshot']:
        raise ValueError('The export snapshot is missing or has changed')
    directory = Path(plan['directory'])
    if not directory.is_absolute() or not directory.is_dir() or directory.resolve() != directory:
        raise ValueError('Restore the original output directory before resuming')
    previous = plan['request']
    done = _saved(folder)
    pending = []
    protected = 0
    for item in previous['items']:
        target = Path(item['path'])
        if target.parent != directory or target.name in ('', '.', '..'):
            raise ValueError('Invalid filename in recovery record')
        if item['path'] in done:
            continue
        if os.path.lexists(target):
            protected += 1
        else:
            pending.append(item)
    if not pending:
        raise ValueError('No pending files. Existing files are protected. Discard this snapshot or export again.')
    for name, expected in plan['sources'].items():
        if expected is None or _signature(Path(name)) != expected:
            raise ValueError(f'Linked input missing or changed: {name}. Restore it or start a new export.')
    request = {key: previous[key] for key in ('bindings', 'output_settings_scene', 'format_override', 'low_memory')}
    request['items'] = pending
    same_project = bool(plan['project'] and plan['project'] == bpy.data.filepath)
    return request, directory, same_project, protected


def new_report(folder):
    return folder / ('report-' + uuid.uuid4().hex + '.jsonl')


def retire(folder):
    # Stop advertising the record while still holding the parent lock.
    folder = _folder(folder.name)
    os.replace(folder / 'plan.json', folder / 'plan.tmp')
    entries.cache_clear()


def clear(folder):
    """Only remove our named artifacts, never a user-supplied directory tree."""
    entries.cache_clear()
    folder = _folder(folder.name)
    for name in ('gallery.blend', 'plan.json', 'plan.tmp', 'parent.lock', 'worker.lock'):
        (folder / name).unlink(missing_ok=True)
    for path in folder.glob('report-*.jsonl'):
        if re.fullmatch('report-[0-9a-f]{32}.jsonl', path.name):
            path.unlink()
    folder.rmdir()
