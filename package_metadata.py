"""Restore the already checked Blender and source ZIPs from their Git blobs."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

for filename, digest, prefix, level in (
    ("raw_photo_editor-1.3.0.zip", "bd6742965f5ec9287d24662ecb8090962c32574035de0944dd08f5dc41e7d630", "blender_raw", 9),
    ("raw_photo_editor-source-1.3.0.zip", "5719e81e60144c63a5f549c94cc36f9c9bc3c5a1813611caf6702cf3b6b65794", "", 6),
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
