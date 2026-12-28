# SPDX-License-Identifier: GPL-3.0-or-later
"""Check paired beta.11+ preview records without Blender or private originals.

Run python tests/preview_records.py 1.5.0-beta.12 [path/to/candidate.zip].
This checks the integrity of the recorded comparison, not the binaries' behavior.
"""
import csv
import hashlib
from pathlib import Path
import re
from statistics import median
import sys


def verify(candidate, archive=None):
    root = Path(__file__).resolve().parents[1] / 'docs' / 'benchmarks'

    def read(name):
        with (root / f'{candidate}-{name}.csv').open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))

    checks = read('checks')
    successful = {(r['job'], r['platform'], r['profile']) for r in checks if r['result'] == '0'}
    data = {name: read(name) for name in ('preview', 'trace', 'browse', 'six-node')}
    installers = {}
    for records in data.values():
        for r in records:
            assert (r['job'], r['platform'], r['version']) in successful, r
            digest = r['installer_sha256']
            assert re.fullmatch('[0-9a-f]{64}', digest)
            assert installers.setdefault(r['version'], digest) == digest
    assert len(set(installers.values())) == len(installers) == 2
    if archive:
        assert hashlib.sha256(Path(archive).read_bytes()).hexdigest() == installers[candidate]
    baseline, = installers.keys() - {candidate}
    platforms = {r['platform'] for r in checks}
    assert sorted(p.split('-')[0] for p in platforms) == ['Windows', 'macOS']
    for platform in sorted(platforms):
        reference = {}
        for version in (baseline, candidate):
            def rows(name):
                return [r for r in data[name] if r['platform'] == platform and r['version'] == version]

            assert len(rows('trace')) == 1
            assert len(rows('preview')) == 4
            for grain, metric in [('off', 'next_first_s'), ('Production', 'pan_new_s')]:
                batch = [r for r in rows('preview') if r['grain'] == grain]
                assert len(batch) == 2
                for r in batch:
                    assert 0 < float(r['tile_drawn_s']) < float(r['viewer_detail_s']) < float(r['full_settled_s'])
                    assert 0 <= float(r['focus_drift_px']) < 3
                print(platform, version, grain, *(f'{k} {median(float(r[k]) for r in batch):.4f}'
                                                for k in ('tile_drawn_s', metric, 'full_settled_s')))

            assert len(rows('browse')) == (18 if version == candidate else 12)
            for mode, count in [('browse', 12), ('pinned', 6 if version == candidate else 0)]:
                batch = sorted((r for r in rows('browse') if r['mode'] == mode), key=lambda r: int(r['round']))
                assert len(batch) == count
                for i, r in enumerate(batch, 1):
                    assert int(r['round']) == i and r['photo'] == ('blue.jpg' if i % 2 else 'red.jpg')
                    assert 0 < float(r['first_s']) < float(r['settled_s'])
                    if mode == 'pinned':
                        assert 0 <= float(r['center_error_px']) < 1

            frames = rows('six-node')
            assert len(frames) == 4
            assert {(r['subject'], r['index']) for r in frames} == {
                (subject, i) for subject in ('chart', 'portrait') for i in ('1', '2')}
            for r in frames:
                assert r['scratch_exr'] == '0' and float(r['seconds']) > 0
                for key in ('film_sha256', 'sha256', 'mask_sha256'):
                    if key == 'mask_sha256' and r['subject'] == 'chart':
                        continue
                    identity = (r['subject'], r['index'], key)
                    assert re.fullmatch('[0-9a-f]{64}', r[key])
                    assert reference.setdefault(identity, r[key]) == r[key], (platform, identity)
    failures = [r['test'] for r in checks if r['result'] != '0']
    warnings = [(r['test'], r['context_warning_lines']) for r in checks if int(r['context_warning_lines'])]
    print('Processes', len(checks), 'failed', failures, 'context warnings', warnings)
    assert not failures, failures


if __name__ == '__main__':
    verify(*sys.argv[1:])
