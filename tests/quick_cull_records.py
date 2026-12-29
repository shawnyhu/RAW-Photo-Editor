# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the archived Quick Cull test results and same-job render comparisons."""
from collections import defaultdict
import csv
import hashlib
from pathlib import Path
import re
import sys

if not __debug__:
    raise RuntimeError('Run without -O')

version = '1.5.1-beta.5'
digests = {version: hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),
           '1.5.0': '37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f'}
path = Path(__file__).parents[1] / 'docs' / 'benchmarks' / f'{version}-validation.csv'
tests = {'quick_cull_state', 'gallery_filter_scope', 'cull_decode', 'native_install_smoke',
         'quick_cull_ui', 'viewer_navigation_ui'}
by_job = defaultdict(list)
with path.open(encoding='utf8', newline='') as stream:
    for row in csv.DictReader(stream):
        assert row['installer_sha256'] == digests[row['version']]
        assert row['python_context_warnings'] == '0'
        by_job[row['run'], row['job'], row['platform']].append(row)

passed = set()
for (run, job, platform), rows in by_job.items():
    assert len(rows) == 10 and all(row['blender'] == '5.3.1' for row in rows)
    assert {r['test'] for r in rows if not r['input']} == tests
    failures = [row['test'] for row in rows if row['exit'] != '0']
    if run == '52450835428':
        # Initial harness checked literal temp paths instead of resolved paths.
        assert failures in ([], ['quick_cull_state'])
    else:
        assert not failures, (job, failures)
        passed.add(platform.split('.')[0])
    for kind in ('JPEG', 'DNG'):
        pair = [row for row in rows if row['input'] == kind]
        assert len(pair) == 2 and {r['version'] for r in pair} == set(digests)
        for row in pair:
            assert (row['width'], row['height'], row['film'], row['grain']) == (
                '3072', '2048', 'fujifilm_eterna_250', 'Production')
        for field in ('mask_sha256', 'film_sha256', 'jpeg_pixels_sha256'):
            assert re.fullmatch('[0-9a-f]{64}', pair[0][field]) and pair[0][field] == pair[1][field]

assert any(x.startswith('Windows-') for x in passed) and {'macOS-15', 'macOS-26'} <= passed
print(f'PASS {len(by_job)*2} same-job comparisons, including the earlier path-test run')
