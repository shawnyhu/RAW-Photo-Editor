# SPDX-License-Identifier: GPL-3.0-or-later
"""Bundle the independently usable chart comparison tools and generated JPEGs."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://github.com/shawnyhu/RAW-Photo-Editor/blob/codex/viewport-tiles/docs/'


def build(charts, target):
    folder = ROOT / 'docs' / 'benchmarks'
    readme = (folder / 'preview-comparison.md').read_text(encoding='utf-8')
    readme = readme.replace('../development.md#', BASE + 'development.md#')
    evidence = (folder / 'public-preview-evidence.md').read_text(encoding='utf-8')
    evidence = evidence.replace('](preview-comparison.md)', '](README.md)')
    evidence = re.sub(r'\]\(([^/()]+\.csv)\)', r'](' + BASE + r'benchmarks/\1)', evidence)
    files = {
        'README.md': readme.encode(),
        'public-preview-evidence.md': evidence.encode(),
        'measure_preview.py': (ROOT / 'tools' / 'measure_preview.py').read_bytes(),
        'LICENSE': (ROOT / 'LICENSE').read_bytes(),
    }
    for name in ('red.jpg', 'blue.jpg'):
        files[name] = (charts / name).read_bytes()
        if (charts / 'pinned').is_dir():
            files['pinned/' + name] = (charts / 'pinned' / name).read_bytes()
    with ZipFile(target, 'x', compression=ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    with ZipFile(target) as archive:
        if archive.testzip() or any(archive.read(name) != data for name, data in files.items()):
            raise ValueError('Chart kit did not verify')
    print(sha256(target.read_bytes()).hexdigest(), target.name, sep='  ')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('charts', type=Path, help='Directory generated with --charts --pan-grain --oriented')
    parser.add_argument('destination', type=Path, help='A new ZIP file')
    args = parser.parse_args()
    build(args.charts, args.destination)
