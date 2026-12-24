"""Use Blender's ZIP entry order, metadata and compression to recover the candidate."""
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile, ZipInfo

with ZipFile("installer.zip", "w") as archive:
    for name, modified, method, attributes in json.loads(Path("candidate.json").read_text()):
        entry = ZipInfo(name, tuple(modified))
        entry.compress_type = method
        entry.external_attr = attributes
        archive.writestr(entry, (Path("blender_raw") / name).read_bytes(), compresslevel=9)
digest = hashlib.sha256(Path("installer.zip").read_bytes()).hexdigest()
print(digest)
assert digest == os.environ["INSTALLER_SHA256"]
