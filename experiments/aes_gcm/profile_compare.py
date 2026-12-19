#!/usr/bin/env python3
"""Independent Qi AES-GCM component benchmarks; no Go implementation references."""
from pathlib import Path
import json
import os
import random
import statistics
import subprocess

assert os.name == 'nt', 'Qi QueryPerformanceCounter profile requires Windows'
root = Path(__file__).resolve().parents[2]
bench = root / 'build' / 'aes-gcm-bench'
bench.mkdir(exist_ok=True)
exe = root / 'build' / 'aes_gcm_profile.exe'
subprocess.run([str(root/'build/dopant.exe'), 'build', '-o', str(exe), str(root/'experiments/aes_gcm/profile')], cwd=root, check=True)


def call(mode, source, repetitions):
    cp = subprocess.run([str(exe), mode, str(source), str(repetitions)], cwd=root,
                        capture_output=True, text=True, check=True, timeout=90)
    result = dict(line.split('=', 1) for line in cp.stdout.splitlines())
    return int(result['elapsed_ns']) / 1e9, result['result']


def calibrate(mode, source):
    reps = 2
    while True:
        seconds, _ = call(mode, source, reps)
        if seconds > .05 or reps >= 3000000:
            break
        reps = min(3000000, max(reps * 2, int(reps*.12/max(seconds,1e-6))))
    return max(1, min(3000000, int(reps * .15 / max(seconds, .00001))))


modes = ['ctr', 'ghash', 'tag', 'auto', 'alloc', 'copy', 'append']
results = {}
for n in [1024, 16384, 1048576]:
    source = bench / f'input_{n}.bin'
    source.write_bytes(random.Random(20261206+n).randbytes(n))
    reps = {mode: calibrate(mode, source) for mode in modes}
    samples = {mode: [] for mode in modes}
    outputs = {}
    # Each mode executes in a separate process, rotating order to reduce drift.
    for run in range(7):
        for mode in modes[run % len(modes):] + modes[:run % len(modes)]:
            duration, digest = call(mode, source, reps[mode])
            samples[mode].append(duration)
            assert mode not in outputs or outputs[mode] == digest, mode
            outputs[mode] = digest
    medians = {mode: statistics.median(samples[mode]) for mode in modes}
    ns_per_byte = {mode: medians[mode] * 1e9 / (n * reps[mode]) for mode in modes}
    mib = {mode: 1e9 / (ns_per_byte[mode] * 1048576) for mode in modes}
    results[str(n)] = {'reps': reps, 'seconds': samples, 'MiBps': mib, 'ns_per_byte': ns_per_byte, 'results': outputs}
    print(f'{n:>8d}: ' + ' '.join(f'{mode}={mib[mode]:.1f}MiB/s' for mode in modes), flush=True)
output = bench/'components.json'
output.write_text(json.dumps(results, indent=2)+'\n', encoding='utf-8')
print('saved', output)
