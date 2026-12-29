# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the beta.9 six-card measurements against the shipping ZIP."""
import csv
from hashlib import sha256
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if not __debug__:
    raise RuntimeError('Run without -O')

baseline = '1.5.1-beta.8'
candidate = '1.5.1-beta.9'
hashes = {
    baseline: '5e1c1849735ffb3d172687b6f09f14c4888b9a14bc590c8fdbab63e6f6b19b8c',
    candidate: sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),
}
# Freeze the native libraries, shaders, data and notices from the tested beta.8.
with ZipFile(sys.argv[1]) as archive:
    digest = sha256()
    names = sorted(name for name in archive.namelist() if name.startswith('vendor/spektrafilm/'))
    for name in names:
        digest.update(name.encode() + bytes(1))
        digest.update(sha256(archive.read(name)).digest())
    assert len(names) == 49
    assert digest.hexdigest() == 'b67e4a17bb81b0863090878cdb788844834d98881197c187344767739f5d3d55'

folder = Path(__file__).resolve().parents[1] / 'docs' / 'benchmarks'
with (folder / f'{candidate}-pipeline.csv').open(newline='', encoding='utf-8') as data:
    tests = list(csv.DictReader(data))

for row in tests:
    assert row['installer_sha256'] == hashes[row['version']]
    assert row['exit'] == row['python_context_warnings'] == '0'
    assert row['blender'] == '5.3.1' and float(row['process_s']) > 0

for platform in ('Windows', 'macOS-26'):
    rows = [r for r in tests if r['platform'].startswith(platform)]
    cases = {r['test']: r for r in rows}
    assert len(rows) == len(cases)
    assert {'film_scope', 'retouch_prune', 'levels_reductions', 'auto_level', 'auto_level_black_floor',
            'film_bake_fast', 'film_parallel_preview', 'film_interactive', 'native_scene_pipeline',
            'interactive_workers', 'export_buffer_cleanup', 'staged_detail', 'focus_handoff',
            'film_preview_exr', 'fit_cache', 'viewer_resolution', 'native_install_smoke',
            'adaptive_preview_ui-burst'} <= cases.keys()
    old, new, live = [cases['adaptive_preview_ui-' + tag] for tag in ('base', 'new', 'live')]
    assert old['version'] == baseline and new['version'] == live['version'] == candidate
    assert old['job'] == new['job'] == live['job']
    for sample_key in ('fit_sample', 'native_sample'):
        assert old[sample_key] == new[sample_key] and len(new[sample_key].split(',')) == 4
    for sample in (old, new):
        assert (0 < float(sample['fit_s']) < float(sample['native_request_s'])
                < float(sample['native_ready_s']) < float(sample['native_s']))
        assert 0 < float(sample['native_renderer_s']) < float(sample['native_s'])
    assert 0 < int(new['scope_bytes']) <= 4_000_000
    assert 0 <= float(new['scope_lookup_s']) < float(new['scope_readback_s'])
    assert 0 < float(live['p95_ms']) <= float(live['max_ms'])
    assert float(live['zoom_pan']) > 0 and 0 < float(live['scene_switch']) < float(live['switch_fit_s'])
    kinds = ['identity', 'identity_dng', 'portrait', 'dng']
    assert len(rows) == 37
    kinds.extend(f'portrait_r{i}' for i in range(1, 5))
    for kind in kinds:
        identity = kind.startswith('identity')
        previous, current = [cases[f'jpeg_workflow_render-{kind}-{v}'] for v in (baseline, candidate)]
        assert previous['version'] == baseline and current['version'] == candidate
        assert previous['job'] == current['job']
        for sample in (previous, current):
            assert sample['input'] == ('DNG' if 'dng' in kind else 'JPEG')
            assert sample['width'] == '2304' and sample['height'] == '1536'
            assert sample['film'] == 'fujifilm_eterna_250' and sample['grain'] == 'Production'
            assert 0 < float(sample['film_s']) <= float(sample['render_s'])
            assert (float(sample['mask_s']) == 0.) == identity
            if kind.startswith('portrait_r'):
                total = 0.
                for clock in ('reader_s', 'developer_s', 'mask_s', 'capture_s', 'film_s', 'levels_and_write_s'):
                    assert float(sample[clock]) >= 0, clock
                    total += float(sample[clock])
                assert total <= float(sample['render_s']) + .001, (total, sample)
        assert float(previous['capture_s']) > 0 and (float(current['capture_s']) == 0.) == identity
        fields = ['input_sha256', 'settings_sha256', 'film_sha256', 'jpeg_pixels_sha256']
        if not identity:
            fields.append('mask_sha256')
        for field in fields:
            assert re.fullmatch('[0-9a-f]{64}', current[field]) and current[field] == previous[field], (kind, field)
    print('PASS', platform, len(rows), 'installed processes,', len(kinds), 'matched full six-card exports')
