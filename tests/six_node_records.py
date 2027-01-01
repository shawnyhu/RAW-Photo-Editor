# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the six-card measurements for beta.9–12, beta.15–18, beta.20–33 beta.35–40 and beta.43 against the tested ZIP."""
import argparse
import csv
import json
from hashlib import sha256
from itertools import chain
from math import inf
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
    '1.5.1-beta.12': ('1.5.1-beta.11', 'daf2ef7fc3e1940bd9dbbaef7c1a8025b50a34560d656e523d9444b6544f9056'),
    '1.5.1-beta.15': ('1.5.1-beta.12', '29b4ed5e074e168168b23701467958dcef26b3ad80c4876065fd599ef7994d64'),
    '1.5.1-beta.16': ('1.5.1-beta.15', 'dcf2f8b7eefb6dd04b025530a52b49f83c724dd79912bc064f39d147ebb18322'),
    '1.5.1-beta.17': ('1.5.1-beta.16', '8c4cb8df058ba4466d58070b5ee7bec4fd8136260904aaadbe48eb0932679885'),
    '1.5.1-beta.18': ('1.5.1-beta.17', '7c68fc67277936f100d51782f83d2378231a231d1ddbfe297d54d85cbb02a939'),
    '1.5.1-beta.20': ('1.5.1-beta.18', '6ee00c0203875a50adc3f67724339780f741b5a7b01f19dee2002b656dcce871'),
    '1.5.1-beta.21': ('1.5.1-beta.18', '6ee00c0203875a50adc3f67724339780f741b5a7b01f19dee2002b656dcce871'),
    '1.5.1-beta.22': ('1.5.1-beta.21', '53c176cfadef55cc17f0260c2928364a1f6a8b4c1ad23f11a9a07917f79b15fd'),
    '1.5.1-beta.23': ('1.5.1-beta.22', 'be294f0c542e5c9c2e52bab19f99692b4c235e0a278377557b4c95184cb81ce2'),
    '1.5.1-beta.24': ('1.5.1-beta.23', 'e63b8898447d24a7c5858a1b13b111e44f60d857e50393a220666cc68428a5b1'),
    '1.5.1-beta.25': ('1.5.1-beta.24', 'c117df2d5f307f95ace89db78eabce05490615b89a58bec5c6682fc863fd06af'),
    '1.5.1-beta.26': ('1.5.1-beta.25', '0ed8f252663650e721622648da1086c7d2e85eb27c983d0d7d2d744135065d73'),
    '1.5.1-beta.27': ('1.5.1-beta.26', '7f3a2b596f549d5795c437d26f12d16465363ec45f667705dad100229e0cd37b'),
    '1.5.1-beta.28': ('1.5.1-beta.27', '5a6df6825b47aa7e3d32f35364e428ad2ef8bfc065324010ac3e54a4a30af5ac'),
    '1.5.1-beta.29': ('1.5.1-beta.28', '2f56a8d108a0215cdf01dfb595a7e4ce6a4b5c4691de5c1f2ee5022b32a3f692'),
    '1.5.1-beta.30': ('1.5.1-beta.29', 'dd469061b7e9bb02a8e13650d163d411e3892d158439459fe5b0cde9c81cb232'),
    '1.5.1-beta.31': ('1.5.1-beta.30', '9a9eba8c871442ecb2fef50e3480ded64809f40b5a154fc7a2f5c988713bef44'),
    '1.5.1-beta.32': ('1.5.1-beta.31', '1b4041f4490bc53eeb98d7b60b43f9d12870cb65d8c3bf1ade7926764ca0e062'),
    '1.5.1-beta.33': ('1.5.1-beta.32', '656fa025152d54b5c8ba8ea37800ffe5d0668894e71686b58658f027e27de01c'),
    # beta.34 is diagnostic only. It reproduced a duplicate full scan.
    '1.5.1-beta.35': ('1.5.1-beta.33', '20d77055a77a7080607f6f4064bec012ba5744ce0ce45345f83bdd34fd305cd2'),
    '1.5.1-beta.36': ('1.5.1-beta.33', '20d77055a77a7080607f6f4064bec012ba5744ce0ce45345f83bdd34fd305cd2'),
    '1.5.1-beta.37': ('1.5.1-beta.36', '046d9ba2063cf0ffb5123dad1a01875d67b92f047ddc13256f032a68dfc5f73e'),
    '1.5.1-beta.38': ('1.5.1-beta.36', '046d9ba2063cf0ffb5123dad1a01875d67b92f047ddc13256f032a68dfc5f73e'),
    '1.5.1-beta.39': ('1.5.1-beta.36', '046d9ba2063cf0ffb5123dad1a01875d67b92f047ddc13256f032a68dfc5f73e'),
    '1.5.1-beta.40': ('1.5.1-beta.36', '046d9ba2063cf0ffb5123dad1a01875d67b92f047ddc13256f032a68dfc5f73e'),
    '1.5.1-beta.43': ('1.5.1-beta.40', '99b311213d2ae68d3c44101f81681dbea4722c16e8d05ce6eb6ca8b1885f8b9a'),
}[candidate]
check_native = candidate == '1.5.1-beta.43'
check_movement = check_native or candidate in ('1.5.1-beta.37', '1.5.1-beta.38', '1.5.1-beta.39', '1.5.1-beta.40')
check_header = check_movement or candidate == '1.5.1-beta.36'
check_overlay = check_header or candidate == '1.5.1-beta.35'
check_scan = check_overlay or candidate == '1.5.1-beta.33'
check_late = check_scan or candidate == '1.5.1-beta.32'
check_lazy_reader = check_late or candidate == '1.5.1-beta.31'
check_roundtrip = check_lazy_reader or candidate == '1.5.1-beta.30'
check_painted = check_roundtrip or candidate == '1.5.1-beta.29'
check_memory = check_painted or candidate == '1.5.1-beta.28'
check_retry = check_memory or candidate == '1.5.1-beta.27'
check_original = check_retry or candidate == '1.5.1-beta.26'
check_direct = check_original or candidate == '1.5.1-beta.25'
check_geometry = check_direct or candidate in ('1.5.1-beta.23', '1.5.1-beta.24')
check_deferred = check_geometry or candidate == '1.5.1-beta.22'
check_adapter = check_deferred or candidate == '1.5.1-beta.21'
check_overlap = check_adapter or candidate == '1.5.1-beta.20'
check_gallery = check_overlap or candidate == '1.5.1-beta.18'
check_reader = check_gallery or candidate == '1.5.1-beta.17'
check_output = check_reader or candidate == '1.5.1-beta.16'
check_regions = check_output or candidate == '1.5.1-beta.15'
check_schedule = check_regions or candidate == '1.5.1-beta.12'
check_resident = check_schedule or candidate == '1.5.1-beta.11'
check_reuse = check_resident or candidate == '1.5.1-beta.10'
hashes = {baseline: previous_sha, candidate: sha256(args.installer.read_bytes()).hexdigest()}
# Freeze the native libraries, shaders, data and notices for each tested backend.
with ZipFile(args.installer) as archive:
    digest = sha256()
    names = sorted(name for name in archive.namelist() if name.startswith('vendor/spektrafilm/'))
    for name in names:
        digest.update(name.encode() + bytes(1))
        digest.update(sha256(archive.read(name)).digest())
    assert len(names) == 49
    expected = ('c6c9d97511f47764123df6bd70f080179ff1042c63795fedd2957ee79a7be6c3' if check_native
                else 'b67e4a17bb81b0863090878cdb788844834d98881197c187344767739f5d3d55')
    assert digest.hexdigest() == expected

folder = Path(__file__).resolve().parents[1] / 'docs' / 'benchmarks'
with (folder / f'{candidate}-pipeline.csv').open(newline='', encoding='utf-8') as data:
    tests = list(csv.DictReader(data))


def check_installed_process(row):
    assert row['installer_sha256'] == hashes[row['version']]
    assert row['exit'] == row['python_context_warnings'] == '0'
    assert row['blender'] == '5.3.1' and 0 < float(row['process_s']) < inf


for row in tests:
    check_installed_process(row)


def check_switch_output(cases):
    # Two opposite pair orders with a JPEG, then a Bayer DNG. All switch
    # to the same second JPEG immediately after the old crop becomes visible.
    for a, b, source in [('key-old', 'region-key', 'JPEG'), ('key-old2', 'key-new2', 'JPEG'),
                         ('key-old-dng', 'key-new-dng', 'DNG')]:
        before, after = (cases['adaptive_preview_ui-' + name] for name in (a, b))
        assert before['version'] == baseline and after['version'] == candidate
        assert before['job'] == after['job']
        for row in (before, after):
            assert row['input'] == source and row['draw_source'] == 'region' and int(row['region_draws']) > 0
            assert row['cold_processes'] == '0' and not row['handoff_drift_px']
            assert 0 <= float(row['paint_to_key_s']) and 0 < float(row['scene_switch']) < float(row['switch_fit_s'])
            assert 0 < float(row['switch_start_s']) <= float(row['switch_submit_s']) < float(row['switch_bind_s'])
            assert float(row['switch_bind_s']) <= float(row['switch_bound_s']) < float(row['switch_fit_s'])
            assert int(row['switch_prev_pid']) > 0 and int(row['switch_next_pid']) > 0
            assert row['switch_same_process'] == str(row['switch_prev_pid'] == row['switch_next_pid'])
            assert row['switch_killed'] in ('True', 'False') and row['switch_cancelled'] in ('True', 'False')
            assert int(row['switch_width']) > 0 and int(row['switch_height']) > 0
        for field in ('switch_width', 'switch_height', 'switch_film_sha256', 'switch_viewer_sha256'):
            assert before[field] == after[field], (field, a, b)
            if field.endswith('_sha256'):
                assert re.fullmatch('[0-9a-f]{64}', after[field])
        # A warm process alone could hide a device reset. Check both layers.
        assert after['switch_same_process'] == 'True'
        assert after['switch_killed'] == after['switch_cancelled'] == 'False'
        assert after['switch_created'] == '1' and int(after['switch_reused']) >= 2


def check_fit_retests(platform, cases):
    """Preserve original failures separately from the rerun of each affected case."""
    with (folder / f'{candidate}-timeouts.csv').open(newline='', encoding='utf-8') as stream:
        rows = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
    expected = {'Windows': ['large', 'edit'], 'macOS-15': ['new'], 'macOS-26': []}
    assert [r['test'] for r in rows] == ['adaptive_preview_ui-' + tag for tag in expected[platform]]
    for row in rows:
        assert row['installer_sha256'] == hashes[candidate] and row['version'] == candidate
        assert row['wrapper_result'] == '-4' and row['quit'] == '1' and row['python_context_warnings'] == '0'
        assert 0 < float(row['fit_s']) < float(row['native_s']) < 480 < float(row['process_s'])
        retry = cases[row['test']]
        assert row['run'] != retry['run'] and row['job'] != retry['job']
        assert retry['exit'] == '0' and row['installer_sha256'] == retry['installer_sha256']
    if rows:
        print('PASS', platform, len(rows), 'original Fit timeouts recorded and retested')


def check_metal_groups(platform):
    """The experiment ran on the unmodified baseline with both native policies."""
    with (folder / f'{candidate}-metal.csv').open(newline='', encoding='utf-8') as stream:
        samples = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
    assert len(samples) == 24 and len({(r['run'], r['job']) for r in samples}) == 1
    hashes_by_size = {}
    for i, row in enumerate(samples):
        assert row['installer_sha256'] == hashes[baseline] and int(row['order']) == i // 3
        assert row['mode'] == ('32x8' if i // 3 in (1, 2, 4, 7) else 'auto')
        assert row['phase'] == ('fit', 'native', 'repeat')[i % 3]
        assert re.fullmatch('[0-9a-f]{64}', row['digest'])
        assert hashes_by_size.setdefault(row['phase'] == 'fit', row['digest']) == row['digest']
        assert 0 < float(row['seconds']) < inf
        for name in ('gpu_ms', 'command_ms', 'setup_ms'):
            assert 0 <= float(row[name]) < inf
    print('PASS', platform, 'Metal workgroup comparison, 24 native calls')


def check_original_read(row):
    """The overlap marker records a request, not a second Reader or an early bind."""
    start, end = float(row['proxy_submit_s']), float(row['proxy_delivered_s'])
    decode = float(row['reader_start_s'])
    assert 0 < decode < inf and 0 < start < end < inf
    assert int(row['reader_during_proxy']) == int(start <= decode < end)
    # Windows can overlap the first Fit and Reader starting with beta.37.
    windows_control = (row['platform'].startswith('Windows') and not check_native
                       and not (check_movement and row['version'] == candidate))
    if row['version'] == '1.5.1-beta.25' or windows_control:
        assert not row['reader_budget'] and not row['reader_plain_bytes']
        assert row['overlap_count'] == '0'
    assert row['overlap_count'] in ('0', '1')
    if row['overlap_count'] == '1':
        assert float(row['overlap_s']) == decode
        assert row['reader_during_proxy'] == row['overlap_during_proxy'] == '1'
    else:
        assert not row['overlap_s'] and not row['overlap_during_proxy']
    if row['reader_plain_bytes']:
        assert 3600 * 2400 * 12 <= int(row['reader_plain_bytes']) <= int(row['reader_budget']) <= 400 << 20
    if 'from_selection_detail_s' in row:
        for target, offset in (('detail', 'drawn_s'), ('native', 'zoom_viewer_s')):
            total = float(row['trigger_elapsed']) + float(row[offset])
            assert abs(float(row[f'from_selection_{target}_s']) - total) < .00001


def check_session(row):
    if check_original:
        check_original_read(row)
    assert row['session_kind'] in ('direct', 'blender') and int(row['session_count']) >= 1
    assert 0 <= float(row['session_s']) < inf
    assert 0 < float(row['proxy_submit_s']) < float(row['proxy_delivered_s']) < inf
    current = check_original or row['version'] == candidate
    assert row['session_kind'] == ('direct' if current else 'blender')
    if row.get('post_committed'):
        assert current and row['post_painted'] == '1'
        assert row['post_committed'] in ('1', '0') and 0 <= float(row['post_duration_s']) < inf
    for prefix in ('fit_', 'native_'):
        if not current or row['platform'].startswith('Windows'):
            assert not row.get(prefix + 'metal_command_ms')
            continue
        for key in ('command_ms', 'gpu_ms', 'setup_ms', 'mode', 'scratch_saved_bytes', 'scratch_allocated_bytes'):
            assert 0 <= float(row[prefix + 'metal_' + key]) < inf, (prefix, key)


def check_cached_draw(row):
    if not check_direct and candidate != '1.5.1-beta.24':
        return
    assert row['return_deferred'] in ('0', '1') and row['return_composite'] in ('0', '1')
    if row['version'] == '1.5.1-beta.23':
        assert row['return_deferred'] == '0'
    offered, positioned, started = (float(row['return_' + k + '_s']) for k in ('offered', 'position', 'draw'))
    assert 0 < offered <= positioned <= started <= float(row['cache_draw_s']) < inf


def check_return(cases):
    assert cases['cache_buffers']['version'] == candidate
    tags = ['light-old', 'light-new', 'light-new2', 'light-old2', 'trace-old', 'trace-new']
    visits = [cases['adaptive_preview_ui-' + tag] for tag in tags]
    assert len({row['job'] for row in visits}) == 1
    for tag, row in zip(tags, visits):
        assert row['version'] == (baseline if 'old' in tag else candidate)
        assert row['film'] == 'fujifilm_eterna_250' and row['grain'] == 'Production'
        assert (row['width'], row['height']) == ('3600', '2400')
        assert row['return_film'] == row['return_fit'] == 'True'
        assert row['return_reader'] in ('True', 'False')
        for path in ('open_photo', 'set_dimensions'):
            assert int(row[path + '_calls']) > 0 and float(row[path + '_ms']) >= 0
        assert 0 < float(row['p95_ms']) <= float(row['max_ms'])
        assert 0 <= float(row['handoff_drift_px']) < 3
        passive = tag.startswith('light')
        finish = float(row['return_ready_s' if passive else 'switch_fit_s'])
        check_cached_draw(row)
        assert 0 < float(row['cache_draw_s']) < finish < float(row['process_s'])
        if passive:
            assert int(row['read_count']) == float(row['max_read_ms']) == 0
            assert not row['switch_fit_s'] and not row['zoom_viewer_s']
            assert abs(float(row['max_no_read_ms']) - float(row['max_ms'])) < .1
            assert float(row['drawn_s'] or row['zoom_ready_s']) > 0
            for field in ('passive_film_sha256', 'passive_viewer_sha256'):
                assert re.fullmatch('[0-9a-f]{64}', row[field])
                assert row[field] == visits[0][field], (tag, field)
        else:
            assert int(row['read_count']) > 0 and float(row['max_read_ms']) > 0
            assert not row['return_ready_s'] and float(row['zoom_viewer_s']) > 0


def check_gallery_visits(cases):
    for tag in ('look', 'large'):
        row = cases['adaptive_preview_ui-' + tag]
        assert row['version'] == candidate
        for i in range(2, 5):
            assert 0 < float(row[f'paint{i}_s']) < float(row[f'native{i}_s'])
    assert cases['adaptive_preview_ui-large']['promotions'] == '2'
    for tag in ('light-old', 'light-new', 'light-new2', 'light-old2', 'trace-old', 'trace-new'):
        row = cases['adaptive_preview_ui-' + tag]
        assert int(row['read_small_calls']) >= 0 and float(row['read_small_ms']) >= 0
        assert 0 <= int(row['gallery_reused']) <= int(row['reuse_thumbnail_calls'])
        if not check_overlap and row['version'] == baseline:
            assert row['gallery_reused'] == '0'
        if row['gallery_reused'] != '0':
            assert row['read_small_calls'] == '0' and float(row['read_small_ms']) == 0
            assert check_overlap or row['version'] == candidate
    assert any(cases['adaptive_preview_ui-light-' + tag]['gallery_reused'] == '1'
               for tag in ('new', 'new2'))


def check_preview_gaps(platform, *, passive=False):
    """Separate UI heartbeat gaps from the cost of the probe's pixel checks."""
    with (folder / f'{candidate}-gaps.csv').open(newline='', encoding='utf-8') as data:
        mode = 'passive' if passive else 'sample'
        rows = [r for r in csv.DictReader(data) if r['platform'].startswith(platform) and r['mode'] == mode]
    order = ('base', 'new', 'new_2', 'base_2') if passive else (
        'base', 'new', 'zoom-new', 'zoom-old', 'new_2', 'base_2', 'zoom-old2', 'zoom-new2')
    assert [r['test'].removeprefix('adaptive_preview_ui-') for r in rows] == list(order)
    assert len({r['job'] for r in rows}) == 1
    for tag, row in zip(order, rows):
        version = baseline if 'base' in tag or 'old' in tag else candidate
        assert row['version'] == version and row['installer_sha256'] == hashes[version]
        assert row['blender'] == '5.3.1' and row['exit'] == row['python_context_warnings'] == '0'
        assert 0 < float(row['p95_ms']) <= float(row['max_ms'])
        assert 0 <= float(row['max_no_probe_ms']) <= float(row['max_no_read_ms']) <= float(row['max_ms']) + .06
        assert 0 <= int(row['busy']) <= int(row['samples'])
        if passive:
            assert row['digest_count'] == row['read_count'] == '0'
            assert 0 < float(row['fit_ready_s']) < float(row['native_ready_s']) < float(row['process_s'])
            assert row['deferred'] == str(version == candidate)
        else:
            assert int(row['digest_count']) and int(row['read_count'])
        if row['deferred'] == 'True':
            assert platform.startswith('macOS') and version == candidate and row['busy'] == '0'
    for before, after in zip(rows[::2], rows[1::2]):
        for field in ('film_sha256', 'viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', before[field]) and before[field] == after[field]
    print('PASS', platform, mode, len(rows), 'heartbeat traces, Film and Viewer matched')


def check_idle_previews(cases):
    """Check actual POST_PIXEL draws and passive probes in both install orders."""
    prefix = 'adaptive_preview_ui-idle-'
    visits = [row for name, row in cases.items() if name.startswith(prefix)]
    assert [row['test'].removeprefix(prefix) for row in visits] == ['old', 'new', 'new2', 'old2']
    assert [row['version'] for row in visits] == [baseline, candidate, candidate, baseline]
    controls = [] if check_retry else [cases[name] for name in ('preview_view_ui', 'viewer_keep_focus_ui')]
    assert all(row['version'] == candidate for row in controls)
    assert visits[0]['job'] and len({row['job'] for row in visits + controls}) == 1
    for row in visits:
        name = row['test']
        assert (row['input'], row['width'], row['height']) == ('JPEG', '3600', '2400'), name
        assert row['film'] == 'fujifilm_eterna_250' and row['grain'] == 'Production', name
        assert row['read_count'] == row['digest_count'] == '0', name
        fit, full = float(row['fit_ready_s']), float(row['full_ready_s'])
        assert 0 < fit < full < float(row['process_s']), name
        # Readiness is logged at millisecond precision. A matching frame
        # must have been drawn already when the timer observes that state.
        assert 0 < float(row['fit_draw_s']) <= fit + .001, name
        assert fit < float(row['full_draw_s']) <= full + .001, name
        assert int(row['geo_calls']) > 0 and 0 <= float(row['geo_max_ms']) < inf, name
        # Only beta.22 predates the instrumented Viewer size fallback.
        assert row['geo_fallback'] == ('NA' if row['version'] == '1.5.1-beta.22' else '0'), name
        assert 0 < float(row['p95_ms']) <= float(row['max_ms']) < inf, name
    for left, right in (visits[:2], visits[2:]):
        for field in ('passive_film_sha256', 'passive_viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', left[field]) and left[field] == right[field], (left['test'], field)


def check_reader_trial():
    """Same installer in both arms. Only the idle timing probe primes the Reader."""
    with (folder / f'{candidate}-idle.csv').open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 8 and len({(r['run'], r['job']) for r in rows}) == 1
    for row in rows:
        assert row['platform'].startswith('macOS-26') and row['blender'] == '5.3.1'
        assert row['version'] == candidate and row['installer_sha256'] == hashes[candidate]
        assert row['exit'] == row['python_context_warnings'] == row['read_count'] == row['digest_count'] == '0'
        assert (row['width'], row['height']) == ('3600', '2400')
        assert .75 <= float(row['after_claim_s']) < float(row['native_draw_s'])
        assert 0 < float(row['fit_draw_s']) < float(row['native_draw_s']) < inf
        assert 0 < float(row['p95_ms']) <= float(row['max_ms']) < inf
        assert 0 <= float(row['reader_preload_ms']) < inf
        assert (float(row['reader_preload_ms']) > 0) == (row['mode'] == 'idle')
        assert all(0 < float(row[k]) < inf for k in ('reader_commit_ms', 'film_commit_ms', 'renderer_s'))
    for source in ('JPEG', 'DNG'):
        group = [row for row in rows if row['input'] == source]
        assert [int(r['order']) for r in group] == list(range(4))
        assert [r['mode'] for r in group] == ['normal', 'idle', 'idle', 'normal']
        for key in ('film_sha256', 'viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', group[0][key]) and len({r[key] for r in group}) == 1
    print('PASS macOS-26 Reader loading trial, 8 separate installed processes')


def check_retest():
    """Keep the repeat measurement separate from the original regression."""
    with (folder / f'{candidate}-retest.csv').open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 8 and len({(r['run'], r['job']) for r in rows}) == 1
    for test in ('dng', 'return'):
        group = [r for r in rows if r['test'] == test]
        assert [int(r['order']) for r in group] == list(range(4))
        assert [r['version'] for r in group] == [candidate, baseline, baseline, candidate]
        for row in group:
            assert row['platform'].startswith('macOS-26') and row['blender'] == '5.3.1'
            assert row['installer_sha256'] == hashes[row['version']]
            assert row['exit'] == row['python_context_warnings'] == '0'
            assert (row['width'], row['height']) == ('3600', '2400')
            assert 0 <= float(row['handoff_drift_px']) < 3
            if test == 'dng':
                if check_original:
                    check_original_read(row)
                assert row['draw_source'] == 'region'
                assert 0 < float(row['drawn_s']) < float(row['zoom_viewer_s']) < inf
                assert 0 < float(row['renderer_s']) < inf
            else:
                assert row['cached_reader'] == row['cached_film'] == row['cached_fit'] == 'True'
                check_cached_draw(row)
                assert 0 < float(row['cache_draw_s']) < float(row['return_ready_s']) < inf
        for a, b in (group[:2], group[2:]):
            for key in ('film_sha256', 'viewer_sha256'):
                assert re.fullmatch('[0-9a-f]{64}', a[key]) and a[key] == b[key]
    print('PASS macOS-26 DNG zoom and cached returns, 4 additional pairs')


def check_dng_blocks(suffix='dng'):
    """Isolate DNG zoom from the edit and JPEG return workload."""
    trial = suffix in {'trial', 'draw'}
    with (folder / f'{candidate}-{suffix}.csv').open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 8 and len({(r['run'], r['job']) for r in rows}) == 1
    order = [0, 1, 1, 0, 1, 0, 0, 1]
    if trial:
        assert all(r['version'] == candidate for r in rows)
        assert [int(r['overlap']) for r in rows] == order
    else:
        assert [r['version'] for r in rows] == [candidate if i else baseline for i in order]
    for index, row in enumerate(rows):
        if check_direct:
            check_session(row)
        if trial:
            assert 0 < float(row['decode_start_s']) <= float(row['trigger_elapsed'])
            if order[index]:
                assert float(row['proxy_submit_s']) <= float(row['decode_start_s']) < float(row['proxy_delivered_s'])
        if suffix == 'draw':
            counts = []
            for stage in ('pre_to_post_view', 'post_view_to_pixel'):
                counts.append(int(row[stage + '_count']))
                assert 0 <= float(row[stage + '_max_ms']) < inf
            assert counts[0] > 0 and counts[0] == counts[1]
        assert int(row['order']) == index and row['test'] == 'dng'
        assert row['platform'].startswith('macOS-26') and row['blender'] == '5.3.1'
        assert row['installer_sha256'] == hashes[row['version']]
        assert row['exit'] == row['python_context_warnings'] == '0'
        assert (row['width'], row['height']) == ('3600', '2400')
        assert 0 <= float(row['handoff_drift_px']) < 3 and row['draw_source'] == 'region'
        assert 0 < float(row['drawn_s']) < float(row['zoom_viewer_s']) < inf
        assert 0 < float(row['p95_ms']) <= float(row['max_ms']) < inf
        assert 0 < float(row['max_no_probe_ms']) <= float(row['max_no_read_ms']) <= float(row['max_ms']) + .1
        assert row['gap_phase'] and row['gap_next'] and int(row['gap_paints']) >= 0
        assert {row['gap_busy_start'], row['gap_busy_end']} <= {'True', 'False'}
        overlap = json.loads(row['gap_overlap_ms'])
        assert isinstance(overlap, dict) and not {'probe_read', 'probe_digest'}.intersection(overlap)
        for key in ('trigger_elapsed', 'proxy_renderer_s', 'renderer_s', 'region_s', 'contrast',
                    'input_s', 'identify_s', 'write_s', 'verify_s', 'max_no_read_ms'):
            assert 0 < float(row[key]) < inf, (index, key)
        for key in ('film_sha256', 'viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', row[key]) and rows[index ^ 1][key] == row[key]
    print('PASS macOS-26', suffix, 'in two balanced DNG blocks, 4 additional pairs')


def deferred_handoff(row, software):
    # Metal uses deferred submission from beta.22 onward, including
    # both versions in the beta.23 and later archives. Windows here uses llvmpipe.
    return check_deferred and not software and (check_geometry or row['version'] == candidate)


def check_deferred_records(cases, software):
    for name, row in cases.items():
        # Reader binding can now occur after dispatch. Use the beginning of
        # refinement as the shared origin for both versions and both paths.
        start = row['defer_start'] or row['refine_start']
        if start and row['native_request_s']:
            elapsed = 1000 * (float(row['native_request_s']) - float(start))
            assert float(row['native_from_refine_ms']) == round(elapsed, 4), name
        else:
            assert not row['native_from_refine_ms'], name
        assert bool(row['defer_start']) == bool(row['defer_end']), name
        if row['defer_start']:
            assert deferred_handoff(row, software) and not row['serial_reader'], name
            assert not any(row[k] for k in ('refine_start', 'refine_end', 'refine_launched',
                                            'native_dispatch_gap_ms')), name
            assert 0 < float(start) <= float(row['native_request_s']) <= float(row['defer_end']), name
        if name.startswith(('adaptive_preview_ui-earlykey-', 'adaptive_preview_ui-live')):
            assert 0 < float(row['switch_request_s']) < float(row['switch_fit_s']), name
        if row['composite_samples'] or row['composite_busy']:
            assert 0 <= int(row['composite_busy']) <= int(row['composite_samples']), name

    edit = cases['adaptive_preview_ui-edit']
    assert edit['version'] == candidate and edit['input'] == 'JPEG'
    assert edit['film'] == 'fujifilm_eterna_250' and edit['stock'] == 'kodak_portra_400'
    assert (edit['width'], edit['height'], edit['grain']) == ('2304', '1536', 'Production')
    assert edit['stock_cancelled'] in ('True', 'False')
    feedback, native = float(edit['stock_feedback_s']), float(edit['stock_native_s'])
    assert 0 < feedback <= native < float(edit['process_s'])
    if software:
        assert feedback < native  # Temporary draft of the changed stock.
    else:
        assert feedback == native and edit['stock_cancelled'] == 'False'


def check_native_overlap(cases):
    scope = cases['film_scope']
    # These particular Windows runs report llvmpipe. Real hardware Vulkan
    # adapters have the same overlap policy as Metal.
    software = scope['platform'].startswith('Windows')
    no_overlap = check_geometry or (check_adapter and software)
    if check_deferred:
        check_deferred_records(cases, software)
    assert scope['scope_hash_provider'] == 'system'
    assert int(scope['scope_hash_bytes']) == 4_000_012 and int(scope['scope_hash_trials']) == 4
    assert all(float(scope['scope_hash_' + method + '_ms']) > 0 for method in ('selected', 'reference'))
    # Controlled races exercise the fallback. Exclude them from normal timing comparisons.
    for name, row in cases.items():
        if name.startswith('adaptive_preview_ui-'):
            tag = name.removeprefix('adaptive_preview_ui-')
            serial = tag.startswith(('learn', 'trace-', 'light-', 'key-', 'region')) and 'ref' not in tag
            assert row['serial_reader'] == ('True' if serial else ''), name
            if no_overlap:
                assert row['refine_launched'] != 'True' and row['offer_busy'] != 'True', name

    for suffix in ('', '2'):
        before, after = (cases['adaptive_preview_ui-earlykey-' + tag + suffix] for tag in ('old', 'new'))
        assert before['job'] == after['job'] and before['version'] == baseline and after['version'] == candidate
        for row in (before, after):
            # An early switch can retire a deferred scan before any Reader bind.
            end = row['defer_end'] if deferred_handoff(row, software) else row['refine_end']
            assert float(row['trigger_elapsed']) >= float(end) - .0001
            assert 0 < float(row['scene_switch']) < float(row['switch_fit_s'])
            assert int(row['switch_created']) > 0
            assert row['killed'] in ('True', 'False')
            if row['claimed'] == 'True' and row['killed'] == 'False':
                assert int(row['switch_reused']) > 0

    if check_adapter:
        # A successful process exit alone didn't catch the cold restarts in beta.20.
        for tag in ('earlykey-new', 'earlykey-new2', 'live', 'live-new2'):
            row = cases['adaptive_preview_ui-' + tag]
            assert row['killed'] == 'False' and int(row['switch_reused']) >= 1, tag

    overlaps = 0
    for old_tag, new_tag in [('base', 'new'), ('base_2', 'new_2'), ('region-ref-dng', 'native-new-dng'),
                             ('zoom-old', 'zoom-new'), ('zoom-old2', 'zoom-new2'),
                             ('inspect-old-dng', 'inspect-new-dng')]:
        before, after = [cases['adaptive_preview_ui-' + tag] for tag in (old_tag, new_tag)]
        assert before['version'] == baseline and after['version'] == candidate and before['job'] == after['job']
        for field in ('native_film_sha256', 'native_viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', before[field]) and before[field] == after[field], (new_tag, field)
        # Only the .21 baseline overlaps in .22. Neither version does from .23 onward.
        overlap = None if no_overlap else before if check_deferred else after
        for row in (before, after):
            assert row['input'] == ('DNG' if old_tag.endswith('-dng') else 'JPEG')
            assert row['film'] == 'fujifilm_eterna_250' and row['grain'] == 'Production'
            assert row['native_request_count'] == '1'
            bind, bound = float(row['reader_bind_start']), float(row['reader_bind_end'])
            request = float(row['native_request_s'])
            assert min(float(row[k]) for k in ('fit_scope_ms', 'native_scope_ms')) > 0
            if deferred_handoff(row, software):
                end = float(row['defer_end'])
                assert end < bind <= bound < float(row['native_ready_s']), new_tag
                assert int(row['composite_samples']) > 0 and int(row['composite_busy']) == 0, new_tag
            else:
                end = float(row['refine_end'])
                assert 0 < float(row['refine_start']) <= bind <= bound <= end
                assert bound <= request < float(row['native_ready_s'])
                assert abs(1000 * (request - bound) - float(row['native_dispatch_gap_ms'])) < .001
                # Worker timestamps are printed to four places, binder timestamps to six.
                if row['refine_launched'] == 'True':
                    assert row is overlap and request <= end + .0001
                    overlaps += 1
                    if not check_adapter:
                        if software:
                            assert 0 < float(row['switch_window_s']) <= .55
                        else:
                            assert not row['switch_window_s']
                else:
                    assert row['refine_launched'] == 'False' and request >= end - .0001
            if old_tag.startswith(('zoom-', 'inspect-')):
                assert float(row['trigger_elapsed']) >= end - .0001
                assert row['draw_source'] in ('region', 'viewer', 'viewer_pixels', 'tile')
                if row['draw_source'] == 'region':
                    assert row['offer_busy'] in ('True', 'False') and 0 < int(row['region_pixels']) <= 3_000_000
                if row['offer_busy'] == 'True':
                    assert row is overlap and row['refine_launched'] == 'True'
                assert all(row[k] in ('True', 'False') for k in ('trigger_busy', 'trigger_running'))
                assert 0 < float(row['drawn_s']) < float(row['process_s'])
                assert float(row['zoom_viewer_s']) > 0 and 0 <= float(row['handoff_drift_px']) < 3
    if no_overlap:
        assert overlaps == 0
    elif check_deferred:
        assert overlaps == 6
    else:
        assert overlaps > 0
    if check_adapter and not no_overlap:
        version = 'old' if check_deferred else 'new'
        assert any(cases['adaptive_preview_ui-' + tag]['offer_busy'] == 'True'
                   for tag in (f'zoom-{version}', f'zoom-{version}2', f'inspect-{version}-dng'))


def check_large_preview(platform, *, idle=False):
    """24.4 MP bypasses the 12 MP scheduler and still exercises full Reader transport."""
    suffix = 'idle-large' if idle else 'large'
    with (folder / f'{candidate}-{suffix}.csv').open(newline='', encoding='utf-8') as stream:
        samples = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
    assert len(samples) == 4 and len({(s['run'], s['job']) for s in samples}) == 1
    assert [s['version'] for s in samples] == [baseline, candidate, candidate, baseline]
    for i, row in enumerate(samples):
        assert row['test'] == f'adaptive_preview_ui-big-{i}'
        assert row['installer_sha256'] == hashes[row['version']] and row['blender'] == '5.3.1'
        assert row['exit'] == row['python_context_warnings'] == row['overlap_count'] == '0'
        assert (row['width'], row['height']) == ('6048', '4032')
        fit, full = float(row['fit_draw_s']), float(row['native_draw_s'])
        assert 0 < fit < full < float(row['process_s'])
        if not idle:
            assert row['idle_space'] in ('0', '1')
            assert int(row['available_bytes']) >= 0 and int(row['disk_free_bytes']) > 0
            assert fit <= float(row['zoom_s']) < full
        assert 0 < float(row['p95_ms']) <= float(row['max_ms']) < inf
        for role in ('reader', 'film'):
            assert int(row[role + '_loads']) > 0 and 0 < float(row[role + '_load_ms']) < inf
        assert 0 < float(row['native_renderer_s']) < float(row['native_draw_s'])
        if row['version'] == candidate:
            assert 6048 * 4032 * 12 <= int(row['reader_plain_bytes']) <= int(row['reader_budget']) <= 400 << 20
        check_session(row)
    for left, right in (samples[:2], samples[2:]):
        for key in ('film_sha256', 'viewer_sha256'):
            assert re.fullmatch('[a-f0-9]{64}', left[key]) and left[key] == right[key]
    print('PASS', platform, '24.4 MP Film and Viewer frames', suffix)


def check_transport(process=None, *, mac=None):
    dimensions = ('7008', '4672') if mac else ('3600', '2400')
    with (folder / f'{candidate}-reader.csv').open(newline='', encoding='utf-8') as stream:
        rows = [r for r in csv.DictReader(stream)
                if (r['platform'].startswith(mac) if mac else r['platform'] == process['platform'])]
    assert len(rows) == 8
    if mac:
        process = rows[0]
        assert int(process['job']) > 0 and int(process['run']) > 0
        assert process['installer_sha256'] == hashes[candidate]
    assert process['version'] == candidate
    for row in rows:
        if mac:
            assert row['version'] == candidate and row['blender'] == '5.3.1'
            assert row['python_context_warnings'] == row['exit'] == '0'
        for key in ('job', 'run', 'installer_sha256', 'platform'):
            assert row[key] == process[key]
        assert (row['width'], row['height']) == dimensions
        assert all(0 < float(row[k]) < inf for k in ('write_ms', 'load_ms', 'reload_ms', 'file_bytes'))
        assert re.fullmatch('[0-9a-f]{64}', row['rgba_sha256'])
    for kind in ('jpeg', 'camera_rgb'):
        group = [r for r in rows if r['source'] == kind]
        assert [int(r['trial']) for r in group] == [1, 2, 3, 4]
        assert [r['codec'] for r in group] == ['zip', 'none', 'none', 'zip']
        assert len({r['rgba_sha256'] for r in group}) == 1


def check_reused_exports(cases):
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


def check_exports(cases, kinds):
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


def check_large_guard(platform):
    with (folder / f'{candidate}-guard.csv').open(newline='', encoding='utf-8') as stream:
        row, = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
    assert row['version'] == candidate and row['installer_sha256'] == hashes[candidate]
    assert row['blender'] == '5.3.1' and row['exit'] == row['python_context_warnings'] == '0'
    assert float(row['retry_process_s']) > 0 and int(row['run']) > 0 and int(row['job']) > 0
    assert row['width'] == '6048' and row['height'] == '4032' and row['overlap_count'] == '0'
    assert 6048 * 4032 * 12 <= int(row['reader_plain_bytes']) <= 400 << 20
    fit, read, full = (float(row[k]) for k in ('fit_s', 'reader_start_s', 'native_s'))
    assert 0 < fit < full < float(row['process_s'])
    assert 0 < read < full and 0 < float(row['native_renderer_s']) < full
    gates = json.loads(row['gate_trace'])
    assert len(gates) == int(row['gate_count'])
    for probe in gates:
        assert probe['allowed'] in ('0', '1') and int(probe['free']) > 0 and int(probe['available']) >= 0
        assert 0 < float(probe['elapsed']) < full
    if row['automatic'] == '1':
        assert not row['zoom_s'] and any(probe['allowed'] == '1' for probe in gates)
    else:
        assert row['automatic'] == '0' and fit + 15 <= float(row['zoom_s']) <= read + .001
    with (folder / f'{baseline}-large.csv').open(newline='', encoding='utf-8') as stream:
        reference = [r for r in csv.DictReader(stream)
                     if r['platform'].startswith(platform) and r['version'] == baseline]
    assert len(reference) == 2
    for key in ('film_sha256', 'viewer_sha256'):
        assert re.fullmatch('[0-9a-f]{64}', row[key]) and all(r[key] == row[key] for r in reference)
    print('PASS', platform, '24.4 MP full precision with idle memory checks')


def check_memory_pairs(platform):
    """Separate the idle-worker diagnostic and both orders of the zoom comparison."""
    def rows(suffix):
        with (folder / f'{candidate}-{suffix}.csv').open(newline='', encoding='utf-8') as stream:
            selected = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
        assert len({(r['job'], r['run']) for r in selected}) == 1
        for r in selected:
            assert r['exit'] == r['python_context_warnings'] == '0' and r['blender'] == '5.3.1'
            assert r['installer_sha256'] == hashes[r['version']]
            assert int(r['job']) > 0 and int(r['run']) > 0
        return selected

    control, = rows('footprint')
    assert control['version'] == baseline and int(control['before_bytes']) > 0
    readings = json.loads(control['after_bytes'])
    assert [t for t, _ in readings] == [.15, .45, 1., 2., 4., 7., 11.]
    assert all(0 <= n < inf for _, n in readings) and control['automatic'] == '0'
    jobs = {control['job']}
    first = {}
    for suffix in ('guard', 'reserve', 'during-read', 'reserve-reverse', 'during-read-reverse'):
        pair = rows(suffix)
        scenario = suffix.removesuffix('-reverse')
        if scenario == suffix:
            first[scenario] = pair[0]['version']
        else:
            assert first[scenario] != pair[0]['version']
        assert pair[0]['job'] not in jobs
        jobs.add(pair[0]['job'])
        assert len(pair) == 2 and {r['version'] for r in pair} == {baseline, candidate}
        for field in ('film_sha256', 'viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', control[field])
            assert all(r[field] == control[field] for r in pair)
        for r in pair:
            current = r['version'] == candidate
            assert r['test'] == 'adaptive_preview_ui-guard-' + ('new' if current else 'old')
            assert int(r['reserved']) == int(suffix != 'guard')
            assert (r['width'], r['height']) == ('6048', '4032') and r['overlap_count'] == '0'
            fit, read, full = (float(r[k]) for k in ('fit_s', 'reader_start_s', 'native_s'))
            assert 0 < fit < full < float(r['process_s']) and 0 < read < full
            assert int(r['decode_count']) == 1
            if suffix.endswith('-reverse'):
                for role, field in (('photo', 'reader_load_ms'), ('film', 'film_load_ms')):
                    pixels = float(r[role + '_pixel_ms'])
                    metadata = float(r[role + '_metadata_ms'])
                    assert 0 <= pixels and 0 <= metadata and pixels + metadata <= float(r[field]) + .001
                    assert not metadata or role == 'photo'
            assert 0 < float(r['p95_ms']) <= float(r['max_ms']) and int(r['over_500ms']) >= 0
            assert r['peak_phase'] and isinstance(json.loads(r['peak_calls']), dict)
            assert 0 <= float(r['peak_start_s']) < float(r['process_s']) and int(r['peak_paints']) >= 0
            busy = json.loads(r['peak_composite'])
            assert len(busy) == 2 and all(type(value) is bool for value in busy)
            submitted, finished = float(r['film_submit_s']), float(r['film_finished_s'])
            assert read < submitted < finished < full
            assert abs(full - finished - float(r['viewer_tail_s'])) < .00001
            for name in ('native_renderer_s', 'native_write_s', 'native_input_s'):
                assert 0 < float(r[name]) <= finished - submitted
            for name in ('reader_load_ms', 'film_load_ms', 'native_metal_gpu_ms', 'native_metal_command_ms'):
                assert 0 < float(r[name]) < 1000 * full
            if r['reader_plain_bytes']:
                assert 6048 * 4032 * 12 <= int(r['reader_plain_bytes']) <= int(r['reader_budget']) <= 400 << 20
            gates = json.loads(r['gate_trace'])
            assert len(gates) == int(r['gate_count']) > 0
            for gate in gates:
                assert gate['capped'] == r['reserved'] and gate['allowed'] in ('0', '1')
                assert int(gate['available']) >= 0 and int(gate['free']) > 0
                assert 0 < float(gate['elapsed']) < full
                if suffix != 'guard':
                    assert int(gate['available']) <= 3 << 30 and gate['allowed'] == '0'
            if r['disk_s']:
                assert current and abs(float(r['disk_s']) - read) <= .0001
                assert 6048 * 4032 <= int(r['disk_limit']) <= 33_000_000
                assert any(g['allowed'] == '0' and float(g['elapsed']) <= read + .001 for g in gates)
                assert read < float(r['disk_ready_s']) < full
            else:
                assert not r['disk_ready_s'] and not r['disk_limit']
            if r['automatic'] == '1':
                assert not r['zoom_s'] and not r['tile_s'] and any(g['allowed'] == '1' for g in gates)
            else:
                zoom = float(r['zoom_s'])
                assert r['automatic'] == '0' and fit < zoom < full
                if scenario == 'during-read':
                    assert zoom < fit + 15
                    if current:
                        assert float(r['disk_s']) < zoom < float(r['disk_ready_s'])
                    else:
                        assert zoom >= fit + 1
                else:
                    assert fit + 15 <= zoom
                assert abs(full - zoom - float(r['from_zoom_full_s'])) < .00001
                if r['tile_s']:
                    assert zoom < float(r['tile_s']) < full
                    assert abs(float(r['tile_s']) - zoom - float(r['from_zoom_tile_s'])) < .00001
                if not r['disk_s']:
                    assert zoom <= read + .001
            if suffix != 'guard':
                assert r['automatic'] == '0' and r['tile_s']
            if scenario == 'reserve' and current:
                assert float(r['disk_ready_s']) < float(r['zoom_s'])
        print('PASS', platform, suffix, '24.4 MP Film and Viewer match')


def check_limited_memory(row):
    assert row['automatic'] == '0' and row['reserved'] == '1'
    gates = json.loads(row['gate_trace'])
    assert 0 < len(gates) == int(row['gate_count'])
    assert all(g['capped'] == '1' and g['allowed'] == '0' and int(g['available']) <= 3 << 30
               for g in gates)


def check_focus_history(platform):
    with (folder / f'{candidate}-history.csv').open(newline='', encoding='utf-8') as stream:
        row, = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
    assert row['version'] == candidate and row['installer_sha256'] == hashes[candidate]
    assert row['blender'] == '5.3.1' and float(row['process_s']) > 0
    assert row['exit'] == row['python_context_warnings'] == row['worker_calls'] == row['worker_functions'] == '0'
    assert row['keys'] == '6' and row['photos'].split() == ['blue.jpg', 'red.jpg'] * 3
    values = row['draw_s'].split()
    assert len(values) == 6 and all(0 < float(v) < float(row['process_s']) for v in values)
    assert row['levels_history'].split(' / ') == [
        f'{key} Auto Level {value} new crop' for key, value in [('edit', False), ('undo', True), ('redo', False)]]
    print('PASS', platform, 'six pinned switches and fresh crops after edit, undo and redo')


def check_activity(row, *, zoom=False):
    """The frame rate is measured, never implied by the timer request."""
    # beta.36 already drew the progress bar, so validate both installers.
    if not check_movement and row['version'] != candidate:
        assert not row.get('overlay_draws')
        return
    assert int(row['overlay_draws']) > int(row['overlay_frames']) > 0
    assert 0 < float(row['overlay_interval_ms']) <= float(row['overlay_p95_ms'])
    assert float(row['overlay_paint_ms']) >= 0
    if check_header:
        # All qualification windows start with a visible top header.
        assert 0 < int(row['overlay_headers']) <= int(row['overlay_draws'])
        assert int(row['overlay_captions']) > 0
        assert float(row['overlay_p95_ms']) <= float(row['overlay_max_ms']) < inf
    stages = json.loads(row['overlay_stages'])
    assert any(label == 'Film Simulation' or 'Film' in label.replace(' ', '').split('+')
               for label, _ in stages)
    for label, counts in stages:
        assert label
        if counts:
            assert label == 'Film Simulation' or label.split('+', 1)[0].strip() == 'Film'
            assert 0 <= counts[0] < counts[1] <= 5
    plans = json.loads(row['overlay_plans'])
    for center, outer in plans:
        assert all(a <= b for a, b in zip(outer[:2], center[:2]))
        assert all(a <= b for a, b in zip(center[2:], outer[2:]))
    uploads = json.loads(row['overlay_uploads'])
    if zoom:
        assert plans and uploads
        assert any(count for label, count in stages)
        assert any(ready == total for start, ready, total in uploads)
    for start, ready, total in uploads:
        assert 0 <= start < ready <= total <= 5


def check_native_grids(platform):
    """Compare complete float32 outputs across different internal dispatch layouts."""
    with (folder / f'{candidate}-native.csv').open(newline='', encoding='utf-8') as stream:
        entries = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
    windows = platform == 'Windows'
    sizes = {(1621, 1301), (887, 1291), (2385, 1153)} if windows else {
        (4033, 6049) if platform == 'macOS-15' else (6048, 4032)}
    modes = {'full', 'limited', 'adaptive'} if windows else {'preview', 'export'}
    assert len(entries) == len(sizes) * len(modes)
    job, = {(r['run'], r['job']) for r in entries}
    with (folder / f'{candidate}-{"precision" if windows else "reader"}.csv').open(
            newline='', encoding='utf-8') as stream:
        assert any((r['run'], r['job']) == job and r['platform'].startswith(platform)
                   and r['installer_sha256'] == hashes[candidate] for r in csv.DictReader(stream))
    for width, height in sizes:
        same = [r for r in entries if (int(r['width']), int(r['height'])) == (width, height)]
        assert {r['mode'] for r in same} == modes
        digest, = {r['rgba_sha256'] for r in same}
        assert re.fullmatch('[0-9a-f]{64}', digest)
        for r in same:
            assert r['installer_sha256'] == hashes[candidate] and r['version'] == candidate
            assert r['blender'] == '5.3.1' and 0 < float(r['seconds']) < inf
            if not windows:
                count = (14 if width == 4033 else 13) if r['mode'] == 'preview' else 1
                assert r['metal_mode'] in ('1', '2')
                assert r['metal_grain_dispatches'] == r['metal_final_dispatches'] == str(count)
                assert 0 < float(r['metal_max_grain_command_ms']) <= float(r['metal_max_command_ms'])
    print('PASS', platform, 'complete RGBA floats agree across native dispatch layouts')


def check_precision(platform):
    if check_native:
        check_native_grids(platform)
    with (folder / f'{candidate}-precision.csv').open(newline='', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if r['platform'].startswith(platform)]
    cases = {r['test']: r for r in rows}
    assert len(rows) == 5 and set(cases) == {
        'viewport_priority', 'viewport_region', 'film_region', 'film_tile', 'viewport_texture'}
    for r in rows:
        assert r['version'] == candidate and r['installer_sha256'] == hashes[candidate]
        assert r['blender'] == '5.3.1' and r['exit'] == r['python_context_warnings'] == '0'
        assert 0 < float(r['process_s']) < 330
    draw = cases['viewport_texture']
    assert draw['renderer'] and json.loads(draw['scales']) == [1., 1.31, 1.125]
    deltas = json.loads(draw['display_error'])
    assert len(deltas) == 3 and max(deltas) < .0003 and min(deltas) >= 0
    if check_movement:
        assert len({(r['run'], r['job']) for r in rows}) == 1
        assert all(delta == 0 for delta in deltas), (platform, deltas)
        # Relative tolerances alone could hide a loss of precision on these
        # fixed charts. Do not accept a larger error at any tested position.
        with (folder / f'{baseline}-precision.csv').open(newline='', encoding='utf-8') as f:
            reference, = (r for r in csv.DictReader(f) if r['platform'].startswith(platform)
                          and r['test'] == 'film_tile')
        assert reference['installer_sha256'] == hashes[baseline] and reference['version'] == baseline
    for key, count in [('film_error', 2), ('grain_error', 3)]:
        samples = json.loads(cases['film_tile'][key])
        # The native test also checks every pixel with mixed absolute/relative tolerances.
        assert len(samples) == count and all(0 <= v <= 2e-4 for v in samples)
        if check_movement:
            limits = json.loads(reference[key])
            assert len(limits) == count and all(v <= upper for v, upper in zip(samples, limits)), (
                platform, key, samples, limits)
        if check_native or candidate == '1.5.1-beta.40' or (candidate == '1.5.1-beta.39' and key == 'grain_error'):
            # Aligned Eterna grain and, since beta.40, grain-free detail must match every
            # sample exactly, including the previously nonzero Metal cases.
            assert all(v == 0 for v in samples), (platform, key, samples)
    print('PASS', platform, 'center, pan, region, native Film and GPU texture comparisons')


def check_reader_transfer(row):
    """The Reader is required at pixel demand, not to size a preview."""
    flags = [row['resident_' + stage] for stage in ('cached', 'bound', 'film', 'pre', 'post', 'after')]
    assert set(flags) <= {'0', '1'}
    lazy = (check_late or row['version'] == candidate) and row['deferred'] == '1'
    if lazy:
        assert flags[:3] == ['0'] * 3 and float(row['photo_pixel_ms']) == 0
    else:
        assert flags == ['1'] * 6 and float(row['photo_pixel_ms']) > 0
    if check_scan:
        # A successful probe verifies normal evaluation on disabling Film,
        # before requesting any original pixels for hashing.
        bypass = (check_overlay or row['version'] == candidate) and lazy
        assert row['proxy'] == ('110000' if bypass else '000000')
        assert flags[3:] == ['0' if bypass else '1'] * 3
        # Largest recorded PRE_VIEW to POST_VIEW overlap, which may
        # differ from the longest heartbeat interval in this run.
        calls = json.loads(row['view_gap_calls'])
        assert 0 <= calls.get('pre_to_post_view', 0.) <= float(row['view_gap_ms']) + .02
        assert 0 < float(row['view_gap_ms']) <= float(row['max_ms']) + .1
        assert row['view_gap_phase'] and row['view_gap_next']
        if row['scenario'] == 'trip':
            assert row['redraw_ready_resident'] == flags[3]
    ready = float(row['film_ready_s'])
    finished = float(row['film_finished_s'])
    assert abs((finished - ready) * 1000 - float(row['handoff_ms'])) < .002
    assert abs(float(row['viewer_s']) - ready - float(row['since_ready_s'])) < .00001
    if row['scenario'] == 'pan':
        for k in ('resume_timer_ms', 'resume_paint_ms'):
            assert float(row['handoff_ms']) <= float(row[k]) + .003
    if row['scenario'] == 'trip':
        away, back, zoomed, drawn = (float(row['return_' + k + '_s']) for k in ('fit', 'request', 'zoom', 'tile'))
        if check_overlay:
            # unconfirmed is sampled once, before the requested return.
            # When both inputs land between two polls it never becomes true.
            # The test records a paint only for the original detail's ID.
            # Require its actual repaint and a single submit in either case.
            assert row['return_held'] in ('0', '1')
            if row['return_held'] == '0':
                assert row['deferred'] == row['submits'] == '1' and drawn > back
                print('INFO', row['job'], row['version'], 'no Fit pause sampled before return')
        else:
            assert row['return_held'] == '1'
        assert float(row['film_submit_s']) == float(row['return_first_submit_s']) < away
        deadline = 4. if check_overlay and (check_movement or row['version'] == candidate) else 1.5
        assert .35 - .000001 <= back - away < deadline
        assert back < drawn < ready and back < zoomed < ready
        assert abs(drawn - back - float(row['until_return_tile_s'])) < .00001
        assert abs(float(row['viewer_s']) - back - float(row['until_return_viewer_s'])) < .00001


def check_redraw(row):
    """Separate a controlled delay from genuine return-to-zoom events."""
    delay = [row['late_' + k] for k in ('held', 'ready', 'last_s', 'release_s')]
    if row['scenario'] == 'late':
        held, available, last, release = delay
        assert 0 < int(available) <= int(held)
        assert 2.5 <= float(last) < 2.65 <= float(release)
        # These archived jobs reproduce a real fallback with the control
        # package and complete the deferred handoff with the candidate.
        if row['version'] == candidate:
            assert row['deferred'] == '1' and row['scan_busy'] == '0'
        else:
            assert row['deferred'] == '0' and int(row['scan_busy']) > 0
    else:
        assert row['scenario'] in ('wait', 'trip', 'pan') and not any(delay)
    timing = {k.removeprefix('redraw_'): float(v) for k, v in row.items() if k.startswith('redraw_') and v}
    if row['scenario'] == 'trip':
        assert 0 < timing['operator_ms'] <= timing['timer_ms']
        assert 0 < timing['pre_ms'] <= timing['paint_ms']
        assert abs(timing['paint_ms'] - 1000 * float(row['until_return_tile_s'])) < .003
        assert 0 < timing['ready_poll_ms'] <= timing['ready_timer_ms']
        assert float(row['handoff_ms']) <= timing['ready_poll_ms'] + .003
        assert 0 < timing['ready_pre_ms'] < float(row['since_ready_s']) * 1000
        assert timing['ready_resident'] in (0, 1)
    else:
        assert not timing


def check_pan_inputs(row, start, end, *, during_scan):
    """Verify actual movement, input-to-draw timing and return to the initial framing."""
    moves = json.loads(row['pans'])
    assert len(moves) == 4
    for i, move in enumerate(moves):
        due, sent, draw = (float(move[k + '_s']) for k in ('due', 'sent', 'draw'))
        assert start < due <= sent <= draw < end and int(move['step']) == i
        assert move['busy'] in ('0', '1') and move['active'] in ('0', '1')
        if during_scan:
            assert move['active'] == '1'
        assert abs(1000 * (draw - sent) - float(move['input_ms'])) <= .003
        assert abs(1000 * (draw - due) - float(move['total_ms'])) <= .003
        assert abs(float(move['dx'])) >= 4
        if i:
            assert float(moves[i - 1]['dx']) * float(move['dx']) < 0
            assert float(moves[i - 1]['draw_s']) <= sent
    assert abs(sum(float(move['dx']) for move in moves)) < 3


def check_painted_zoom(platform):
    """Match the on-disk calibration, full scan and Viewer for each independent run."""
    def rows(name):
        with (folder / name).open(newline='', encoding='utf-8') as stream:
            return [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]

    if check_late:
        ref, count = 'reader', 4
    elif check_lazy_reader:
        ref, count = 'return', 6
    else:
        ref, count = 'guard', 5
    verified = [r for r in rows(f'{baseline}-{ref}.csv') if r['version'] == baseline]
    assert len(verified) == (4 if check_scan else 6 if check_late else 1)
    reference = verified[0]
    for r in verified:
        assert r['installer_sha256'] == previous_sha
        for key in ('film_sha256', 'viewer_sha256'):
            assert r[key] == reference[key]
    pairs = {}
    suite = 'reader' if check_lazy_reader else 'handoff'
    trials = rows(f'{candidate}-{suite}.csv')
    # A quick Fit / 1:1 round trip can complete between polls. Run a
    # separate pair that waits for acknowledgement, retaining every
    # original timing and requiring the same pixel and session checks.
    confirmation = []
    if candidate == '1.5.1-beta.39' and platform == 'macOS-26':
        confirmation = rows(f'{candidate}-fit-hold.csv')
        assert len(confirmation) == 2 and {r['version'] for r in confirmation} == {candidate, baseline}
        assert len({(r['run'], r['job']) for r in confirmation}) == 1
        assert {r['job'] for r in confirmation}.isdisjoint(r['job'] for r in trials)
        assert all(r['scenario'] == 'trip' and r['return_held'] == r['deferred'] == '1'
                   and r['original_sha256'] == trials[0]['original_sha256'] for r in confirmation)
    for row in chain(trials, confirmation):
        assert row['installer_sha256'] == hashes[row['version']] and row['blender'] == '5.3.1'
        assert row['exit'] == row['python_context_warnings'] == '0'
        assert (row['width'], row['height']) == ('6048', '4032')
        assert row['decode_count'] == row['submits'] == row['binds'] == '1'
        if check_native and row['version'] == candidate:
            assert row['native_metal_grain_dispatches'] == row['native_metal_final_dispatches'] == '13'
            assert row['native_metal_slowest_pass'].startswith('spektrafilm_')
            for key in ('command_ms', 'gpu_ms'):
                peak = float(row['native_metal_max_' + key])
                assert 0 < float(row['native_metal_max_grain_' + key]) <= peak
                assert peak <= float(row['native_metal_' + key]) + .001
        check_limited_memory(row)
        for field in ('film_sha256', 'viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', row[field]) and row[field] == reference[field]
        fit, read, zoom, disk, tile, viewer = (float(row[k + '_s']) for k in
                                             ('fit', 'disk', 'zoom', 'disk_ready', 'tile', 'viewer'))
        assert 0 < fit < read < disk < tile < viewer < float(row['process_s'])
        assert abs(viewer - float(row['native_s'])) <= .00001
        assert abs(tile - zoom - float(row['from_zoom_tile_s'])) <= .00001
        assert abs(viewer - zoom - float(row['from_zoom_full_s'])) <= .00001
        if row['scenario'] in ('wait', 'late'):
            assert fit + 15 <= zoom and disk < zoom < tile
        else:
            assert row['scenario'] in ('early', 'pan', 'trip') and read < zoom < disk
        begin, submitted, ready, finished = (float(row['film_' + k + '_s'])
                                              for k in ('submit', 'submitted', 'ready', 'finished'))
        bind, bound = float(row['reader_bind_s']), float(row['reader_bound_s'])
        assert disk < begin <= submitted < ready < finished <= viewer
        assert disk < bind <= bound < finished
        if row['deferred'] == '1':
            assert (check_lazy_reader or row['version'] == candidate) and tile <= begin and ready <= bind
        else:
            assert row['deferred'] == '0' and bound <= begin
        assert 0 <= int(row['scan_busy']) <= int(row['scan_samples']) <= int(row['samples'])
        assert 0 <= int(row['scan_busy']) <= int(row['busy']) <= int(row['samples'])
        assert 0 < float(row['p95_ms']) <= float(row['max_ms'])
        assert all(float(row[k]) > 0 for k in ('reader_load_ms', 'film_load_ms', 'native_renderer_s',
                                               'native_metal_gpu_ms', 'native_metal_command_ms'))
        if row['scenario'] == 'pan':
            check_pan_inputs(row, submitted, ready, during_scan=True)
        else:
            assert json.loads(row['pans']) == []
        if check_overlay:
            check_activity(row, zoom=True)
        if check_lazy_reader:
            check_reader_transfer(row)
        if check_late:
            check_redraw(row)
        if row not in confirmation:
            pairs.setdefault((row['run'], row['job']), []).append(row)
    assert len(pairs) == count
    orders = set()
    for pair in pairs.values():
        a, b = pair
        assert a['scenario'] == b['scenario'] and a['order'] == b['order']
        assert {a['version'], b['version']} == {baseline, candidate}
        assert a['order'] == ('old-first' if a['version'] == baseline else 'new-first')
        orders.add((a['scenario'], a['order']))
        if check_lazy_reader:
            assert a['original_sha256'] == b['original_sha256']
    assert len(orders) == len(pairs)
    if check_scan:
        scenarios = ('trip', 'pan')
        assert all(r['deferred'] == '1' for r in chain.from_iterable(pairs.values()))
        if check_overlay:
            for version in (baseline, candidate):
                assert any(r['version'] == version and r['return_held'] == '1'
                           for r in chain(trials, confirmation))
        print('PASS', platform, 'no redundant Reader load across native redraws, Film off wakes both groups')
    elif check_late:
        assert {scenario for scenario, order in orders} == {'late', 'wait', 'trip'}
        scenarios = ('late',)
    else:
        scenarios = ('trip', 'wait', 'pan') if check_lazy_reader else ('early', 'wait')
    assert all((s, order) in orders for s in scenarios for order in ('old-first', 'new-first'))
    if check_lazy_reader:
        originals = [a['original_sha256'] for a, b in pairs.values() if a['original_sha256']]
        assert len(originals) == 4
        assert all(bool(r['original_sha256']) == (check_late or r['run'] != '53102999833')
                   for r in chain.from_iterable(pairs.values()))
        assert len(set(originals)) == 1 and re.fullmatch('[0-9a-f]{64}', originals[0])
        if check_late:
            assert {r['original_sha256'] for r in verified if r['original_sha256']} == set(originals)
        assert any(r['resident_bound'] == '0' for r in chain.from_iterable(pairs.values()))
        print('PASS', platform, 'deferred Reader binding and exact pixels on subsequent demand')
    assert any(r['deferred'] == '1' for r in chain.from_iterable(pairs.values()))
    print('PASS', platform, '24.4 MP single native scan, paired timings and full float parity')


def check_zoom_return(platform):
    """Count requests across a real 1:1 / Fit / 1:1 transition during the native scan."""
    with (folder / f'{candidate}-return.csv').open(newline='', encoding='utf-8') as stream:
        pair = [r for r in csv.DictReader(stream) if r['platform'].startswith(platform)]
    assert len(pair) == 2 and {r['version'] for r in pair} == {baseline, candidate}
    assert len({(int(r['run']), int(r['job'])) for r in pair}) == 1
    assert pair[0]['order'] == pair[1]['order'] == ('old-first' if pair[0]['version'] == baseline else 'new-first')
    with (folder / f'{baseline}-handoff.csv').open(newline='', encoding='utf-8') as stream:
        reference = next(r for r in csv.DictReader(stream) if r['platform'].startswith(platform)
                         and r['version'] == baseline)
    for r in pair:
        assert r['installer_sha256'] == hashes[r['version']] and r['blender'] == '5.3.1'
        assert r['exit'] == r['python_context_warnings'] == '0'
        assert r['decode_count'] == r['binds'] == '1'
        assert (r['width'], r['height']) == ('6048', '4032')
        check_limited_memory(r)
        for name in ('film_sha256', 'viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', r[name]) and r[name] == reference[name]
        away, back, zoomed, drawn = (float(r['return_' + k + '_s']) for k in ('fit', 'request', 'zoom', 'tile'))
        first, final = float(r['return_first_submit_s']), float(r['film_submit_s'])
        viewer = float(r['viewer_s'])
        assert 0 < float(r['disk_s']) < float(r['zoom_s']) < float(r['disk_ready_s'])
        assert float(r['disk_ready_s']) < float(r['tile_s']) < first < away < back < zoomed < viewer
        assert abs(viewer - back - float(r['until_return_viewer_s'])) < .00001
        assert viewer == float(r['native_s']) < float(r['process_s'])
        assert .35 - .000001 <= back - away < 1.5
        assert final <= float(r['film_submitted_s']) < float(r['film_ready_s']) < float(r['film_finished_s']) <= viewer
        assert 0 < float(r['p95_ms']) <= float(r['max_ms'])
        if r['version'] == candidate:
            assert r['deferred'] == r['return_held'] == r['submits'] == '1'
            assert first == final
            assert back < drawn < float(r['film_ready_s']) <= float(r['reader_bind_s']) < viewer
            assert abs(drawn - back - float(r['until_return_tile_s'])) < .00001
        else:
            # Establish that the control actually reproduced the double submission.
            assert r['deferred'] == r['return_held'] == '0' and r['submits'] == '2'
            assert drawn < 0 and not r['until_return_tile_s']
            assert back < float(r['reader_bind_s']) <= float(r['reader_bound_s']) < final
    print('PASS', platform, '24.4 MP zoom round trip, held tile, one native submission and float parity')


def check_fit_recheck(cases):
    """Validate each additional Windows job independently of the primary sample."""
    path = folder / f'{candidate}-fit-recheck.csv'
    if not path.is_file():
        return
    with path.open(newline='', encoding='utf-8') as stream:
        extra = list(csv.DictReader(stream))
    assert len(extra) == 8
    primary_jobs = {row['job'] for row in tests}
    jobs = {}
    for row in extra:
        check_installed_process(row)
        assert row['suite'] == 'win-draw' and row['test'].startswith('adaptive_preview_ui-idle-')
        assert row['platform'] == cases[row['test']]['platform']
        assert row['run'].isdigit() and row['job'].isdigit() and row['job'] not in primary_jobs
        jobs.setdefault(row['job'], []).append(row)
    assert len(jobs) == 2
    for group in jobs.values():
        assert len(group) == 4 and len({row['run'] for row in group}) == 1
        check_idle_previews({row['test']: row for row in group})
        for row in group:
            check_session(row)
            check_activity(row)
            # Match the primary Film and Viewer buffers as well as the
            # old/new pair. A consistent change in both arms is still a failure.
            for key in ('passive_film_sha256', 'passive_viewer_sha256'):
                assert row[key] == cases[row['test']][key], (row['job'], row['test'], key)
    print('PASS Windows Fit recheck, two separate jobs with four installed processes each')


def check_windows_repetition(cases):
    """Keep the independent Windows runs separate, checking all matching hashes."""
    with (folder / f'{candidate}-recheck.csv').open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    repeated = {r['test']: r for r in rows}
    suites = {'win-draw', 'win-pan', 'win-pixels'}
    assert len(repeated) == len(rows) == 30
    assert repeated.keys() == {k for k, r in cases.items() if r['suite'] in suites}
    assert len({r['run'] for r in rows}) == 1 and len({r['job'] for r in rows}) == 3
    assert not {r['job'] for r in rows}.intersection(r['job'] for r in cases.values())
    check_idle_previews(repeated)
    check_exports(repeated, ('identity', 'portrait', 'identity_dng', 'dng'))
    for name, row in repeated.items():
        check_installed_process(row)
        original = cases[name]
        for field in ('version', 'platform', 'suite'):
            assert row[field] == original[field]
        for field in row:
            if field.endswith('_sha256'):
                assert row[field] == original[field], (name, field)
        if row['suite'] == 'win-draw':
            check_activity(row)
            check_session(row)
        if row['suite'] == 'win-pan':
            check_session(row)
            start = float(row['trigger_elapsed']) + float(row['drawn_s'])
            check_pan_inputs(row, start, float(row['process_s']), during_scan=False)
    print('PASS independent Windows Fit, pan and export repetition')


def check_retry_suite(platform, cases):
    # Focused follow-up. The full scheduling matrix is archived with beta.26.
    required = ('original_overlap', 'adaptive_preview', 'reader_exchange', 'viewer_resolution',
                'staged_detail', 'focus_handoff', 'viewport_queue', 'preview_binding',
                'film_parallel_preview', 'adaptive_preview_ui-burst')
    if check_memory:
        required += ('cache_buffers', 'memory_reclaim')
    if check_painted:
        required += ('film_switch',)
    if check_scan:
        required += ('scan_preview',)
    if check_overlay:
        check_precision(platform)
        required += ('preview_progress', 'viewport_coverage', 'viewport_texture')
        for tag in ('idle-old', 'idle-new', 'idle-new2', 'idle-old2'):
            check_activity(cases['adaptive_preview_ui-' + tag])
    windows_pan = check_movement and platform == 'Windows'
    expected = 29 + 2 * int(check_memory) + int(check_painted) + int(check_scan) + 3 * int(check_overlay)
    assert len(cases) == expected + 2 * int(windows_pan)
    assert all(cases[k]['version'] == candidate for k in required)
    check_idle_previews(cases)
    check_reused_exports(cases)
    check_exports(cases, ('identity', 'portrait', 'identity_dng', 'dng'))
    samples = []
    for tag in ('idle-old', 'idle-new', 'idle-new2', 'idle-old2'):
        samples.append(cases['adaptive_preview_ui-' + tag])
    visits = [('zoom-old', 'zoom-new', 'JPEG'), ('inspect-old-dng', 'inspect-new-dng', 'DNG')]
    if windows_pan:
        visits.append(('movement-old', 'movement-new', 'JPEG'))
    for left, right, kind in visits:
        old, new = (cases['adaptive_preview_ui-' + key] for key in (left, right))
        assert old['job'] == new['job'] and (old['version'], new['version']) == (baseline, candidate)
        for row in (old, new):
            assert row['input'] == kind and 0 <= float(row['handoff_drift_px']) <= 1
            assert 0 < float(row['drawn_s']) <= float(row['zoom_viewer_s'])
            if left == 'movement-old':
                assert row['suite'] == 'win-pan' and (row['width'], row['height']) == ('3600', '2400')
                assert row['film'] == 'fujifilm_eterna_250' and row['grain'] == 'Production'
                # This probe starts after the first visible detail. A full
                # Viewer can win the race, so record each real scan state.
                started = float(row['trigger_elapsed']) + float(row['drawn_s'])
                check_pan_inputs(row, started, float(row['process_s']), during_scan=False)
                for key in ('native_film_sha256', 'native_viewer_sha256'):
                    assert row[key] == cases['adaptive_preview_ui-zoom-new'][key]
            samples.append(row)
        for key in ('native_film_sha256', 'native_viewer_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', old[key]) and old[key] == new[key]
    for row in samples:
        check_session(row)
    switch = cases['adaptive_preview_ui-earlykey-new']
    assert switch['version'] == candidate and 0 < float(switch['scene_switch']) < float(switch['switch_fit_s'])
    if platform.startswith('macOS'):
        if check_roundtrip and not check_lazy_reader:
            check_zoom_return(platform)
        elif check_painted:
            check_painted_zoom(platform)
        elif check_memory:
            check_memory_pairs(platform)
        else:
            check_large_guard(platform)
    if platform.startswith('macOS') or windows_pan:
        assert any(r['overlap_count'] == '1' and r['reader_plain_bytes'] for r in samples
                   if r['version'] == candidate)
    if check_native and windows_pan:
        check_windows_repetition(cases)
        assert any(r['overlap_count'] == '1' and r['reader_plain_bytes'] for r in samples
                   if r['version'] == baseline)
        assert any(r['defer_start'] and float(r['defer_start']) < float(r['reader_bind_start'])
                   for r in samples if r['version'] == candidate and '-idle-' in r['test'])
    elif platform == 'Windows':
        assert not any(int(r['overlap_count']) or r['reader_budget'] or r['reader_plain_bytes']
                       for r in cases.values() if not windows_pan or r['version'] == baseline)
    print('PASS', platform, len(cases), 'installed processes, retry and 4 matched full six-card exports')


targets = ('Windows', 'macOS-26', 'macOS-15') if check_resident else ('Windows', 'macOS-26')
platforms = (args.platform,) if args.platform else targets
for platform in platforms:
    rows = [r for r in tests if r['platform'].startswith(platform)]
    if not rows:
        raise SystemExit(f'No installed-package measurements for {platform} in the archive')
    cases = {r['test']: r for r in rows}
    assert len(rows) == len(cases)
    if candidate == '1.5.1-beta.31':
        check_focus_history(platform)
    if check_retry:
        check_retry_suite(platform, cases)
        if candidate == '1.5.1-beta.38' and platform == 'Windows':
            check_fit_recheck(cases)
        continue
    if check_direct and not check_original:
        check_fit_retests(platform, cases)
        if platform.startswith('macOS'):
            check_metal_groups(platform)
    if check_direct:
        for tag in ('base', 'base_2', 'new', 'new_2', 'region-ref-dng', 'native-new-dng',
                    'idle-old', 'idle-new', 'idle-new2', 'idle-old2', 'inspect-old-dng', 'inspect-new-dng'):
            check_session(cases['adaptive_preview_ui-' + tag])
    if check_original:
        assert all(cases[tag]['version'] == candidate for tag in ('reader_exchange', 'original_overlap'))
        if platform.startswith('macOS'):
            check_transport(mac=platform)
            check_large_preview(platform)
            if platform == 'macOS-15':
                check_large_preview(platform, idle=True)
            eligible = [cases['adaptive_preview_ui-' + tag] for tag in
                        ('new', 'new_2', 'native-new-dng', 'idle-new', 'idle-new2', 'inspect-new-dng')]
            plain = sum(bool(r['reader_plain_bytes']) for r in eligible)
            early = sum(int(r['overlap_count']) for r in eligible)
            assert plain and early, 'The Mac tests did not exercise both Reader optimizations'
            print('PASS', platform, f'{plain}/6 uncompressed Reader files, {early}/6 early reads')
        else:
            assert not any(int(r['overlap_count']) or r['reader_budget'] or r['reader_plain_bytes'] for r in rows)
    if check_geometry:
        check_idle_previews(cases)
        if platform == 'macOS-26':
            if candidate == '1.5.1-beta.23':
                check_reader_trial()
            check_retest()
            if check_direct or candidate == '1.5.1-beta.24':
                check_dng_blocks()
            if check_direct and not check_original:
                check_dng_blocks('trial')
                check_dng_blocks('draw')
    elif check_deferred:
        if platform in ('Windows', 'macOS-26'):
            check_preview_gaps(platform)
        if platform.startswith('macOS'):
            check_preview_gaps(platform, passive=True)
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
    expected = 41 if repeat_windows else 37
    if check_resident:
        expected = 71 if check_output else 65 if check_regions else 60 if check_schedule else 46
    if check_reader:
        expected += 8
        check_return(cases)
        if check_gallery:
            expected += 1
            check_gallery_visits(cases)
            if check_overlap:
                expected += 8 if check_deferred else 7
                if check_geometry:
                    expected += 6
                check_native_overlap(cases)
        else:
            check_transport(cases['reader_transport_benchmark'])
    if check_original:
        expected += 2
    assert len(rows) == expected, (platform, len(rows), expected)
    if check_resident:
        assert {'film_transport', 'film_exchange', 'viewport_queue', 'viewer_priority'} <= cases.keys()
        new2, old2, live_old, zoom_old, zoom = [
            cases['adaptive_preview_ui-' + tag] for tag in ('new_2', 'base_2', 'live-old', 'zoom-old', 'zoom-new')]
        assert live_old['job'] == live['job'] and live_old['version'] == baseline
        assert zoom['job'] == zoom_old['job'] == new2['job'] == old2['job']
        assert new2['version'] == zoom['version'] == candidate
        assert old2['version'] == zoom_old['version'] == baseline
        live_pairs = [(live_old, live)]
        zoom_samples = [zoom_old, zoom]
        if check_schedule:
            assert {'film_timing', 'film_switch', 'preview_binding', 'retouch_preview', 'retouch_mask'} <= cases.keys()
            live_pairs.append((cases['adaptive_preview_ui-live-old2'], cases['adaptive_preview_ui-live-new2']))
            zoom_old2, zoom_new2 = cases['adaptive_preview_ui-zoom-old2'], cases['adaptive_preview_ui-zoom-new2']
            for before, after in live_pairs + [(zoom_old, zoom), (zoom_old2, zoom_new2)]:
                assert before['job'] == after['job']
                assert before['version'] == baseline and after['version'] == candidate
            for before, after in live_pairs:
                # beta.12 was the first version that could claim and reuse a
                # scan before submission. Validate both sides from then on.
                if not check_regions:
                    assert before['claimed'] == 'False'
                for row in ((before, after) if check_regions else (after,)):
                    assert row['claimed'] in ('True', 'False') and row['killed'] in ('True', 'False')
                    if row['claimed'] == 'True' and row['killed'] == 'False':
                        assert int(row['switch_reused']) >= 1
            learned = cases['adaptive_preview_ui-learn']
            assert learned['version'] == candidate and learned['launched']
            service = float(learned['training_scan_s'])
            assert 0 < service < float(learned['training_first_s'])
            elapsed = float(learned['scan_elapsed_s'])
            assert elapsed > 0 and abs(max(0., service - elapsed) - float(learned['remaining_s'])) < .0001
            if check_regions:
                assert {'film_region', 'viewport_region'} <= cases.keys()
                prior = cases['adaptive_preview_ui-learn-old']
                assert prior['version'] == baseline and prior['job'] == learned['job']
                zoom_samples.append(prior)
                for suffix, filetype in [('', 'JPEG'), ('-dng', 'DNG')]:
                    reference = cases['adaptive_preview_ui-region-ref' + suffix]
                    crop = cases['adaptive_preview_ui-region' + suffix]
                    assert reference['version'] == baseline and crop['version'] == candidate
                    assert reference['job'] == crop['job'] == learned['job']
                    for row in (reference, crop):
                        assert row['input'] == filetype and (row['width'], row['height']) == ('3600', '2400')
                        assert row['film'] == 'fujifilm_eterna_250' and row['grain'] == 'Production'
                    for field in ('native_film_sha256', 'native_viewer_sha256'):
                        assert re.fullmatch('[0-9a-f]{64}', reference[field])
                        assert reference[field] == crop[field], (platform, field, filetype)
                    assert crop['draw_source'] == 'region' and int(crop['region_draws']) > 0
                    zoom_samples.append(crop)
                guarded = cases['adaptive_preview_ui-region-controls']
                assert guarded['job'] == learned['job'] and guarded['version'] == candidate
                assert guarded['live_edits'] == '1' and guarded['stale_draws'] == '0'
                assert guarded['draw_source'] == 'region' and int(guarded['region_draws']) > 0
                assert re.fullmatch('[0-9a-f]{64}', guarded['native_film_sha256'])
                assert guarded['native_film_sha256'] == guarded['native_viewer_sha256']
                assert guarded['native_film_sha256'] == cases['adaptive_preview_ui-region-ref']['native_film_sha256']
                zoom_samples.append(guarded)
                switched = cases['adaptive_preview_ui-region-key']
                assert switched['version'] == candidate
                if check_output:
                    check_switch_output(cases)
                    fit = cases['adaptive_preview_ui-region-fit']
                    assert fit['version'] == candidate and fit['job'] == learned['job']
                    assert 0 < float(fit['withdraw_s']) < 4. and not fit['region_pixels']
                    for field in ('native_film_sha256', 'native_viewer_sha256'):
                        assert fit[field] == cases['adaptive_preview_ui-region-ref'][field]
                else:
                    assert switched['job'] == learned['job']
                assert switched['draw_source'] == 'region' and int(switched['region_draws']) > 0
                assert switched['cold_processes'] == '0' and float(switched['drawn_s']) > 0
                assert float(switched['paint_to_key_s']) >= 0 and not switched['handoff_drift_px']
                assert 0 < float(switched['scene_switch']) < float(switched['switch_fit_s'])
            else:
                for tag, version in [('old', baseline), ('new', candidate), ('new2', candidate), ('old2', baseline)]:
                    binding = cases['preview_binding_benchmark-' + tag]
                    assert binding['version'] == version and binding['job'] == learned['job']
                    assert binding['bind_trials'] == '10'
                    assert int(binding['bind_previous_reads']) == (10 if version == baseline else 0)
                    assert all(float(binding['bind_' + k + '_ms']) > 0 for k in ('replace', 'film', 'mask'))
            zoom_samples.extend((zoom_old2, zoom_new2, learned))
            for after in (zoom, zoom_new2, learned):
                assert int(after['cold_processes']) in (0, 1)
                if after['launched']:
                    assert after['launched'] in ('True', 'False')
                    assert int(after['cold_processes']) == (after['launched'] == 'True')
                    if after['launched'] == 'True':
                        assert float(after['remaining_s']) >= float(after['budget_s']) > 0
                if after['draw_source'] == 'tile':
                    assert after['cold_processes'] == '1'
        for row in chain.from_iterable(live_pairs):
            assert row['still_rendering_at_keypress'] == 'True'
            assert 0 < float(row['scene_switch']) < float(row['switch_fit_s'])
        for row in zoom_samples:
            if row['draw_source'] == 'region':
                assert check_regions and (check_output or row['version'] == candidate)
                assert row['cold_processes'] == '0'
                assert 0 < int(row['region_pixels']) <= 3_000_000
                assert 0 < float(row['region_s']) < float(row['drawn_s']) < float(row['zoom_viewer_s'])
            else:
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
        check_reused_exports(cases)
    else:
        kinds.extend(f'portrait_r{i}' for i in range(1, 5))
    check_exports(cases, kinds)
    print('PASS', platform, len(rows), 'installed processes,', len(kinds), 'matched full six-card exports')


if candidate == '1.5.1-beta.12' and args.platform in (None, 'macOS-15'):
    with (folder / f'{candidate}-mac-control.csv').open(newline='', encoding='utf-8') as data:
        control = list(csv.DictReader(data))
    assert len({r['job'] for r in control}) == 1
    order = ['allow1', 'auto1', 'auto2', 'allow2', 'auto3', 'allow3', 'allow4', 'auto4']
    assert [r['test'].removeprefix('adaptive_preview_ui-') for r in control] == order
    for tag, row in zip(order, control):
        assert row['installer_sha256'] == hashes[candidate] and row['version'] == candidate
        assert row['platform'].startswith('macOS-15') and row['blender'] == '5.3.1'
        assert row['exit'] == row['python_context_warnings'] == '0'
        allowed = tag.startswith('allow')
        assert allowed == (float(row['budget_s']) == 0)
        assert row['launched'] == str(allowed) and int(row['cold_processes']) == allowed
        assert 0 < float(row['drawn_s']) < float(row['zoom_viewer_s'])
        assert 0 <= float(row['handoff_drift_px']) < 3
    print('PASS macOS-15 same-installation parallel detail control, 4 pairs')
