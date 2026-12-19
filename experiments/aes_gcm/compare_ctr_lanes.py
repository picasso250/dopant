#!/usr/bin/env python3
"""Four-versus-eight-lane AES-NI A/B benchmark, same Qi wrappers and input."""
import json
import os
import random
import statistics
import subprocess
import sys
from pathlib import Path

assert os.name == 'nt', 'Windows QPC benchmark only'
root = Path(__file__).resolve().parents[2]
base = root/'build'/'aes-gcm-bench'
base.mkdir(exist_ok=True)
exe = root/'build'/'aes_gcm_profile.exe'
subprocess.run([str(root/'build/dopant.exe'), 'build', '-o', str(exe), str(root/'experiments/aes_gcm/profile')], check=True, cwd=root, capture_output=True)


def trial(mode, source, reps):
    run = subprocess.run([str(exe), mode, str(source), str(reps)], cwd=root, capture_output=True, text=True, timeout=90, check=True)
    fields = dict(line.split('=', 1) for line in run.stdout.strip().splitlines())
    return int(fields['elapsed_ns']) / 1e9, fields['result']


def calibrate(mode, source):
    n = 8
    while True:
        seconds, _ = trial(mode, source, n)
        if seconds >= .045 or n >= 1_500_000:
            break
        n = min(1_500_000, max(2*n, int(n*.09/max(seconds, 1e-6))))
    return min(1_500_000, max(1, int(n*.15/max(seconds,1e-6))))


modes = ['ctr', 'ctr8', 'seal', 'seal8']
crossover = sys.argv[1:] == ['--crossover']
assert not sys.argv[1:] or crossover, 'usage: compare_ctr_lanes.py [--crossover]'
sizes = (512, 2048, 4096, 8192, 32768, 65536) if crossover else (1024, 16384, 1048576)
result = {}
for size in sizes:
    source = base/f'input_{size}.bin'
    source.write_bytes(random.Random(20261206+size).randbytes(size))
    iterations = {m:calibrate(m, source) for m in modes}
    elapsed = {m:[] for m in modes}
    checksums = {}
    for n in range(9 if crossover else 11):
        order = modes.copy()
        random.Random(8800+n).shuffle(order)
        for m in order:
            seconds, checksum = trial(m, source, iterations[m])
            elapsed[m].append(seconds)
            if m in checksums:
                assert checksums[m] == checksum, (m,checksum,checksums[m])
            checksums[m] = checksum
    assert checksums['ctr'] == checksums['ctr8'], 'AES-CTR four/eight checksum mismatch'
    assert checksums['seal'] == checksums['seal8'], 'AES-GCM four/eight checksum mismatch'
    mib = {m:size*iterations[m]/statistics.median(elapsed[m])/1048576 for m in modes}
    print(f'{size:>8} bytes: CTR 4x {mib["ctr"]:.1f} / 8x {mib["ctr8"]:.1f} MiB/s '
          f'({mib["ctr8"]/mib["ctr"]:.3f}x); Seal 4x {mib["seal"]:.1f} / 8x {mib["seal8"]:.1f} MiB/s '
          f'({mib["seal8"]/mib["seal"]:.3f}x)',flush=True)
    result[str(size)] = {'reps':iterations,'seconds':elapsed,'MiB_per_second':mib,'eight_to_four_ctr':mib['ctr8']/mib['ctr'],
                          'eight_to_four_seal':mib['seal8']/mib['seal'],'checksums':checksums}
output = base/('ctr4_vs_ctr8_crossover.json' if crossover else 'ctr4_vs_ctr8.json')
output.write_text(json.dumps(result, indent=2)+'\n')
print('saved',output)
