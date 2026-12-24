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

with ZipFile("beta.zip", "w") as archive:
    for name, modified, method, attributes in json.loads(Path("beta.json").read_text()):
        entry = ZipInfo(name, tuple(modified))
        entry.compress_type = method
        entry.external_attr = attributes
        data = (Path("blender_raw") / name).read_bytes()
        if name == "blender_manifest.toml":
            data = data.replace(b'version = "1.3.0"', b'version = "1.3.0-beta.4"')
        archive.writestr(entry, data, compresslevel=9)
digest = hashlib.sha256(Path("beta.zip").read_bytes()).hexdigest()
print(digest)
assert digest == os.environ["BETA_SHA256"]
