# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate paired installed six-effect exports and context results without Blender."""
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
BASELINE = '1.5.0'


def verify(installer):
    if not __debug__:
        raise RuntimeError('Run this check without -O')
    version = installer.stem.removeprefix('raw_photo_editor-')
    digests = {version: hashlib.sha256(installer.read_bytes()).hexdigest(),
               BASELINE: '37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f'}
    hosts = {}
    builds = defaultdict(set)

    def rows(name):
        path = ROOT / 'docs/benchmarks' / f'{version}-{name}.csv'
        with path.open(newline='', encoding='utf-8') as fp:
            for row in csv.DictReader(fp):
                job, build = row['job'], row['version']
                host = row['platform'], row['blender'], row['suite']
                assert hosts.setdefault(job, host) == host
                assert digests.setdefault(build, row['installer_sha256']) == row['installer_sha256']
                yield job, build, row

    probes = set()
    revisits = Counter()
    failed = []
    expected = Counter()
    for job, build, row in rows('checks'):
        builds[job].add(build)
        case = row['case']
        assert float(row['process_s']) > 0
        if row['result'] != '0':
            # Retain historical failures and distinguish an incomplete UI
            # session from a failed or missing render in the same job.
            failed.append((job, build, case, row['result']))
            assert build != version and case.startswith('adaptive_preview_ui-large'), failed
        elif build == version and case.startswith('adaptive_preview_ui-large'):
            assert int(row['switches']) == 4 and int(row['checked_draws']) >= 4
            revisits[row['platform'].split('.')[0]] += 1
        if build != BASELINE:
            assert row['context_warning_lines'] == '0'
            if '-probe-' in case:
                assert row['worker_python_calls'] == '0'
                if build == version and row['platform'].startswith('Windows'):
                    probes.add(row['blender'])
        if case.startswith('jpeg_workflow_render-'):
            _, kind, pair, _ = case.split('-', 3)
            count = 1 if kind == 'cold' else 2 if row['platform'].startswith('Windows') else 3
            for index in range(1, count + 1):
                expected[job, build, kind, int(pair) + 1, index] += 1
        if case.startswith('metal_grain_parity-'):
            expected[job, build, 'grain'] += 12

    actual = Counter()
    groups = defaultdict(dict)
    tested = defaultdict(Counter)
    group_versions = defaultdict(set)
    for job, build, kind, *_ in expected:
        group_versions[job, kind].add(build)
    for job, build, row in rows('renders'):
        kind, pair, index = row['kind'], int(row['pair']), int(row['index'])
        actual[job, build, kind, pair, index] += 1
        assert row['memory_result'] == 'True' and row['scratch_exr'] == '0'
        assert (row['width'], row['height'], row['quality']) == ('4242', '2828', '95')
        assert row['film'] == 'fujifilm_eterna_250' and row['grain'] == 'Production'
        assert row['raw_dng'] == str(kind == 'dng')
        assert float(row['seconds']) >= float(row['film_seconds']) > 0
        keys = ['film_sha256', 'sha256']
        if kind != 'chart':
            assert row['empty_mask_skipped'] == 'False'
            keys.append('mask_sha256')
        samples = groups[job, kind, pair, index]
        assert build not in samples
        samples[build] = tuple(row[k] for k in keys)
        if build == version:
            system = row['platform'].split('.')[0] if row['platform'].startswith('macOS') else 'Windows'
            tested[system][kind] += 1
    for job, build, row in rows('grain'):
        actual[job, build, 'grain'] += 1
        samples = groups[job, 'grain', row['case']]
        assert build not in samples
        samples[build] = (row['rgba32f_sha256'],)

    assert expected == actual and actual
    for key, samples in groups.items():
        job = key[0]
        versions = group_versions[job, key[1]]
        assert versions <= builds[job]
        assert BASELINE in versions and len(versions) >= 2 and samples.keys() == versions, key
        assert all(re.fullmatch('[0-9a-f]{64}', h) for h in samples[BASELINE])
        assert len(set(samples.values())) == 1, key
    assert {'5.3.0', '5.3.1'} <= probes
    for system in ('Windows', 'macOS-15', 'macOS-26'):
        minimum = 2 if system == 'Windows' else 3
        assert all(tested[system][kind] >= minimum for kind in ('portrait', 'dng', 'chart'))
    assert tested['macOS-26']['cold'] >= 12
    assert revisits['macOS-26'] >= 2 and revisits['macOS-15'] >= 1, revisits
    for result in failed:
        print('Historical incomplete large Viewer check', *result)
    print('PASS', version, 'paired exports and grain cases', len(groups), 'jobs', len(hosts))


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
