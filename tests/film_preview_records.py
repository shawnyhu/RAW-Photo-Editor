# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the archived Film interaction, six-card timings and matched exports."""
import csv
import hashlib
from pathlib import Path
import re
import sys

if not __debug__:
    raise RuntimeError('Run without -O')

version = '1.5.1-beta.7'
reference = '1.5.1-beta.6'
hashes = {version: hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),
          reference: '6b029612a24925c62a5f521e61f0b4d139d577d832a256183acb175ccab80a2a'}
path = Path(__file__).parents[1] / 'docs/benchmarks' / (version + '-film.csv')
with path.open(encoding='utf8', newline='') as stream:
    checks = list(csv.DictReader(stream))

for row in checks:
    assert row['installer_sha256'] == hashes[row['version']]
    assert row['exit'] == row['python_context_warnings'] == '0'
    assert float(row['process_s']) > 0 and row['blender'] == '5.3.1'
    if row['native_s']:
        assert 0 < float(row['fit_s']) <= float(row['native_s'])
        assert (row['width'], row['height']) == ('3600', '2400')
        assert row['input'] == ('DNG' if row['test'].endswith('-dng') else 'JPEG')
        if row['version'] == version and row['film'] != 'bypass':
            for stage in ('fit', 'native'):
                for key in ('input', 'renderer', 'write'):
                    assert 0 < float(row[f'{stage}_{key}_s']) < float(row[stage + '_s'])

for system in ('Windows', 'macOS-26'):
    samples = [r for r in checks if r['platform'].startswith(system) and not r['tile_request']]
    assert len({r['test'] for r in samples}) == len(samples)
    cases = {r['test'].removeprefix('adaptive_preview_ui-'): r for r in samples}
    assert {'film_draft_source', 'fit_cache', 'adaptive_preview', 'film_interactive',
            'film_parallel_preview', 'focus_handoff', 'film_preview_exr', 'burst',
            'dng', 'base', 'look', 'edit', 'oldedit', 'nofilm', 'nograin'} <= cases.keys()
    assert cases['look']['version'] == version and cases['base']['version'] == reference
    assert cases['look']['job'] == cases['base']['job']
    ablation = cases['new' if system == 'Windows' else 'look']
    assert cases['nograin']['job'] == cases['nofilm']['job'] == ablation['job']
    assert cases['nograin']['grain'] == 'off' and ablation['grain'] == 'Production'
    assert cases['nofilm']['film'] == 'bypass' and not cases['nofilm']['native_renderer_s']
    look = cases['look']
    assert 0 < float(look['next_fit_s']) <= float(look['next_native_s'])
    for n in range(2, 5):
        assert 0 < float(look[f'paint{n}_s']) < float(look[f'native{n}_s'])
    old, new = cases['oldedit'], cases['edit']
    assert old['job'] == new['job'] and old['version'] == reference and new['version'] == version
    assert old['stock'] == new['stock'] == 'kodak_portra_400'
    if system == 'Windows':
        assert 0 < float(new['stock_feedback_s']) < float(new['stock_native_s'])
    else:
        assert new['cancelled'] == 'False' and new['stock_feedback_s'] == new['stock_native_s']
    for kind in ('JPEG', 'DNG'):
        pair = [r for r in samples if r['input'] == kind and r['render_s']]
        assert len(pair) == 2 and pair[0]['job'] == pair[1]['job']
        assert {r['version'] for r in pair} == set(hashes)
        for r in pair:
            assert (r['width'], r['height'], r['film'], r['grain']) == (
                '2304', '1536', 'fujifilm_eterna_250', 'Production')
            for key in ('mask_s', 'capture_s', 'film_s'):
                assert 0 < float(r[key]) < float(r['render_s'])
        for key in ('mask_sha256', 'film_sha256', 'jpeg_pixels_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', pair[0][key]) and pair[0][key] == pair[1][key]

sizes = [r for r in checks if r['tile_request']]
assert len(sizes) == 2 and {r['tile_request'] for r in sizes} == {'default', '912x800'}
assert len({r['job'] for r in sizes}) == 1 and all(r['version'] == version for r in sizes)

# Separate laboratory jobs do not contribute to normal Viewer latency.
with path.with_name(version + '-tiles.csv').open(encoding='utf8', newline='') as stream:
    trials = list(csv.DictReader(stream))
for width, alternate, count in [('2304', '768x768', 4), ('3600', '912x800', 2)]:
    runs = [r for r in trials if r['width'] == width]
    assert len(runs) == count and len({r['job'] for r in runs}) == 1
    assert {r['tile_request'] for r in runs} == {'default', alternate}
    assert all(r['version'] == version and int(r['peak_working_set_bytes']) > 0 for r in runs)
    for key in ('mask_sha256', 'film_sha256', 'jpeg_pixels_sha256'):
        assert re.fullmatch('[0-9a-f]{64}', runs[0][key]) and len({r[key] for r in runs}) == 1

with path.with_name(version + '-vulkan.csv').open(encoding='utf8', newline='') as stream:
    traces = list(csv.DictReader(stream))
large = [r for r in traces if r['width'] == '3600']
assert len(large) == 2 and large[0]['sha256'] == large[1]['sha256']
assert {r['tiles'] for r in large} == {'12', '32'}
for row in traces:
    total = sum(float(row[k + '_ms']) for k in ('filmExposure', 'curveDevelop', 'dir', 'grain', 'printScan'))
    assert 0 < float(row['dir_tail_ms']) <= float(row['dir_ms'])
    assert abs(float(row['dispatch_ms']) - total) < .01
print('PASS', len(checks), 'processes, Fit and native timings, four matched portrait exports and Vulkan diagnostics')
