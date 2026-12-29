# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the six-card measurements for beta.9 or beta.10 against the tested ZIP."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
import re
import tomllib
from zipfile import ZipFile

if not __debug__:
    raise RuntimeError('Run without -O')

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('installer', type=Path)
parser.add_argument('--platform', choices=('Windows', 'macOS-26', 'macOS-15'),
                    help='Check a single platform during QA. Omit for both target platforms.')
args = parser.parse_args()

with ZipFile(args.installer) as archive:
    candidate = tomllib.loads(archive.read('blender_manifest.toml').decode())['version']
baseline, previous_sha = {
    '1.5.1-beta.9': ('1.5.1-beta.8', '5e1c1849735ffb3d172687b6f09f14c4888b9a14bc590c8fdbab63e6f6b19b8c'),
    '1.5.1-beta.10': ('1.5.1-beta.9', 'f3934d7bc172c50e86dc894d163c6c904ba4acb2714777d58728c590475a40f7'),
}[candidate]
check_reuse = candidate == '1.5.1-beta.10'
hashes = {baseline: previous_sha, candidate: sha256(args.installer.read_bytes()).hexdigest()}
# Freeze the native libraries, shaders, data and notices from the tested beta.8.
with ZipFile(args.installer) as archive:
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

platforms = (args.platform,) if args.platform else ('Windows', 'macOS-26')
for platform in platforms:
    rows = [r for r in tests if r['platform'].startswith(platform)]
    if not rows:
        raise SystemExit(f'No installed-package measurements for {platform} in the archive')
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
    repeat_windows = check_reuse and platform == 'Windows'
    assert len(rows) == (41 if repeat_windows else 37)
    if repeat_windows:
        repeats = [cases['adaptive_preview_ui-' + tag] for tag in ('new_1', 'base_1', 'base_2', 'new_2')]
        assert [row['version'] for row in repeats] == [candidate, baseline, baseline, candidate]
        assert len({row['job'] for row in repeats}) == 1 and repeats[0]['job'] != new['job']
        for a, b in (repeats[:2], repeats[2:]):
            assert a['fit_sample'] == b['fit_sample'] and a['native_sample'] == b['native_sample']
            for row in (a, b):
                assert (0 < float(row['fit_s']) < float(row['native_request_s'])
                        < float(row['native_ready_s']) < float(row['native_s']))
                assert 0 < float(row['native_renderer_s']) < float(row['native_s'])
    if check_reuse:
        assert {'film_reuse', 'portrait_mask_export', 'retouch_ai', 'film_preview_session',
                'adaptive_preview', 'adaptive_preview_ui-pan-check'} <= cases.keys()
        assert 1 <= int(cases['adaptive_preview_ui-pan-check']['initial_tile_count']) <= 2
        check = cases['film_reuse']
        assert float(check['hash_reference_s']) > 0 and float(check['hash_selected_s']) > 0
        assert check['hash_provider'] == 'system'
        for sample in (new, cases['adaptive_preview_ui-jpeg-reuse'], cases['adaptive_preview_ui-raw-reuse']):
            assert sample['hash_provider'] == check['hash_provider']
            assert 0 < float(sample['hash_s']) <= float(sample['identify_s'])
        for tag, source in (('jpeg-reuse', 'JPEG'), ('raw-reuse', 'DNG')):
            scan = cases['adaptive_preview_ui-' + tag]
            assert scan['version'] == candidate and scan['input'] == source
            assert scan['width'] == '2304' and scan['height'] == '1536'
            assert float(scan['reuse_export_s']) > 0. and float(scan['fresh_export_s']) > 0.
            assert re.fullmatch('[0-9a-f]{64}', scan['fresh_exr_sha256'])
            assert scan['fresh_exr_sha256'] == scan['reuse_exr_sha256']
            if source == 'JPEG':
                outputs = {scan['fresh_exr_sha256']}
                for edit in ('levels', 'ev'):
                    assert float(scan[edit + '_offer_s']) > 0 and float(scan[edit + '_fresh_s']) > 0
                    expected = scan[edit + '_fresh_sha256']
                    assert re.fullmatch('[0-9a-f]{64}', expected)
                    assert expected == scan[edit + '_offer_sha256'] and expected not in outputs
                    outputs.add(expected)
    else:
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
            if check_reuse or kind.startswith('portrait_r'):
                total = 0.
                for clock in ('reader_s', 'developer_s', 'mask_s', 'capture_s', 'film_s', 'levels_and_write_s'):
                    assert float(sample[clock]) >= 0, clock
                    total += float(sample[clock])
                assert total <= float(sample['render_s']) + .001, (total, sample)
        assert (float(previous['capture_s']) == 0.) == (check_reuse and identity)
        assert (float(current['capture_s']) == 0.) == identity
        fields = ['input_sha256', 'settings_sha256', 'film_sha256', 'jpeg_pixels_sha256']
        if not identity:
            fields.append('mask_sha256')
        for field in fields:
            assert re.fullmatch('[0-9a-f]{64}', current[field]) and current[field] == previous[field], (kind, field)
    print('PASS', platform, len(rows), 'installed processes,', len(kinds), 'matched full six-card exports')
