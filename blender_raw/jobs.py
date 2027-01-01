# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded background jobs. Only timer callbacks touch Blender data."""
from collections import OrderedDict
from contextlib import ExitStack
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import bpy
from bpy.app.handlers import persistent
from . import catalog, export_recovery, gallery_prefetch, preview_guard


_pending = OrderedDict()
_thumbnails = OrderedDict()
_active = {}
_idle = False
_retiring = []
_shutting_down = False
_export = None
_summary = ""
_details = []
_failed_export_uids = frozenset()
_worker = str(Path(__file__).with_name("worker.py"))


@dataclass
class _ExportJob:
    process: subprocess.Popen
    worker_dir: tempfile.TemporaryDirectory
    cleanup: ExitStack
    report: Path
    total: int
    offset: int = 0
    results: list = field(default_factory=list)
    activity: str = ""
    same_project: bool = True
    checkpoint: Path | None = None
    protected: int = 0
    stopping: float | None = None
    report_error: str = ""

    def read_updates(self):
        # A worker appends newline-terminated events. Retry an incomplete line
        # on the next tick, even if it currently ends within a UTF-8 character.
        if self.report.exists():
            with self.report.open("rb") as stream:
                stream.seek(self.offset)
                for line in stream:
                    if not line.endswith(b"\n"):
                        break
                    event = json.loads(line)
                    self.offset += len(line)
                    if "stage" in event:
                        self.activity = f"{event['stage']} {event['name']}"
                    else:
                        self.results.append(event)
                        self.activity = ""


def redraw():
    from . import gallery
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if (area.type in {"IMAGE_EDITOR", "NODE_EDITOR", "FILE_BROWSER"}
                    or area.type == "PROPERTIES" and area.spaces.active.context == 'COMPOSITOR'):
                area.tag_redraw()
    gallery.redraw_statusbars()


def _params(folder, req):
    if req.get('mode') == 'import_thumbnails':
        # The file picker supplies its own staging folder. Gallery jobs stage
        # in the worker's private directory, including per-photo errors.
        for index, item in enumerate(req['items']):
            item.setdefault('output', str(folder / f'{index}.jpg'))
    req["python_paths"] = [str(p) for p in sys.path if p and Path(p).is_dir()]
    if os.name == "nt":
        runtime = Path(bpy.app.binary_path).parent
        req["dll_paths"] = [str(runtime), str(runtime / "blender.shared")]
    req["error_path"] = str(folder / "error.txt")
    file = folder / "request.json"
    file.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
    return file


def _worker_env():
    # Configure only isolated children. A .blend must never choose the
    # pipeline cache location or provide driver binaries to the host.
    env = os.environ.copy()
    env.pop('SPEKTRAFILM_VULKAN_CACHE_DIR', None)
    if sys.platform == 'win32' and (local := env.get('LOCALAPPDATA')):
        base = Path(local)
        if base.is_absolute() and len(base.drive) == 2:
            env['SPEKTRAFILM_VULKAN_CACHE_DIR'] = str(base / 'RAW Photo Editor' / 'Vulkan')
    return env


def _start(req, blender=False, *, stage_preview=False):
    scratch = tempfile.TemporaryDirectory(prefix="BlenderPhotoEditor-job-")
    folder = Path(scratch.name)
    try:
        if stage_preview:
            req = dict(req, output=str(folder / 'preview.exr'), settings=dict(req['settings'], prefetch=True))
        request_file = _params(folder, req)
        if blender:
            args = [bpy.app.binary_path, "--background", "--factory-startup", "--disable-autoexec",
                    "--python-exit-code", "11", "--python", _worker, "--", str(request_file)]
            if req.get("low_memory"):
                args[4:4] = ["--threads", "2"]
        else:
            # Blender exposes its bundled interpreter, including its versioned
            # filename under Blender.app/Contents/Resources on macOS.
            if not sys.executable or not Path(sys.executable).is_file():
                raise RuntimeError("Blender's bundled Python interpreter could not be found")
            args = [sys.executable, _worker, str(request_file)]
        with (folder / "worker.log").open("wb") as output:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if req['mode'] in {'export', 'import_thumbnails', 'thumb'} or req.get('idle_original'):
                flags |= getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)
            process = subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT,
                                       creationflags=flags, env=_worker_env())
        return process, scratch
    except Exception:
        scratch.cleanup()
        raise


def _worker_error(scratch):
    error = Path(scratch.name) / "error.txt"
    if error.is_file():
        return error.read_text(encoding="utf-8", errors="replace").strip()
    log = (Path(scratch.name) / "worker.log").read_text(encoding="utf-8", errors="replace").strip()
    return log.splitlines()[-1][:400] if log else "The background worker exited unexpectedly"


def _wake_scheduler():
    """Do not wait for the half-second idle poll after a click or an import."""
    global _idle
    if _idle and not bpy.app.background and bpy.app.timers.is_registered(tick):
        _idle = False
        bpy.app.timers.unregister(tick)
        bpy.app.timers.register(tick, first_interval=0., persistent=True)


def preview_later(photo, immediate=False):
    _pending[(photo.uid, "preview")] = time.monotonic() + (0 if immediate else 0.24)
    _pending.move_to_end((photo.uid, "preview"), last=False)
    photo.status = "Developing preview"
    photo.error = ""
    if immediate:
        _wake_scheduler()
    redraw()


def open_preview(photo, *, pinned=False):
    """Reuse the current Reader and recheck the linked Developer recipes on a gallery visit."""
    from . import adaptive_preview
    adaptive_preview.selecting(photo)
    gallery_prefetch.selecting(photo)
    if pinned and bpy.app.is_job_running('COMPOSITE') and not bpy.app.is_job_running('RENDER'):
        # Nothing to bind when both requests still resolve to the same
        # resident raster. Queuing it again would hide the completion event
        # from the focus handoff until the previous composite stops.
        from . import focus_cache
        if focus_cache.bound_raster(photo):
            return
    # A linked RAW can have a matching on-disk EXR even before Blender has
    # bound its Image. Leave initial unpacking on the regular scheduler.
    warm = not photo.packed or (photo.image and photo.decode_key)
    if warm and not preview_phase(photo) and not preview_guard.busy():
        try:
            req = catalog.request(photo, "preview")
            if (not gallery_prefetch.awaiting(photo, req)
                    and (Path(req["output"]).is_file() or catalog.packed_decode(photo, req))):
                _apply_reader(photo, req)
                return
        except (OSError, ValueError, RuntimeError):
            # The normal job path reports missing originals or unreadable caches.
            pass
    preview_later(photo, immediate=True)


def _apply_reader(photo, req):
    from . import edited_preview, film_preview
    first = not photo.image
    catalog.apply_image(photo, req)
    if (first and photo.scene and not bpy.app.background
            and any(w.scene == photo.scene for w in bpy.context.window_manager.windows)):
        # A new photo has no preceding scan to hold. Start the automatic
        # stages without waiting for a slider interaction to finish.
        film_preview.resolution_changed(photo.scene)
        edited_preview.reader_ready(photo)


def thumbnail_later(photo):
    if not photo.thumbnail_path or not photo.get("thumbnail_bytes"):
        _thumbnails[photo.uid] = None
        _wake_scheduler()


def prioritize_thumbnails(visible):
    if _thumbnails:
        for _, photo, _, _ in reversed(visible):
            if photo.uid in _thumbnails:
                _thumbnails.move_to_end(photo.uid, last=False)


def _developer_key(photo, node):
    return (photo.uid, "developer", node.id_data.session_uid, node.instance_uid)


def developer_later(photo, node):
    key = _developer_key(photo, node)
    newly_queued = key not in _pending
    _pending[key] = time.monotonic() + 0.24
    if newly_queued:
        redraw()


def preview_phase(photo, node=None):
    key = _developer_key(photo, node) if node is not None else (photo.uid, "preview")
    # A newer request may be waiting for a superseded worker to finish.
    if key in _pending:
        return "QUEUED"
    if key in _active:
        return "PROCESSING"
    return None


def developing(uid):
    return any(key[0] == uid and key[1] != "thumb" for jobs in (_pending, _active) for key in jobs)


def _developer(key, photo):
    from . import compositor
    tree = next((g for g in bpy.data.node_groups if g.session_uid == key[2]), None)
    if tree:
        for node in tree.nodes:
            if (node.bl_idname == compositor.DEVELOPER_TYPE and node.instance_uid == key[3]
                    and compositor.uses_camera_adjustments(node) and compositor.developer_source(node) == photo):
                return node
    return None


def _applied(photo, req, node=None):
    if req["mode"] == "thumb":
        path = Path(req["output"])
        if path.stat().st_size <= 1024 * 1024:
            photo["thumbnail_bytes"] = path.read_bytes()
        photo.thumbnail_path = str(path)
        if 'thumbnail_error' in photo:
            del photo['thumbnail_error']
    elif catalog.request(photo, "preview", recipe=node)["key"] == req["key"]:
        if node is None:
            _apply_reader(photo, req)
        else:
            catalog.apply_developer_image(photo, node, req)


def _fail(photo, mode, exc, node=None):
    if mode == "developer":
        if node is not None:
            node.error = str(exc)
    elif mode == "preview":
        photo.status, photo.error = "Develop failed", str(exc)
    else:
        # A missing camera thumbnail must not prevent full RAW development.
        photo["thumbnail_error"] = str(exc)


def _start_preview(key):
    photo = catalog.lookup_photo(bpy.context.scene, key[0])
    if not photo:
        return
    node = None
    try:
        node = _developer(key, photo) if key[1] == "developer" else None
        if key[1] == "developer" and node is None:
            return
        req = catalog.request(photo, "preview" if node is not None else key[1], recipe=node)
        if key[1] == "preview" and gallery_prefetch.awaiting(photo, req):
            _pending[key] = time.monotonic()
            return
        if (Path(req["output"]).is_file() or
                (key[1] != "thumb" and catalog.packed_decode(photo, req, node))):
            # A cached result still changes the live Image pointers. Queue
            # another check instead of holding references across edits.
            if key[1] != "thumb" and preview_guard.busy():
                _pending[key] = time.monotonic()
                return
            _applied(photo, req, node)
            redraw()
        else:
            process, scratch = _start(req)
            _active[key] = (process, scratch, req)
            if key[1] == 'preview':
                from . import film_preview
                film_preview.prepare_reader(photo)
            if key[1] != "thumb":
                redraw()
    except Exception as exc:
        _fail(photo, key[1], exc, node)
        redraw()


def _schedule_thumbnails():
    """Keep one decoder free for editing. Batch only linked, developed images."""
    batch = []
    changed = False
    deadline = time.monotonic() + .01
    for _ in range(12):
        if not _thumbnails:
            break
        uid = next(iter(_thumbnails))
        photo = catalog.lookup_photo(bpy.context.scene, uid)
        if not photo:
            del _thumbnails[uid]
            continue
        if photo.packed or not catalog.is_raster(photo):
            if batch:
                break
            del _thumbnails[uid]
            _start_preview((uid, "thumb"))
            if (uid, "thumb") in _active:
                break
        else:
            del _thumbnails[uid]
            try:
                req = catalog.request(photo, 'thumb')
                if Path(req['output']).is_file():
                    _applied(photo, req)
                    changed = True
                else:
                    stat = Path(req['source']).stat()
                    batch.append(dict(uid=uid, key=req['key'], source=req['source'], mode='thumb',
                                      cache=req['output'], size=stat.st_size, modified=stat.st_mtime_ns))
            except (OSError, RuntimeError, ValueError) as exc:
                _fail(photo, 'thumb', exc)
                changed = True
        if time.monotonic() >= deadline:
            break
    if changed:
        redraw()
    if batch:
        request = dict(mode='import_thumbnails', items=batch)
        try:
            process, scratch = _start(request)
            _active[(batch[0]['uid'], 'thumb')] = process, scratch, request
        except (OSError, RuntimeError, ValueError) as exc:
            for item in batch:
                photo = catalog.lookup_photo(bpy.context.scene, item['uid'])
                if photo:
                    _fail(photo, 'thumb', exc)
            redraw()


def _poll_thumbnails(scratch, items, done):
    """Display each atomic result as soon as it lands, even mid-batch."""
    changed = False
    while items:
        item = items[0]
        path = Path(item['cache'])
        error = Path(item['output']).with_suffix('.failed')
        ready = path.is_file()
        failed = error.is_file()
        if not (ready or failed or done):
            break
        items.pop(0)
        uid = item['uid']
        photo = catalog.lookup_photo(bpy.context.scene, uid)
        if photo:
            try:
                current = catalog.request(photo, 'thumb')
                if current['key'] != item['key']:
                    _thumbnails[uid] = None
                elif ready:
                    _applied(photo, current)
                elif failed:
                    _fail(photo, 'thumb', error.read_text(encoding='utf-8', errors='replace'))
                else:
                    _fail(photo, 'thumb', _worker_error(scratch))
            except (OSError, ValueError, RuntimeError) as exc:
                _fail(photo, 'thumb', exc)
            changed = True
        if not (ready or failed):
            # A decoder may have exited inside a native library. Give the
            # untouched tail a new worker, without retrying the failed item.
            for remaining in items:
                _thumbnails[remaining['uid']] = None
            break
    if changed:
        redraw()


def _schedule_previews():
    """Keep one slot for pending detail of the current photo without dropping older work."""
    from . import adaptive_preview
    slots = 2 - int(gallery_prefetch.running())
    can_thumbnail = _thumbnails and not any(key[1] == 'thumb' for key in _active)
    if len(_active) >= slots or not (_pending or can_thumbnail):
        return False
    lib = catalog.library(bpy.context)
    active_uid = lib.photos[lib.active_index].uid if 0 <= lib.active_index < len(lib.photos) else None
    # Reader and Developer changes for the active photo still take precedence.
    # A running refinement already occupies its reservation.
    detail = (not bpy.app.background and active_uid is not None
              and adaptive_preview.wants_decode(active_uid) and not developing(active_uid))
    if detail or adaptive_preview.running():
        slots -= 1
    if len(_active) >= slots:
        return detail
    if _pending:
        # A switch promotes both the Reader and its queued Developer recipes.
        # Limit synchronous cache loads as well as concurrent subprocesses.
        now = time.monotonic()
        focused = [key for key in _pending if key[0] == active_uid and key not in _active]
        keys = sorted(focused, key=lambda key: key[1] != "preview") if focused else list(_pending)
        started = 0
        for key in keys:
            if key not in _active and _pending[key] <= now:
                del _pending[key]
                _start_preview(key)
                started += 1
                if len(_active) >= slots or started == 2:
                    break
        # Keep the other slot free if the current recipe is still debouncing.
        if _active and any(key in _pending for key in focused):
            return detail
    if can_thumbnail and len(_active) < slots:
        _schedule_thumbnails()
    return detail


def tick():
    global _idle
    from . import smart_preview
    _idle = False
    _poll_export()
    _reap_workers()
    for key, (process, scratch, req) in list(_active.items()):
        done = process.poll() is not None
        if req['mode'] == 'import_thumbnails':
            _poll_thumbnails(scratch, req['items'], done)
            if done:
                del _active[key]
                scratch.cleanup()
            continue
        # Decoding can overlap compositing. Keep its result until Blender
        # has stopped reading the previous image, including on photo switches.
        if not done or (key[1] != "thumb" and preview_guard.busy()):
            continue
        del _active[key]
        photo = catalog.lookup_photo(bpy.context.scene, key[0])
        node = None
        try:
            if photo:
                node = _developer(key, photo) if key[1] == "developer" else None
                if key[1] == "developer" and node is None:
                    continue
                if process.returncode:
                    if key[1] != "thumb" and req["key"] != catalog.request(photo, "preview", recipe=node)["key"]:
                        continue
                    raise RuntimeError(_worker_error(scratch))
                _applied(photo, req, node)
        except Exception as exc:
            if photo:
                _fail(photo, key[1], exc, node)
        finally:
            scratch.cleanup()
        redraw()
    detail = _schedule_previews()
    analyzing = smart_preview.tick()
    from . import adaptive_preview
    available = len(_active) + int(gallery_prefetch.running()) < 2
    interval = adaptive_preview.tick((detail or not _pending) and available and not analyzing)
    gallery_prefetch.tick(not (_pending or _active or _thumbnails or analyzing or _export))
    if _retiring or _active or _thumbnails or gallery_prefetch.running():
        return min(.04, interval)
    _idle = not (analyzing or _pending or _export)
    return min(interval, .5 if _idle else .12)


def export_status():
    return _summary


def export_running():
    return _export is not None


def export_activity():
    return _export.activity if _export is not None else ""


def export_progress():
    """Return processed and total photos for the running batch."""
    if _export is not None:
        return len(_export.results), _export.total
    return None


def export_details():
    return _details


def failed_export_uids():
    """Only explicit per-photo failures in the current project's last batch."""
    return _failed_export_uids


def _clear_export_report():
    global _summary, _details, _failed_export_uids
    _summary, _details, _failed_export_uids = "", [], frozenset()


def _export_bindings(photos, library):
    """Resolve paths before the snapshot moves, following the selected render graphs."""
    from . import compositor, scene_pipeline
    bindings = {}
    image_sources = {entry.uid for entry in library.photos if catalog.is_raster(entry)}
    def binding(uid):
        if uid not in bindings:
            bindings[uid] = {"source": "", "profiles": {}, "luts": {}}
        return bindings[uid]

    for photo in photos:
        binding(photo.uid)
        for effect, node, parents in scene_pipeline.upstream(photo.scene, mode='RENDER'):
            if node.bl_idname == compositor.READER_TYPE:
                binding(node.photo_uid)
                continue
            if node.bl_idname != compositor.DEVELOPER_TYPE or node.id_data.library:
                continue
            profile = (catalog.has_custom_input(node) and node.profile_path and
                       (not node.profile_blob or node.get("embedded_profile_path") != node.profile_path))
            lut = node.look == "LUT" and node.lut_path and not node.lut_blob
            if not (profile or lut):
                continue
            # A Developer can read a different photo, also through a nested group.
            for _, reader, _ in scene_pipeline.upstream(photo.scene, node.inputs[:1], effect=effect,
                                                        parents=parents, mode='RENDER'):
                if reader.bl_idname == compositor.READER_TYPE:
                    paths = binding(reader.photo_uid)
                    if profile and reader.photo_uid not in image_sources:
                        paths["profiles"][node.instance_uid] = str(catalog.linked_profile(node))
                    if lut:
                        paths["luts"][node.instance_uid] = str(catalog.linked_lut(node))
    for entry in library.photos:
        if entry.uid in bindings and not entry.packed:
            bindings[entry.uid]["source"] = str(catalog.linked_file(entry))
    return bindings


def start_export(context, photos, directory, fmt="", *, output_settings_scene=None, low_memory=False,
                 keep_recovery=False):
    from . import compositor, naming, scene_pipeline
    if _export:
        raise RuntimeError("An export is already running")
    photos = tuple(photos)
    for photo in photos:
        scene = compositor.ensure_photo_scene(context, photo)
        # Auxiliary File Output nodes publish independently of the batch's
        # no-overwrite journal, even when disconnected from the Group Output.
        if keep_recovery and any(scene_pipeline.node_instances(scene, 'CompositorNodeOutputFile', 'RENDER')):
            raise ValueError("Disable Keep Recovery Snapshot or mute custom File Output nodes before export")
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if fmt:
        # Script-only override. Resolve the suffix with Blender without changing
        # the user's compression, bit depth or other dependent settings.
        probe = bpy.data.scenes.new(".Blender Photo Editor Format")
        try:
            probe.render.image_settings.file_format = fmt
            ext = probe.render.file_extension
        finally:
            bpy.data.scenes.remove(probe)
    elif output_settings_scene is not None:
        if output_settings_scene.render.is_movie_format:
            raise ValueError("Choose an image format in the export settings")
        ext = output_settings_scene.render.file_extension
    else:
        ext = {}
        for photo in photos:
            render = photo.scene.render
            if render.is_movie_format:
                raise ValueError(f"Choose an image format in {photo.name}'s output settings")
            ext[photo.uid] = render.file_extension
    library = catalog.library(context)
    overwrite = library.overwrite_exports
    items = naming.export_items(photos, directory, ext, library)
    if not items:
        raise ValueError("Select at least one photo to export")
    bindings = _export_bindings(photos, library)
    request = dict(format_override=fmt, low_memory=low_memory, items=items, bindings=bindings,
                   output_settings_scene=output_settings_scene.name if output_settings_scene else "")
    checkpoint = None
    try:
        with ExitStack() as cleanup:
            if keep_recovery:
                checkpoint = export_recovery.create(cleanup)
            _launch_export(cleanup, directory, request, overwrite, checkpoint)
    except Exception:
        if checkpoint:
            export_recovery.clear(checkpoint)
        raise
    redraw()


def _launch_export(cleanup, directory, request, overwrite, checkpoint, *, resume=False,
                   same_project=True, protected=0):
    global _export, _summary
    scratch = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="BlenderPhotoEditor-export-")))
    folder = checkpoint or scratch
    # Blender remaps paths relative to the snapshot's spelling. macOS often
    # aliases /var to /private/var, while the decoded EXRs use resolved paths.
    snapshot = str(folder.resolve() / "gallery.blend")
    if not resume:
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=snapshot, copy=True, relative_remap=True,
                                                         compress=False):
            raise RuntimeError("Could not save an export snapshot")
        if checkpoint:
            export_recovery.save(checkpoint, directory, request)
    report = export_recovery.new_report(checkpoint) if checkpoint else folder / "report.jsonl"
    # Only the parent can clean up after a killed worker. Keep partial outputs
    # on the destination volume for atomic publication, away from saved files.
    staging = cleanup.enter_context(tempfile.TemporaryDirectory(dir=directory, prefix=".photo-editor-"))
    req = dict(request, mode="export", package=__package__, overwrite=overwrite,
               snapshot=snapshot, report=str(report), staging=staging, scratch=str(scratch),
               keep_recovery=bool(checkpoint))
    # Transient receipts never enter recovery snapshots or project data.
    from . import film_reuse
    if not resume and not req.get('low_memory') and (scans := film_reuse.offers()):
        req['film_scans'] = scans
    proc, proc_dir = _start(req, blender=True)
    cleanup.callback(proc_dir.cleanup)
    total = len(request["items"])
    _export = _ExportJob(proc, proc_dir, cleanup.pop_all(), report, total,
                         checkpoint=checkpoint, same_project=same_project, protected=protected)
    _clear_export_report()
    _summary = f"Exporting 0 / {total}"


def resume_export(key):
    if _export:
        raise RuntimeError("An export is already running")
    with ExitStack() as cleanup:
        folder = export_recovery.claim(cleanup, key)
        request, directory, same_project, protected = export_recovery.remaining(folder)
        _launch_export(cleanup, directory, request, False, folder, resume=True,
                       same_project=same_project, protected=protected)
    redraw()
    return len(request["items"]), protected


def discard_export(key):
    if _export:
        raise RuntimeError("An export is already running")
    with ExitStack() as cleanup:
        folder = export_recovery.claim(cleanup, key)
        export_recovery.retire(folder)
    export_recovery.clear(folder)
    redraw()


def _terminate_worker(proc):
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def release_worker(proc, cleanup, *, keepalive=None, signalled=False):
    """Retain the worker's files, never a Blender data block, until exit."""
    if proc.poll() is None:
        signalled = signalled or any(proc is other for other, *_ in _retiring)
        if bpy.app.background or _shutting_down:
            if signalled:
                proc.wait()
            else:
                _terminate_worker(proc)
        else:
            if not signalled:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            if proc.poll() is None:
                _retiring.append((proc, cleanup, keepalive))
                return
    cleanup()


def _reap_workers(*, shutdown=False):
    for entry in _retiring[:]:
        proc, cleanup, _keepalive = entry
        if proc.poll() is None:
            if not shutdown:
                continue
            proc.wait()
        _retiring.remove(entry)
        try:
            cleanup()
        except OSError as exc:
            print('Could not clear retired photo worker files:', exc)


def _request_stop(job, shutdown):
    proc = job.process
    if shutdown or bpy.app.background:
        _terminate_worker(proc)
        job.stopping = time.monotonic()
        return
    now = time.monotonic()
    try:
        if job.stopping is None:
            job.stopping = now
            proc.terminate()
        elif now - job.stopping >= .5:
            proc.kill()
            job.stopping = float('inf')
    except ProcessLookupError:
        pass


def _poll_export(cancel=False, *, shutdown=False):
    global _export, _summary, _details, _failed_export_uids
    if not _export:
        return
    job = _export
    proc, total = job.process, job.total
    if (cancel or job.stopping is not None) and proc.poll() is None:
        _request_stop(job, shutdown)
    # Keep the staging directory, recovery lock and progress bar until the
    # child exits. Completed files can still be reported after cancellation.
    running = proc.poll() is None
    if not job.report_error:
        try:
            job.read_updates()
        except (OSError, ValueError, TypeError, KeyError) as error:
            job.report_error = str(error) or type(error).__name__
            if running:
                _request_stop(job, shutdown)
                running = proc.poll() is None
    cancelled = job.stopping is not None
    if running and cancelled:
        job.activity = 'Cancelling export'
        if _summary != job.activity:
            _summary = job.activity
            redraw()
        return
    if job.report_error:
        _summary = "Export stopped. Cannot read the progress report."
        _details = [job.report_error]
        _export = None
        try:
            job.cleanup.close()
        except OSError as error:
            _details.append(str(error))
        redraw()
        return
    records = job.results
    prefix = "" if job.same_project else "Previous project · "
    if running:
        label = f"{prefix}Exporting {len(records)} / {total}"
        if job.activity:
            label += f"  ·  {job.activity}"
        if label != _summary:
            _summary = label
            redraw()
        return
    failed = [record for record in records if not record["ok"]]
    if job.same_project:
        _failed_export_uids = frozenset(record["uid"] for record in failed if record.get("uid"))
    _details = [record["name"] + ": " + record["error"] for record in failed]
    _details.extend(record["name"] + ": " + record["warning"] for record in records if record.get("warning"))
    success = len(records) - len(failed)
    if cancelled and len(records) < total:
        _summary = f"Export cancelled. {success} / {total} saved."
    elif len(records) != total or (proc.returncode and not cancelled):
        _summary = f"Export stopped. {success} / {total} saved."
        _details.append(_worker_error(job.worker_dir))
    else:
        _summary = f"Export complete. {success} saved, {len(failed)} failed."
        if len(_details) > len(failed):
            _summary += f" {len(_details) - len(failed)} metadata warnings."
    if job.protected:
        _summary += f" Existing files kept ({job.protected})."
    _summary = prefix + _summary
    _export = None
    complete = job.checkpoint and success == total
    if job.checkpoint and not complete:
        _summary += " Recovery snapshot kept."
    try:
        with job.cleanup:
            if complete:
                export_recovery.retire(job.checkpoint)
        if complete:
            export_recovery.clear(job.checkpoint)
    except (OSError, ValueError) as error:
        # A missing checkpoint or locked staging file must not stop the UI timer.
        _details.append(f"Could not clear export files: {error}")
    redraw()


def cancel_export():
    _poll_export(cancel=True)


def stop_previews(photo_uids=None):
    """Stop thumbnail/develop work for removed photos, or all previews on file load."""
    from . import adaptive_preview
    adaptive_preview.stop(photo_uids)
    gallery_prefetch.stop(photo_uids)
    if photo_uids is None:
        from . import smart_preview
        smart_preview.stop()
        _thumbnails.clear()
    else:
        for uid in photo_uids:
            _thumbnails.pop(uid, None)
    for key in list(_pending):
        if photo_uids is None or key[0] in photo_uids:
            del _pending[key]
    for key, (process, scratch, req) in list(_active.items()):
        if photo_uids is not None:
            if req.get('mode') == 'import_thumbnails':
                remaining = [item['uid'] for item in req['items']]
                if not any(uid in photo_uids for uid in remaining):
                    continue
                for uid in remaining:
                    if uid not in photo_uids:
                        _thumbnails[uid] = None
            elif key[0] not in photo_uids:
                continue
        release_worker(process, scratch.cleanup)
        del _active[key]


@persistent
def _after_load(_):
    # A snapshot can finish after the user opens another project, even one
    # saved from the same Gallery with the same photo identifiers.
    if _export is not None:
        _export.same_project = False
    _clear_export_report()
    export_recovery.entries.cache_clear()
    _initialize_catalog()


def _initialize_catalog():
    stop_previews()
    from . import compositor
    compositor.restore_preview_devices()
    catalog.migrate_apple_inputs()
    catalog.migrate_preview_settings()
    catalog.identify_legacy_caches()
    if bpy.app.background:
        return
    lib = catalog.library(bpy.context)
    for photo in lib.photos:
        thumbnail_later(photo)
    if 0 <= lib.active_index < len(lib.photos):
        photo = lib.photos[lib.active_index]
        if photo.scene:
            preview_later(photo)


def register():
    global _shutting_down
    _shutting_down = False
    bpy.app.handlers.load_post.append(_after_load)
    if not bpy.app.background:
        bpy.app.timers.register(_initialize_catalog, first_interval=0.1)
        bpy.app.timers.register(tick, persistent=True)


def unregister():
    global _shutting_down
    _shutting_down = True
    if bpy.app.timers.is_registered(_initialize_catalog):
        bpy.app.timers.unregister(_initialize_catalog)
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    if _after_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_after_load)
    stop_previews()
    _reap_workers(shutdown=True)
    _poll_export(cancel=True, shutdown=True)
    export_recovery.entries.cache_clear()
    _clear_export_report()
