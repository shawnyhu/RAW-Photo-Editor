# SPDX-License-Identifier: GPL-3.0-or-later
"""Check paired beta.11+ preview records without Blender or private originals.

Run python tests/preview_records.py 1.5.0-beta.16 [path/to/candidate.zip].
This checks the integrity of the recorded comparison, not the binaries' behavior.
"""
import csv
import hashlib
from pathlib import Path
import re
from statistics import median
import sys


if not __debug__:
    raise RuntimeError('Record checks require Python assertions. Run without -O.')


def check_geometry(batch):
    assert len(batch) == 8
    previous = None
    for r in batch:
        assert int(r['reused']) == int(r['frame'] == previous)
        assert float(r['max_diff']) == 0
        assert re.fullmatch('[0-9a-f]{64}', r['sha256'])
        assert min(float(r[k]) for k in ('session_s', 'fresh_s')) > 0
        previous = r['frame']
    assert batch[0]['sha256'] == batch[5]['sha256']
    assert len({(r['width'], r['height']) for r in batch}) == 6


def check_mixed(mixed, baseline, candidate):
    assert len(mixed) == 10
    reference = {}
    for version in (baseline, candidate):
        frames = [r for r in mixed if r['version'] == version]
        assert [int(r['mode']) for r in frames] == [0, 1, 0, 1, 0]
        for i, r in enumerate(frames, 1):
            assert r['platform'].startswith('macOS') and int(r['index']) == i
            width = int(r['width'])
            assert width == (1536 if i % 2 else 6102)
            assert r['film_sha256'] == r['preview_sha256']
            assert min(float(r[k]) for k in ('preview_seconds', 'export_seconds')) > 0
            pair = (r['film_sha256'], r['sha256'])
            assert all(re.fullmatch('[0-9a-f]{64}', value) for value in pair)
            assert reference.setdefault(width, pair) == pair
            assert int(r['created']) + int(r['reused']) == i
            if version == candidate:
                assert int(r['created']) == 1
            else:
                assert int(r['created']) == i
        assert len({(r['groups'], r['scenes']) for r in frames}) == 1
        assert len({r['images'] for r in frames[1:]}) == 1
    assert reference[1536] != reference[6102]


def check_detail(batch, baseline, candidate):
    for platform in {r['platform'] for r in batch}:
        frames = sorted((r for r in batch if r['platform'] == platform), key=lambda r: int(r['order']))
        assert [r['version'] for r in frames] == [baseline, candidate, candidate, baseline]
        for i, r in enumerate(frames, 1):
            assert int(r['order']) == i and float(r['line_contrast']) > .16
            assert 0 < float(r['tile_s']) < float(r['first_s']) <= float(r['aligned_s']) <= float(r['settled_s'])
            assert 0 <= float(r['center_error_px']) < 1


def check_browse(browse, pinned, resize_suite):
    assert len(browse) == 12 + pinned
    for mode, count in [('browse', 12), ('pinned', pinned)]:
        batch = sorted((r for r in browse if r['mode'] == mode), key=lambda r: int(r['round']))
        assert len(batch) == count
        for i, r in enumerate(batch, 1):
            assert int(r['round']) == i and r['photo'] == ('blue.jpg' if i % 2 else 'red.jpg')
            assert 0 < float(r['first_s']) < float(r['settled_s'])
            if mode == 'pinned':
                assert 0 <= float(r['center_error_px']) < 1
                if resize_suite:
                    assert float(r['first_s']) <= float(r['aligned_s']) <= float(r['settled_s'])


def verify(candidate, archive=None):
    root = Path(__file__).resolve().parents[1] / 'docs' / 'benchmarks'

    def read(name):
        with (root / f'{candidate}-{name}.csv').open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))

    checks = read('checks')
    successful = {(r['job'], r['platform'], r['profile']) for r in checks if r['result'] == '0'}
    bounds_only = candidate in {'1.5.0-beta.14', '1.5.0-beta.15', '1.5.0-beta.16'}
    data = {name: read(name) for name in ('preview', 'six-node')}
    if not bounds_only:
        data.update({name: read(name) for name in ('trace', 'browse')})
    resize_suite = any(r['test'] == 'film_preview_session' for r in checks)
    if resize_suite:
        data.update({name: read(name) for name in ('geometry', 'mixed')})
    if any(r['test'].startswith('adaptive_preview_ui-detail') for r in checks):
        data['detail'] = read('detail')
    if candidate == '1.5.0-beta.16':
        data['support'] = read('support')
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
    if 'support' in data:
        support = data['support']
        assert len(support) == 6 and len({r['job'] for r in support}) == 1
        support_map = {}
        for r in support:
            assert r['platform'].startswith('Windows') and float(r['seconds']) > 0
            assert re.fullmatch('[0-9a-f]{64}', r['sha256'])
            support_map[r['version'], r['mode'], r['blur']] = r['sha256']
        for setting in ('standard', 'extreme'):
            ref = support_map[candidate, 'legacy', setting]
            assert ref == support_map[candidate, 'default', setting]
            assert (ref == support_map[baseline, 'default', setting]) == (setting == 'standard')
    if bounds_only:
        assert baseline == '1.5.0-beta.13'
        for job in {r['job'] for r in data['preview']}:
            runs = sorted((r for r in data['preview'] if r['job'] == job), key=lambda r: int(r['process']))
            a, b, c, d = [r['version'] for r in runs]
            assert a == d and b == c and a != b
    if resize_suite:
        check_mixed(data['mixed'], baseline, candidate)
    if 'detail' in data:
        assert len(data['detail']) == sum(r['test'].startswith(('adaptive_preview_ui-detail',
                                                               'adaptive_preview_ui-olddetail'))
                                          and r['result'] == '0' for r in checks)
        check_detail(data['detail'], baseline, candidate)
    platforms = {r['platform'] for r in data['preview']}
    assert sorted(p.split('-')[0] for p in platforms) == ['Windows', 'macOS']
    for platform in sorted(platforms):
        reference = {}
        for version in (baseline, candidate):
            def rows(name):
                return [r for r in data[name] if r['platform'] == platform and r['version'] == version]

            cases = [('Production', 'pan_new_s')]
            if bounds_only:
                count = 4 if platform.startswith('Windows') else 2
                assert len(rows('preview')) == count
                assert len({r['job'] for r in rows('preview')}) == count // 2
            else:
                count = 2
                assert len(rows('trace')) == 1 and len(rows('preview')) == 4
                cases.append(('off', 'next_first_s'))
            for grain, metric in cases:
                batch = [r for r in rows('preview') if r['grain'] == grain]
                assert len(batch) == count
                for r in batch:
                    assert 0 < float(r['tile_drawn_s']) < float(r['viewer_detail_s']) < float(r['full_settled_s'])
                    assert 0 <= float(r['focus_drift_px']) < 3
                    if bounds_only:
                        assert min(float(r[k]) for k in ('pan_new_s', 'pan_back_s')) > 0
                        assert r['pan_source'] in ('tile', 'viewer') and r['return_source'] in ('tile', 'viewer')
                print(platform, version, grain, *(f'{k} {median(float(r[k]) for r in batch):.4f}'
                                                for k in ('tile_drawn_s', metric, 'full_settled_s')))

            if resize_suite and version == candidate:
                check_geometry(rows('geometry'))
            if not bounds_only:
                pinned = 6 if version == candidate or baseline != '1.5.0-beta.10' else 0
                check_browse(rows('browse'), pinned, resize_suite)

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
