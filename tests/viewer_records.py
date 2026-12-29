# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the archived Viewer checks and paired render digests against the tested ZIP."""
import csv
import hashlib
from pathlib import Path
import re
import sys

if not __debug__:
    raise RuntimeError('Run without -O')

version = '1.5.1-beta.6'
digests = {version: hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),
           '1.5.0': '37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f'}
archive = Path(__file__).parents[1] / 'docs/benchmarks' / (version + '-viewer.csv')
with archive.open(encoding='utf8', newline='') as stream:
    checks = list(csv.DictReader(stream))
for row in checks:
    assert row['installer_sha256'] == digests[row['version']]
    assert row['exit'] == row['python_context_warnings'] == '0'
    assert float(row['process_s']) > 0 and row['blender'] == '5.3.1'
    if row['fit_native_s']:
        assert row['version'] == version and (row['width'], row['height']) == ('3600', '2400')
        assert 0 < float(row['fit_first_s']) < float(row['reader_native_s']) <= float(row['fit_native_s'])
        assert all(float(row[k]) > 0 for k in ('warm_zoom_s', 'down_native_s', 'up_native_s'))
        assert float(row['native_contrast']) > .16
        assert row['stack_nodes'] == ('2' if 'default' in row['test'] else '6')
        assert row['input'] == ('DNG' if row['test'].endswith('dng') else 'JPEG')

for system in ('Windows', 'macOS-15', 'macOS-26'):
    samples = [r for r in checks if r['platform'].startswith(system)]
    expected = {'viewer_resolution', 'viewer_priority', 'viewer_navigation_ui', 'viewer_keep_focus_ui',
                'focus_zoom_ui', 'adaptive_preview', 'staged_detail', 'gallery_filter_scope',
                'gallery_prefetch', 'native_install_smoke', 'adaptive_preview_ui-burst',
                'adaptive_preview_ui-auto-take-dng', 'adaptive_preview_ui-auto-full'}
    if system != 'Windows':
        expected.add('adaptive_preview_ui-auto-full-dng')
    if system != 'macOS-15':
        expected.update('adaptive_preview_ui-auto-' + suffix for suffix in
                        ('default-jpeg', 'default-dng', 'switch-default-dng'))
    assert {r['test'] for r in samples if r['version'] == version and not r['render_s']} == expected
    timed = {t for t in expected if '-auto-' in t and 'take' not in t and 'switch' not in t}
    assert {r['test'] for r in samples if r['fit_native_s']} == timed
    for kind in ('JPEG', 'DNG'):
        pair = [r for r in samples if r['input'] == kind and r['render_s']]
        assert len(pair) == 2 and pair[0]['job'] == pair[1]['job']
        assert {r['version'] for r in pair} == set(digests)
        for r in pair:
            assert (r['width'], r['height'], r['film'], r['grain'], r['stack_nodes']) == (
                '2304', '1536', 'fujifilm_eterna_250', 'Production', '6')
        for field in ('mask_sha256', 'film_sha256', 'jpeg_pixels_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', pair[0][field]) and pair[0][field] == pair[1][field]
print(f'PASS {len(checks)} processes, including six same-job comparisons on three systems')
