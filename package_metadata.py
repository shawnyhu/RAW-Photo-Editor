"""Restore the already checked Blender and source ZIPs from their Git blobs."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

for filename, digest, prefix, level in (
    ("raw_photo_editor-1.5.1-beta.32.zip", "656fa025152d54b5c8ba8ea37800ffe5d0668894e71686b58658f027e27de01c", "blender_raw", 9),
    ("raw_photo_editor-source-1.5.1-beta.32.zip", "a7fe13d81e1e1075a038075e8a7be61c182b209e98b6ba584e6404cf48eff311", "", 6),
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
