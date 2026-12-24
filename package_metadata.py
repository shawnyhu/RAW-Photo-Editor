"""Restore the already checked Blender and source ZIPs from their Git blobs."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

for filename, digest, prefix, level in (
    ("raw_photo_editor-1.2.1.zip", "ae19b80d6d16157b15868aaf46ae0b4a321ffb76047a7aab366fa25b427dfe28", "blender_raw", 9),
    ("raw_photo_editor-source-1.2.1.zip", "ac8f078621f5942cd3b6bc31fda6f883ea3d32cb3f3f06df211f801fbc6aa55e", "", 6),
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
