"""Recover the original Blender ZIP entries byte for byte and verify their hashes."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo
for stem, filename in (('candidate','installer.zip'),('candidate1','first.zip')):
    digest,entries=json.loads(Path(stem+'.json').read_text())
    with ZipFile(filename, "w") as archive:
        for name, modified, method, attributes in entries:
            entry=ZipInfo(name,tuple(modified))
            entry.compress_type=method
            entry.external_attr=attributes
            path=Path('previous')/stem/name
            if stem=='candidate' or not path.is_file():
                path=Path('blender_raw' if stem=='candidate' else 'first/blender_raw')/name
            archive.writestr(entry,path.read_bytes(),compresslevel=9)
    actual=hashlib.sha256(Path(filename).read_bytes()).hexdigest()
    print(filename,actual,flush=True)
    assert actual==digest
