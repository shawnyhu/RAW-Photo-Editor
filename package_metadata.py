"""Restore the already checked Blender and source ZIPs from their Git blobs."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

for filename, digest, prefix, level in (
    ("raw_photo_editor-1.4.1.zip", "4e68aefa3761d27c285d9ceb8f6f9669cb147114259db5638e06476f34b150f9", "blender_raw", 9),
    ("raw_photo_editor-source-1.4.1.zip", "b175d9fd4d42920564bd03cc8f93384341c154787293394ed42fe8f5c97c80e5", "", 6),
):
    archive_path = Path("dist") / filename
    archive_path.parent.mkdir(exist_ok=True)
    root = Path("release") / prefix
    metadata = "candidate.json" if prefix else "sources.json"
    with ZipFile(archive_path, "w") as archive:
        for name, modified, method, attributes in json.loads(Path(metadata).read_text()):
            entry = ZipInfo(name, tuple(modified))
            entry.compress_type = method
            entry.external_attr = attributes
            archive.writestr(entry, (root / name).read_bytes(), compresslevel=level)
    actual = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    print(actual, filename)
    assert actual == digest, "Release file differs from the approved ZIP"
    archive_path.with_suffix(".zip.sha256").write_text(f"{actual}  {filename}\n")
