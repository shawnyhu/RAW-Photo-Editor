# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the six-card measurements for beta.9 through beta.11 against the tested ZIP."""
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
                    help='Check a single platform during QA. Omit for all target platforms.')
args = parser.parse_args()

with ZipFile(args.installer) as archive:
    candidate = tomllib.loads(archive.read('blender_manifest.toml').decode())['version']
baseline, previous_sha = {
    '1.5.1-beta.9': ('1.5.1-beta.8', '5e1c1849735ffb3d172687b6f09f14c4888b9a14bc590c8fdbab63e6f6b19b8c'),
    '1.5.1-beta.10': ('1.5.1-beta.9', 'f3934d7bc172c50e86dc894d163c6c904ba4acb2714777d58728c590475a40f7'),
    '1.5.1-beta.11': ('1.5.1-beta.10', '60b7416e6c77cb4e537d7d002b3f7c9bdfc720c15509257ae4cc9e3d8348d2c2'),
}[candidate]
check_resident = candidate == '1.5.1-beta.11'
check_reuse = check_resident or candidate == '1.5.1-beta.10'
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

targets = ('Windows', 'macOS-26', 'macOS-15') if check_resident else ('Windows', 'macOS-26')
platforms = (args.platform,) if args.platform else targets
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
    repeat_windows = candidate == '1.5.1-beta.10' and platform == 'Windows'
    assert len(rows) == (46 if check_resident else 41 if repeat_windows else 37)
    if check_resident:
        assert {'film_transport', 'film_exchange', 'viewport_queue', 'viewer_priority'} <= cases.keys()
        new2, old2, live_old, zoom_old, zoom = [
            cases['adaptive_preview_ui-' + tag] for tag in ('new_2', 'base_2', 'live-old', 'zoom-old', 'zoom-new')]
        assert live_old['job'] == live['job'] and live_old['version'] == baseline
        assert zoom['job'] == zoom_old['job'] == new2['job'] == old2['job']
        assert new2['version'] == zoom['version'] == candidate
        assert old2['version'] == zoom_old['version'] == baseline
        for row in (live, live_old):
            assert row['still_rendering_at_keypress'] == 'True'
            assert 0 < float(row['scene_switch']) < float(row['switch_fit_s'])
        for row in (zoom_old, zoom):
            assert row['draw_source'] in ('tile', 'viewer', 'viewer_pixels')
            assert 0 < float(row['drawn_s']) < float(row['process_s'])
            assert 0 <= float(row['handoff_drift_px']) < 3 and float(row['zoom_viewer_s']) > 0.
        # Validate both full float buffers on the same renderer, in both run orders.
        for before, after in ((old, new), (old2, new2)):
            for field in ('native_film_sha256', 'native_viewer_sha256'):
                assert re.fullmatch('[0-9a-f]{64}', before[field])
                assert before[field] == after[field], (platform, field, before['job'])
            for sample in (before, after):
                assert (sample['width'], sample['height']) == ('3600', '2400')
                assert sample['film'] == 'fujifilm_eterna_250' and sample['grain'] == 'Production'
            assert 0 < float(after['reader_start_s']) < float(after['native_request_s'])
            assert 0 < float(after['native_request_s']) < float(after['native_ready_s']) < float(after['native_s'])
            assert int(after['created']) == 1 and int(after['reused']) >= 1
            assert 0 < int(after['rgb_strip_bytes']) <= 16 << 20
            assert after['stored_channels'] == '3' and float(after['verify_s']) > 0.
            area = int(after['width']) * int(after['height'])
            assert 12 * area <= int(after['file_bytes']) < 16 * area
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
