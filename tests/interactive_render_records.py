# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the two installed beta.8 runs and their per-device beta.7 controls."""
import csv
import json
from hashlib import sha256
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if not __debug__:
    raise RuntimeError('Run without -O')

candidate = '1.5.1-beta.8'
baseline = '1.5.1-beta.7'
hashes = {
    candidate: sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),
    baseline: '3987f11ba39d3b40c0a844b459b204be50afe2e2097b07f0d254de79f1bc9eb0',
}
folder = Path(__file__).resolve().parents[1] / 'docs' / 'benchmarks'


def table(kind):
    with (folder / f'{candidate}-{kind}.csv').open(newline='', encoding='utf-8') as data:
        return list(csv.DictReader(data))


def identical(a, b):
    assert a == b and re.fullmatch('[0-9a-f]{64}', a), (a, b)


with ZipFile(sys.argv[1]) as archive:
    profiles = set(json.loads(archive.read('vendor/spektrafilm/stock_defaults.json'))['films'])
    assert len(profiles) == 64

tests, frames = table('interactive'), table('stocks')
assert len(frames) == 138
for case in tests:
    assert case['installer_sha256'] == hashes[case['version']]
    assert case['exit'] == case['python_context_warnings'] == '0'
    assert case['blender'] == '5.3.1' and float(case['process_s']) > 0.

platforms = ['Windows', 'macOS-26']
if any(r['platform'].startswith('macOS-15') for r in tests):
    platforms.append('macOS-15')
for platform in platforms:
    rows = [r for r in tests if r['platform'].startswith(platform)]
    cases = {r['test'].removeprefix('adaptive_preview_ui-'): r for r in rows}
    assert len(rows) == len(cases)
    assert {'export_buffer_cleanup', 'export_failed_selection', 'interactive_workers',
            'film_parallel_preview', 'film_interactive', 'fit_cache', 'viewer_priority',
            'viewer_navigation_ui', 'burst', 'edit', 'base', 'dng', 'large', 'look', 'live'} <= cases.keys()
    assert cases['base']['version'] == baseline and cases['base']['job'] == cases['look']['job']
    for name in ('base', 'dng', 'large', 'look', 'live', 'edit'):
        case = cases[name]
        assert 0 < float(case['p95_ms']) <= float(case['max_ms'])
        assert int(case['over_500ms']) >= 0
        if name not in ('live', 'edit'):
            assert 0 < float(case['fit_s']) <= float(case['native_s'])
            assert 0 < float(case['native_host_bind_result_s']) <= float(case['native_host_finish_s'])
        if name != 'base':
            assert case['version'] == candidate
    live = cases['live']
    assert 0 < float(live['scene_switch']) < float(live['switch_fit_s'])
    assert float(live['zoom_pan']) > 0
    assert cases['large']['promotions'] == '2'
    for name in ('large', 'look'):
        case = cases[name]
        assert int(case['width']) == (4320 if name == 'large' else 3600)
        for i in range(2, 5):
            assert 0 < float(case[f'paint{i}_s']) < float(case[f'native{i}_s'])
    pairs = [('JPEG', '2304', 0), ('DNG', '2304', 0), ('JPEG', '3600', 1)]
    if platform.startswith('macOS') and any(r['suite'] == 'mac-repeat' for r in rows):
        pairs.extend(('JPEG', '3600', i) for i in range(2, 6))
    for kind, width, idx in pairs:
        a, b = [r for r in rows if r['input'] == kind and r['width'] == width and r['render_s']
                and f'-{idx}-' in r['test']]
        assert a['job'] == b['job'] and {a['version'], b['version']} == set(hashes)
        for row in (a, b):
            assert row['film'] == 'fujifilm_eterna_250' and row['grain'] == 'Production'
            assert 0 < float(row['film_s']) < float(row['render_s'])
        for key in ('mask_sha256', 'film_sha256', 'jpeg_pixels_sha256'):
            identical(a[key], b[key])
    if platform == 'Windows':
        for key in ('standard_sha256', 'extreme_sha256'):
            identical(cases['film_vulkan_support-old'][key], cases['film_vulkan_support-new'][key])

    if platform == 'macOS-15':
        print('PASS', platform, len(rows), 'checks and', len(pairs), 'six-card render pairs')
        continue
    stocks = [r for r in frames if r['platform'] == platform]
    assert cases['film_stock_frames-old']['job'] == cases['film_stock_frames-new']['job'] == stocks[0]['job']
    assert {cases['film_stock_frames-' + v]['version'] for v in ('old', 'new')} == set(hashes)
    assert len(stocks) == 69 and len({r['job'] for r in stocks}) == 1
    assert {r['stock'] for r in stocks if r['variant'] == 'standard'} == profiles
    assert {r['variant'] for r in stocks if r['stock'] == 'fujifilm_eterna_250'} == {
        'standard', 'long-tail', 'halation', 'diffusion', 'print', 'no-dir'}
    for row in stocks:
        identical(row['beta7_float_sha256'], row['beta8_float_sha256'])
    print('PASS', platform, len(rows), 'checks, 69 Film cases and', len(pairs), 'six-card render pairs')
