# SPDX-License-Identifier: GPL-3.0-or-later
"""Check paired beta.11+ preview records without Blender or private originals.

Run python tests/preview_records.py 1.5.0-beta.24 [path/to/candidate.zip].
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


PAINT_PAIR = ('oldpaint0', 'paint1', 'paint2', 'oldpaint3')
CACHE_CASES = ('reuse', 'guards', 'history')
PAINT_TESTS = {'adaptive_preview_ui-' + tag for tag in ('paint', *PAINT_PAIR, *CACHE_CASES)}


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


def check_pinned(records, checks):
    # Rapid arrows can skip cards. The burst is a pass/fail check only.
    expected = {(r['job'], r['platform'], r['test'], r['profile']) for r in checks
                if r['result'] == '0' and ('pinned' in r['test'] or r['test'] in PAINT_TESTS)}
    groups = {}
    for r in records:
        groups.setdefault((r['job'], r['platform'], r['test'], r['version']), []).append(r)
    assert expected == groups.keys(), expected ^ groups.keys()
    for identity in expected:
        rows = groups[identity]
        assert [int(r['round']) for r in rows] == list(range(1, 7))
        for i, r in enumerate(rows):
            assert r['photo'] == ('blue.jpg' if i % 2 == 0 else 'red.jpg')
            assert 0 < float(r['first_s']) <= float(r['aligned_s']) <= float(r['settled_s'])
            assert 0 <= float(r['center_error_px']) < 1
            if r['test'] in PAINT_TESTS:
                if r['paint_s'] == 'unobserved':
                    assert not (r['test'] == 'adaptive_preview_ui-reuse' and i > 0), (identity, r['round'])
                else:
                    assert 0 < float(r['paint_s']) <= float(r['settled_s']) + .001
            else:
                assert not r.get('paint_s')


def check_large(records, checks, candidate, platform):
    rows = [r for r in records if r['platform'] == platform]
    retry = candidate == '1.5.0-beta.23' and platform.startswith('macOS-15.')
    case = 'adaptive_preview_ui-large2' if retry else 'adaptive_preview_ui-large'
    cases = {case}
    if candidate == '1.5.0-beta.24' and platform.startswith('macOS-15.'):
        cases.update(case + str(i) for i in range(1, 4))
    assert {r['test'] for r in rows} == cases
    for name in sorted(cases):
        check_large_process([r for r in rows if r['test'] == name], checks, candidate, platform, name)


def check_large_process(rows, checks, candidate, platform, case):
    assert len(rows) == 4 and len({r['job'] for r in rows}) == 1
    assert any(r['job'] == rows[0]['job'] and r['test'] == case
               and r['profile'] == candidate and r['result'] == '0' for r in checks)
    for i, r in enumerate(rows):
        assert r['version'] == candidate and int(r['round']) == i + 1
        assert (int(r['width']), int(r['height'])) == (6048, 4032)
        assert r['photo'] == ('blue.jpg' if i % 2 == 0 else 'red.jpg')
        assert int(r['checked_draws']) > 0 and 0 <= float(r['center_error_px']) < 1
        assert 0 < float(r['first_s']) <= float(r['aligned_s']) <= float(r['settled_s'])
        assert 0 < float(r['paint_s']) <= float(r['first_s']) + .001
        # Attribute each one-off capture to the first row for its photo.
        if i < 2:
            assert float(r['read_s']) > 0
            assert 0 < int(r['crop_bytes']) == 16 * int(r['crop_width']) * int(r['crop_height']) <= 32 << 20
        else:
            assert not any(r[k] for k in ('crop_width', 'crop_height', 'crop_bytes', 'read_s'))
    print(platform, candidate, case, '24 MP warm paint_s', median(float(r['paint_s']) for r in rows[1:]))


def check_cached_paint(records, baseline, candidate, platform):
    # Summarize only visible warm frames. The first visit, mandatory reuse
    # probe and invalidation checks are separate from the paired measurements.
    groups = {}
    for tag in (*PAINT_PAIR, *CACHE_CASES):
        group = [r for r in records if r['platform'] == platform and r['test'] == 'adaptive_preview_ui-' + tag]
        version = baseline if tag.startswith('old') else candidate
        assert len(group) == 6 and all(r['version'] == version for r in group), (platform, tag)
        groups[tag] = group[1:]
    assert len({r['job'] for tag in PAINT_PAIR for r in groups[tag]}) == 1
    for version in (baseline, candidate):
        warm = [r for tag in PAINT_PAIR for r in groups[tag] if r['version'] == version]
        times = [float(r['paint_s']) for r in warm if r['paint_s'] != 'unobserved']
        print(platform, version, 'warm frames observed', len(times), 'of', len(warm),
              'paint_s', median(times) if times else 'unobserved')
    print(platform, candidate, 'reuse probe paint_s', median(float(r['paint_s']) for r in groups['reuse']))


def check_handoff(data, checks, baseline, candidate, platform):
    def rows(name):
        return [r for r in data[name] if r['platform'] == platform]

    # First visit (round 1) builds a Reader. Keep probe runs and the
    # separate smoke test out of the paired warm comparison.
    paired = [r for r in rows('pinned') if re.fullmatch(r'adaptive_preview_ui-(old)?pinned[0-3]', r['test'])]
    assert len(paired) == 24 and len({r['job'] for r in paired}) == 1
    for i, version in enumerate((baseline, candidate, candidate, baseline)):
        group = [r for r in paired if r['test'].endswith(str(i))]
        assert len(group) == 6 and all(r['version'] == version for r in group)
    for version in (baseline, candidate):
        warm = [r for r in paired if r['version'] == version and int(r['round']) > 1]
        print(platform, version, 'cached switches', len(warm),
              'first_s', median(float(r['first_s']) for r in warm),
              'aligned_s', median(float(r['aligned_s']) for r in warm))
        cases = {(r['job'], r['test']) for r in checks if r['platform'] == platform
                 and r['profile'] == version and r['result'] == '0'}
        samples = [r for r in rows('switch-trace') if r['version'] == version]
        assert sorted(int(r['round']) for r in samples) == list(range(2, 7))
        for r in samples:
            assert (r['job'], r['test']) in cases and r['test'].endswith('pinned-switch')
            post_end = float(r['post_start_ms']) + float(r['post_elapsed_ms'])
            delay = float(r['fit_start_ms']) - post_end
            assert post_end > 0 and delay >= -.011 and abs(delay - float(r['delay_ms'])) < .011
        windows = [r for r in rows('window-read') if r['version'] == version]
        assert len(windows) == 20
        for size in [(3600, 2400), (7008, 1800)]:
            group = [r for r in windows if (int(r['width']), int(r['height'])) == size]
            assert sorted(int(r['round']) for r in group) == list(range(1, 11))
            for r in group:
                assert (r['job'], r['test']) in cases and r['test'].startswith('film_window_read-')
                assert float(r['read_ms']) > 0 and int(r['channels']) == 3


def check_pan_trace(records, checks):
    measured = {(r['job'], r['test'], r['version']) for r in records}
    expected = {(r['job'], r['test'], r['profile']) for r in checks
                if r['result'] == '0' and 'trace' in r['test']}
    assert measured == expected and len(measured) == len(records) > 0
    for r in records:
        assert 0 <= float(r['sent_s']) <= float(r['first_worker_s']) < float(r['first_loaded_s'])
        # The draw time is rounded to milliseconds. The parent and child
        # report absolute event times to the nearest tenth of a millisecond.
        assert float(r['first_loaded_s']) <= float(r['first_drawn_s']) + .001
        assert float(r['first_drawn_s']) <= float(r['moved_s']) + .001
        assert float(r['first_worker_ms']) >= float(r['first_native_ms']) > 0
        assert min(float(r[k]) for k in ('pan_paint_s', 'return_paint_s')) > 0
        if r['pan_source'] == 'viewer':
            continue
        assert r['pan_source'] == 'tile' and r['pan_worker'] in ('shared', 'secondary')
        assert float(r['pan_worker_ms']) >= float(r['pan_native_ms']) > 0
        assert float(r['moved_s']) <= float(r['pan_worker_s']) < float(r['pan_loaded_s'])
        elapsed = float(r['pan_paint_s']) + float(r['moved_s']) - float(r['pan_loaded_s'])
        assert abs(elapsed * 1000 - float(r['load_to_draw_ms'])) < .01
        assert elapsed >= -.0002
        submitted = float(r['offer_s']) - float(r['moved_s'])
        assert abs(submitted * 1000 - float(r['move_to_offer_ms'])) < .01


def check_repeat(rows, installers, versions, host_prefix, candidate):
    """Keep additional hosts separate from the paired main measurements."""
    assert len({r['job'] for r in rows}) == len({r['platform'] for r in rows}) == 1
    assert rows[0]['platform'].startswith(host_prefix)
    assert {int(r['process']) for r in rows} == set(range(1, len(versions) + 1))
    for r in rows:
        version = versions[int(r['process']) - 1]
        assert r['version'] == version and r['installer_sha256'] == installers[version]
        assert r['result'] == '0'
        if version == candidate:
            assert r['context_warning_lines'] == '0'


def check_startup(rows, installers, old, new, main, os_version=26, *, repeat=False):
    order = [old, new, new, old, new, old, old, new] * (4 if repeat else 2 if os_version == 26 else 1)
    check_repeat(rows, installers, order, f'macOS-{os_version}.', new)
    assert len(rows) == len(order)
    for r in rows:
        assert r['test'] == f"jpeg_workflow_render-portrait-cold{int(r['process']) - 1}"
        assert (r['width'], r['height'], r['film'], r['grain'], r['quality']) == (
            '4242', '2828', 'fujifilm_eterna_250', 'Production', '95')
        assert r['icc'] == r['memory_result'] == 'true' and r['empty_mask_skipped'] == 'false'
        assert r['scratch_exr'] == r['loaded_after'] == '0'
        if r['version'] in {'1.5.0-beta.23', '1.5.0-beta.24'}:
            assert r['metal_mode'] in ('0', '1')
        else:
            assert r['metal_mode'] == '0'
        assert 0 <= float(r['film_setup_wait_s']) <= float(r['film_seconds']) < float(r['seconds'])
    first = [r for r in main if r['platform'] == rows[0]['platform']
             and r['subject'] == 'portrait' and r['index'] == '1']
    assert len(first) == 4
    if repeat:
        assert {r['job'] for r in rows}.isdisjoint(r['job'] for r in first)
        scratch = {int(r['scratch_allocated_bytes']) + int(r['scratch_saved_bytes']) for r in first}
        assert len(scratch) == 1
        for r in rows:
            assert r['context_warning_lines'] == r['loaded_decodes'] == '0'
            assert (r['metal_mode'] == '1') == (int(r['scratch_saved_bytes']) > 0)
            assert int(r['scratch_allocated_bytes']) > 0 and int(r['peak_rss_bytes']) > 0
            assert int(r['scratch_allocated_bytes']) + int(r['scratch_saved_bytes']) in scratch
    for key in ('film_sha256', 'mask_sha256', 'sha256'):
        assert re.fullmatch('[0-9a-f]{64}', rows[0][key]) and len({r[key] for r in rows + first}) == 1
    for version in (old, new):
        samples = [r for r in rows if r['version'] == version]
        print('macOS', os_version, version, 'cold portrait', len(samples),
              {k: median(float(r[k]) for r in samples)
               for k in ('seconds', 'retouch_mask', 'film_seconds', 'film_setup_wait_s')})
        if new == '1.5.0-beta.24':
            for key in ('seconds', 'film_seconds'):
                values = [float(r[key]) for r in samples]
                center = median(values)
                print(key, 'MAD', median(abs(t - center) for t in values), 'max', max(values))


def check_revisits(rows, installers, old, new):
    check_repeat(rows, installers, [new, old, old, new, old, new, new, old], 'macOS-15.', new)
    assert len(rows) == 48
    for process in range(1, 9):
        series = [r for r in rows if int(r['process']) == process]
        assert [int(r['round']) for r in series] == list(range(1, 7))
        for i, r in enumerate(series):
            assert r['test'] == f'adaptive_preview_ui-pinned-revisit{process - 1}'
            assert r['photo'] == ('red.jpg' if i % 2 else 'blue.jpg')
            assert 0 < float(r['first_s']) <= float(r['aligned_s']) <= float(r['settled_s'])
            assert 0 <= float(r['center_error_px']) < 1
    for version in (old, new):
        warm = [r for r in rows if r['version'] == version and int(r['round']) > 1]
        print('macOS 15', version, 'extra revisits', len(warm),
              'aligned_s', median(float(r['aligned_s']) for r in warm))


def check_staging(data, checks, installers, baseline, candidate, platforms):
    raw = 'dng-six-node' in data
    macs = {p for p in platforms if p.startswith('macOS-')}
    assert {p.split('-')[1].split('.')[0] for p in macs} == {'15', '26'}
    assert len(platforms) == 3 and len(macs) == 2
    windows, = platforms - macs
    assert windows.startswith('Windows-')
    assert {r['platform'] for r in checks} == platforms
    for name in ('six-node', 'pan-trace', 'large', 'portrait-startup'):
        expected = macs if name in ('large', 'portrait-startup') else platforms
        assert {r['platform'] for r in data[name]} == expected
    for host in platforms:
        runs = [r for r in checks if r['platform'] == host]
        cold = [r for r in data['portrait-startup'] if r['platform'] == host]
        expected = (47 if host in macs else 46) if raw else (41 if host in macs else 52)
        if candidate == '1.5.0-beta.23' and host.startswith('macOS-15.'):
            expected += 4  # Separate 24 MP repeat job, including both timeouts.
        if candidate == '1.5.0-beta.24' and host.startswith('macOS-15.'):
            expected += 3
        assert len(runs) == expected + len(cold)
        assert len({(r['job'], r['test']) for r in runs}) == len(runs)
        new = [r for r in runs if r['profile'] == candidate]
        assert all(r['context_warning_lines'] == '0' for r in new)
        required = {'native_preview', 'focus_cache_limits', 'portrait_mask_export', 'stack_signature',
                    'film_exchange', 'viewer_keep_focus_ui-probe', 'film_tile', 'native_install_smoke',
                    'preview_guard', 'film_interactive', 'adaptive_preview', 'photo_workflow'}
        required.update('adaptive_preview_ui-' + tag for tag in
                        ('reuse', 'burst', 'guards', 'history', 'follow', 'early', 'trace'))
        if raw:
            required.update({'staged_detail', 'adaptive_preview_decode', 'jpeg_workflow_render-dng-1',
                             'adaptive_preview_ui-grainjpeg1'})
        assert required <= {r['test'] for r in new}
        traces = [r for r in data['pan-trace'] if r['platform'] == host]
        assert sorted(r['version'] for r in traces) == sorted((baseline, candidate))
        for r in traces:
            if (host in macs or raw) and r['version'] == candidate:
                assert 0 < float(r['stage_s']) <= float(r['sent_s'])
                # Slow software Vulkan can reach the bounded Reader deadline
                # while the initial crop is still in flight.
                if host in macs:
                    assert float(r['first_drawn_s']) <= float(r['bind_s']) + .001
                else:
                    assert float(r['bind_s']) > float(r['sent_s'])
                assert float(r['bind_s']) <= float(r['adopted_s'])
            else:
                assert not r['stage_s'] and not r['adopted_s']
        if host in macs:
            assert [r['worker_python_calls'] for r in new if r['test'].endswith('-probe')] == ['0']
            check_large(data['large'], checks, candidate, host)
            check_startup(cold, installers, baseline, candidate, data['six-node'], int(host.split('-')[1][:2]))
            assert {(r['job'], r['test'], r['version']) for r in cold} == {
                (r['job'], r['test'], r['profile']) for r in runs if '-portrait-cold' in r['test']}
            for r in cold + [frame for frame in data['six-node'] if frame['subject'] == 'portrait']:
                if r['platform'] == host and r['version'] == candidate:
                    assert r['loaded_decodes'] == '0'
    if raw:
        check_raw(data, checks, platforms, baseline, candidate)
    else:
        check_windows_repeats(data, checks, windows, baseline, candidate)


def check_deadline_probe(rows, baseline, installers):
    """Two diagnostic jobs before beta.23, separate from installed acceptance runs."""
    assert len(rows) == 8 and len({r['job'] for r in rows}) == 2
    assert len({r['installer_sha256'] for r in rows}) == 2
    orders = []
    for job in {r['job'] for r in rows}:
        subset = [r for r in rows if r['job'] == job]
        assert [int(r['process']) for r in subset] == [1, 2, 3, 4]
        orders.append([r['deadline_s'] for r in subset])
        for r in subset:
            if not r['deadline_s']:
                assert r['version'] == baseline and r['installer_sha256'] == installers[baseline]
            else:
                assert r['version'] == '1.5.0-beta.22'
                assert r['installer_sha256'] == 'c320d1f341a13d5c64849c54342bc5e10da2739b23ce2eee6912718c7cb44efa'
            assert 0 < float(r['first_s']) <= float(r['pan_offer_s']) < float(r['settled_s'])
            assert 0 < float(r['bind_s']) < float(r['settled_s'])
            assert min(float(r[k]) for k in ('pan_s', 'return_s')) > 0
    expected = ['', '2.5', '10', '0.2']
    assert sorted(orders) == sorted((expected, expected[::-1]))


def check_dng_input(rows, installers, old, new, main):
    """Check the traced portrait exports on a separate software Vulkan host."""
    paired = new == '1.5.0-beta.24'
    order = [new, old, old, new] if paired else [old, new, new, old, new, old, old, new]
    check_repeat(rows, installers, order, 'Windows-', new)
    assert len(rows) == 8
    name = 'order' if paired else 'input'
    indices = ['1', '2'] if paired else ['1']
    for process in range(1, len(order) + 1):
        assert [r.get('index', '1') for r in rows if int(r['process']) == process] == indices
    for r in rows:
        assert r['test'] == f"jpeg_workflow_render-dng-{name}-{int(r['process']) - 1}"
        assert r['raw_dng'] == r['memory_result'] == 'true' and r['empty_mask_skipped'] == 'false'
        assert r['scratch_exr'] == r['context_warning_lines'] == '0'
        assert 0 < float(r['film_seconds']) < float(r['seconds']) and float(r['film_cpu_seconds']) > 0
    for index in indices:
        traced = [r for r in rows if r.get('index', '1') == index]
        original = [r for r in main if r['platform'] == rows[0]['platform'] and r['index'] == index]
        assert len(original) == 2
        for k in ('blender', 'width', 'height', 'film', 'grain', 'quality'):
            assert len({r[k] for r in traced + original}) == 1
        for k in ('input_sha256', 'settings_sha256', 'film_sha256', 'sha256', 'mask_sha256'):
            samples = traced if k in ('input_sha256', 'settings_sha256') else traced + original
            assert re.fullmatch('[0-9a-f]{64}', traced[0][k]) and len({r[k] for r in samples}) == 1
    for version in (old, new):
        print('Windows DNG repeat', version,
              {k: median(float(r[k]) for r in rows if r['version'] == version)
               for k in ('seconds', 'film_seconds', 'film_cpu_seconds')})


def check_large_retry(rows, installers, old, new, checks):
    """Verify the recorded beta.23 failures, including the two stale Viewer samples."""
    first, *repeated = rows
    assert first['test'] == 'adaptive_preview_ui-large' and first['profile'] == new
    assert first['platform'].startswith('macOS-15.') and len({r['platform'] for r in rows}) == 1
    assert len({r['job'] for r in repeated}) == 1 and first['job'] != repeated[0]['job']
    assert first['suite'] == 'ui' and {r['suite'] for r in repeated} == {'largecheck'}
    assert [r['profile'] for r in repeated] == [new, old, new, new]
    for i, r in enumerate(repeated):
        assert r['test'] == first['test'] + (str(i) if i else '')
    failures = []
    for r, stage in zip(rows, ('3', '2', '', '', '3')):
        matched, = [c for c in checks if (c['job'], c['test']) == (r['job'], r['test'])]
        assert all(r[k] == matched[k] for k in r.keys() & matched.keys())
        assert r['installer_sha256'] == installers[r['profile']] and r['context_warning_lines'] == '0'
        assert r['timeout_round'] == stage and r['result'] == ('-4' if stage else '0')
        if stage:
            assert float(r['seconds']) >= 1200
            assert r['target'] == ('red.jpg' if stage == '2' else 'blue.jpg')
            failures.append((r['job'], r['test'], r['result']))
        else:
            assert not r['target']
        if stage and r is not first:
            assert 0 < float(r['last_idle_s']) < 1200
            red, _, blue, alpha = map(float, r['viewer_rgba'].strip('()').split(','))
            assert alpha > .9 and (blue - red if stage == '2' else red - blue) > .01
        else:
            assert not r['last_idle_s'] and not r['viewer_rgba']
    print('macOS 15 beta.23 failed 3 of 4 large revisits. Only large2 completed all four switches.')
    return failures


def check_raw(data, checks, platforms, baseline, candidate):
    for name in ('dng-six-node', 'jpeg-preview'):
        assert {row['platform'] for row in data[name]} == platforms
    assert all(r['source'] == 'DNG' for r in data['preview'] + data['pan-trace'])
    for host in platforms:
        jpeg = [r for r in data['jpeg-preview'] if r['platform'] == host]
        assert [r['version'] for r in jpeg] == [baseline, candidate]
        for r in jpeg:
            assert r['source'] == 'JPEG' and r['grain'] == 'Production'
            assert 0 < float(r['tile_drawn_s']) < float(r['viewer_detail_s']) < float(r['full_settled_s'])
            assert 0 <= float(r['focus_drift_px']) < 3 and float(r['pan_paint_s']) > 0
        frames = [r for r in data['dng-six-node'] if r['platform'] == host]
        assert len(frames) == 4 and len({r['job'] for r in frames}) == 1
        for n, version in enumerate((baseline, candidate)):
            pair = [r for r in frames if r['version'] == version]
            assert [r['index'] for r in pair] == ['1', '2']
            assert any(r['test'] == f'jpeg_workflow_render-dng-{n}' and r['profile'] == version
                       and r['job'] == pair[0]['job'] and r['result'] == '0' for r in checks)
        for r in frames:
            assert r['subject'] == 'portrait' and r['empty_mask_skipped'] == r['profile_embedded'] == 'false'
            assert r['scratch_exr'] == '0' and r['memory_result'] == 'true' and float(r['seconds']) > 0
            assert (r['width'], r['height'], r['film'], r['grain'], r['quality']) == (
                '4242', '2828', 'fujifilm_eterna_250', 'Production', '95')
        for field in ('mask_sha256', 'film_sha256', 'sha256'):
            a, b, c, d = (r[field] for r in frames)
            assert a == c and b == d and a != b and all(re.fullmatch('[0-9a-f]{64}', h) for h in (a, b))
        if not host.startswith('macOS'):
            continue
        portraits = frames + [r for name in ('six-node', 'portrait-startup') for r in data[name]
                              if r['platform'] == host and r.get('subject', 'portrait') == 'portrait']
        for r in portraits:
            assert r['loaded_decodes'] == r['loaded_after'] == '0'
            assert int(r['scratch_allocated_bytes']) > 0
            assert r['metal_mode'] in ('0', '1')
            assert (int(r['scratch_saved_bytes']) > 0) == (r['metal_mode'] == '1')
            if r['version'] == baseline:
                assert r['metal_mode'] == '0'
        # The recorded paired inputs have identical geometry and Film settings.
        # Check that the reported savings are real allocations avoided.
        assert len({int(r['scratch_allocated_bytes']) + int(r['scratch_saved_bytes']) for r in portraits}) == 1
        print(host, 'protected portraits', sum(r['metal_mode'] == '1' for r in portraits))


def check_windows_repeats(data, checks, windows, old, new):
    # The primary run and each additional Windows host are separate samples.
    primary = [r for r in data['six-node'] if r['platform'] == windows and r['subject'] == 'chart']
    for name, tag, order, repeat in (
            ('chart-order', 'order', [new, old, old, new], 2),
            ('film-input', 'input', [old, new, new, old, new, old, old, new], 1)):
        samples = data[name]
        assert len(samples) == 8 and {r['platform'] for r in samples} == {windows}
        job, = {r['job'] for r in samples}
        for i, version in enumerate(order):
            frames = [r for r in samples if int(r['process']) == i + 1]
            assert [int(r['index']) for r in frames] == list(range(1, repeat + 1))
            assert all(r['version'] == version and r['subject'] == 'chart' and float(r['seconds']) > 0
                       and r['scratch_exr'] == '0' and r['memory_result'] == 'true' for r in frames)
            assert any(r['job'] == job and r['test'] == f'jpeg_workflow_render-{tag}-{i}'
                       and r['profile'] == version and r['result'] == '0' for r in checks)
        for k in ('film_sha256', 'sha256', 'blender', 'film', 'grain', 'quality', 'width', 'height', 'profile_embedded'):
            assert len({r[k] for r in samples + primary}) == 1
        if name == 'film-input':
            for k in ('input_sha256', 'settings_sha256'):
                assert re.fullmatch('[0-9a-f]{64}', samples[0][k]) and len({r[k] for r in samples}) == 1
            assert all(float(r['film_cpu_seconds']) > 0 for r in samples)
        for version in (old, new):
            print(windows, version, name, median(float(r['seconds']) for r in samples if r['version'] == version))


def verify(candidate, archive=None):
    root = Path(__file__).resolve().parents[1] / 'docs' / 'benchmarks'

    def read(name):
        with (root / f'{candidate}-{name}.csv').open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))

    checks = read('checks')
    successful = {(r['job'], r['platform'], r['profile']) for r in checks if r['result'] == '0'}
    raw_timing = candidate in {'1.5.0-beta.23', '1.5.0-beta.24'}
    stage_timing = raw_timing or candidate == '1.5.0-beta.21'
    large_timing = candidate == '1.5.0-beta.20'
    cache_timing = large_timing or candidate == '1.5.0-beta.19'
    focus_timing = cache_timing or candidate == '1.5.0-beta.18'
    pan_timing = stage_timing or focus_timing or candidate == '1.5.0-beta.17'
    bounds_only = pan_timing or candidate in {'1.5.0-beta.14', '1.5.0-beta.15', '1.5.0-beta.16'}
    data = {name: read(name) for name in ('preview', 'six-node')}
    if stage_timing:
        data['portrait-startup'] = read('portrait-startup')
        for name in (('dng-six-node', 'jpeg-preview') if raw_timing else ('chart-order', 'film-input')):
            data[name] = read(name)
    if large_timing or stage_timing:
        data['large'] = read('large')
    if pan_timing:
        data['pan-trace'] = read('pan-trace')
        check_pan_trace(data['pan-trace'], checks)
        if not stage_timing:
            data['pinned'] = read('pinned')
            check_pinned(data['pinned'], checks)
    if focus_timing:
        data.update({name: read(name) for name in ('switch-trace', 'window-read')})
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
    recorded_failures = []
    if candidate == '1.5.0-beta.24':
        check_dng_input(read('dng-order'), installers, baseline, candidate, data['dng-six-node'])
        check_startup(read('portrait-repeat'), installers, baseline, candidate, data['six-node'], repeat=True)
    if candidate == '1.5.0-beta.23':
        check_deadline_probe(read('handoff'), baseline, installers)
        check_dng_input(read('dng-input'), installers, baseline, candidate, data['dng-six-node'])
        recorded_failures = check_large_retry(read('mac-revisit'), installers, baseline, candidate, checks)
        original = read('win-first')
        assert len(original) == 17 and len({r['job'] for r in original}) == 1
        assert [r['test'] for r in original if r['result'] != '0'] == ['viewport_queue']
        rerun = [r for r in checks if r['suite'] == 'pan' and r['platform'].startswith('Windows-')]
        assert len(rerun) == 17 and all(r['result'] == '0' for r in rerun)
        assert [(r['test'], r['profile']) for r in original] == [(r['test'], r['profile']) for r in rerun]
        for r in original[:4]:
            assert r['installer_sha256'] == installers[r['profile']]
            assert 0 < float(r['tile_drawn_s']) < float(r['full_settled_s'])
        print('Earlier Windows queue assertion used the old timeout. Entire pan suite repeated.')
    if large_timing:
        check_startup(read('portrait-startup'), installers, baseline, candidate, data['six-node'])
        check_revisits(read('revisit'), installers, baseline, candidate)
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
        reference_version = {'1.5.0-beta.24': '1.5.0-beta.21', '1.5.0-beta.23': '1.5.0-beta.21',
                             '1.5.0-beta.21': '1.5.0-beta.20', '1.5.0-beta.20': '1.5.0-beta.19',
                             '1.5.0-beta.19': '1.5.0-beta.18', '1.5.0-beta.18': '1.5.0-beta.17',
                             '1.5.0-beta.17': '1.5.0-beta.16'}.get(candidate, '1.5.0-beta.13')
        assert baseline == reference_version
        for job in {r['job'] for r in data['preview']}:
            runs = sorted((r for r in data['preview'] if r['job'] == job), key=lambda r: int(r['process']))
            versions = [r['version'] for r in runs]
            a, b, c, d = versions[:4]
            assert a == d and b == c and a != b
            assert versions[4:] == ([b, a, a, b] if pan_timing and runs[0]['platform'].startswith('macOS') else [])
    if resize_suite:
        check_mixed(data['mixed'], baseline, candidate)
    if 'detail' in data:
        assert len(data['detail']) == sum(r['test'].startswith(('adaptive_preview_ui-detail',
                                                               'adaptive_preview_ui-olddetail'))
                                          and r['result'] == '0' for r in checks)
        check_detail(data['detail'], baseline, candidate)
    platforms = {r['platform'] for r in data['preview']}
    if focus_timing:
        focus_platforms = {r['platform'] for r in data['pinned'] if r['test'].endswith('pinned-switch')}
        assert focus_platforms == platforms
        for host in sorted(focus_platforms):
            required = {'focus_handoff', 'viewer_navigation_ui', 'viewer_keep_focus_ui',
                        'native_install_smoke-headless', 'viewer_keep_focus_ui-probe'}
            if large_timing:
                required.update({'native_preview', 'stack_signature', 'portrait_mask_export',
                                 'adaptive_preview_ui-follow'})
                check_large(data['large'], checks, candidate, host)
                if host.startswith('macOS'):
                    probes = [r['worker_python_calls'] for r in checks if r['platform'] == host
                              and r['profile'] == candidate and r['test'] == 'viewer_keep_focus_ui-probe']
                    assert probes == ['0'], probes
            if cache_timing:
                required.update({'adaptive_preview_ui-burst', 'adaptive_preview_ui-sequence', 'focus_cache_limits'})
                check_cached_paint(data['pinned'], baseline, candidate, host)
            else:
                required.add('adaptive_preview_ui-paint')
            assert required <= {r['test'] for r in checks if r['platform'] == host
                                and r['profile'] == candidate and r['result'] == '0'}
            check_handoff(data, checks, baseline, candidate, host)
        assert platforms == {r['platform'] for r in data['six-node']} == {r['platform'] for r in data['pan-trace']}
    if stage_timing:
        check_staging(data, checks, installers, baseline, candidate, platforms)
    elif large_timing:
        assert {r['platform'] for r in data['large']} == platforms
        assert sorted(p.split('-')[0] for p in platforms) == ['Windows', 'macOS', 'macOS']
        assert {p.partition('-')[2].partition('.')[0] for p in platforms if p.startswith('macOS-')} == {'15', '26'}
        assert {r['platform'] for r in checks} == platforms
        assert all(r['context_warning_lines'] == '0' for r in checks if r['profile'] == candidate)
        for host in platforms:
            for version, count in ((baseline, 16), (candidate, 45)):
                cases = [r['test'] for r in checks if r['platform'] == host and r['profile'] == version]
                assert len(set(cases)) == len(cases) == count, (host, version)
    else:
        assert sorted(p.split('-')[0] for p in platforms) == ['Windows', 'macOS'], 'Incomplete platform coverage'
    for platform in sorted(platforms):
        reference = {}
        for version in (baseline, candidate):
            def rows(name):
                return [r for r in data[name] if r['platform'] == platform and r['version'] == version]

            if pan_timing:
                assert rows('pan-trace')
                if version == candidate:
                    required = {'focus_zoom_ui', 'viewport_queue', 'adaptive_preview_ui-pinned',
                                'adaptive_preview_ui-rapid', 'adaptive_preview_ui-cache', 'preview_crash_stress-stress'}
                    if focus_timing:
                        required.add('native_install_smoke')
                    assert required <= {r['test'] for r in checks if r['platform'] == platform
                                        and r['profile'] == version and r['result'] == '0'}
            cases = [('Production', 'pan_paint_s' if pan_timing else 'pan_new_s')]
            if bounds_only:
                count = 4 if pan_timing or platform.startswith('Windows') else 2
                assert len(rows('preview')) == count
                assert len({r['job'] for r in rows('preview')}) == (2 if platform.startswith('Windows') else 1)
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
                    if pan_timing:
                        assert 0 < float(r['pan_paint_s']) <= float(r['pan_new_s']) + .0001
                        assert 0 < float(r['return_paint_s']) <= float(r['pan_back_s']) + .0001
                fields = ['tile_drawn_s', metric]
                if pan_timing:
                    fields.append('return_paint_s')
                fields.append('full_settled_s')
                print(platform, version, grain, *(f'{k} {median(float(r[k]) for r in batch):.4f}' for k in fields))

            if resize_suite and version == candidate:
                check_geometry(rows('geometry'))
            if not bounds_only:
                pinned = 6 if version == candidate or baseline != '1.5.0-beta.10' else 0
                check_browse(rows('browse'), pinned, resize_suite)

            frames = rows('six-node')
            assert len(frames) == (6 if large_timing or stage_timing else 4)
            if large_timing or stage_timing:
                portraits = [r for r in frames if r['subject'] == 'portrait']
                assert sorted(r['index'] for r in portraits) == ['1', '1', '2', '2']
                assert len({(r['job'], r['process']) for r in portraits}) == 2
                assert all(r['empty_mask_skipped'] == 'false' for r in portraits)
                charts = [r for r in frames if r['subject'] == 'chart']
                assert len({(r['film_sha256'], r['sha256']) for r in charts}) == 1
                for r in frames:
                    assert r['profile_embedded'] == r['memory_result'] == 'true'
                    if platform.startswith('macOS'):
                        assert r['loaded_after'] == '0'
                    assert (r['width'], r['height'], r['film'], r['grain'], r['quality']) == (
                        '4242', '2828', 'fujifilm_eterna_250', 'Production', '95')
                first = [r for r in data['six-node'] if r['platform'] == platform
                         and r['subject'] == 'portrait' and r['index'] == '1']
                assert len({r['job'] for r in first}) == 1
                assert [r['version'] for r in sorted(first, key=lambda r: int(r['process']))] == [
                    candidate, baseline, baseline, candidate]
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
    failures = [(r['job'], r['test'], r['result']) for r in checks if r['result'] != '0']
    warnings = [(r['test'], r['context_warning_lines']) for r in checks if int(r['context_warning_lines'])]
    print('Processes', len(checks), 'passed', len(checks) - len(failures), 'failed', failures, 'context warnings', warnings)
    assert failures == recorded_failures, failures


if __name__ == '__main__':
    verify(*sys.argv[1:])
