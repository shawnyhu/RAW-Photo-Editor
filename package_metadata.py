"""Restore the already checked Blender and source ZIPs from their Git blobs."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

for filename, digest, prefix, level in (
    ("raw_photo_editor-1.5.0.zip", "37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f", "blender_raw", 9),
    ("raw_photo_editor-source-1.5.0.zip", "b315284b5d8df97462b58808c62960736439b5470d80c8901982b1466be9ac74", "", 6),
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
