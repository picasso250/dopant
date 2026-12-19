#!/usr/bin/env python3
"""Measure Stage2's structured and legacy text-assembly backends head-to-head.

All samples build identical source, without a compiler cache. The legacy
--asm-only timing is diagnostic only; it is NOT a subset of the structured
pipeline. Every generated self-host binary and intermediate ASM is checked.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform == 'win32' else 'dopant')
OUTPUT = ROOT / 'build/metrics/compile-perf.json'
sys.path.insert(0, str(ROOT))
from build import STAGE2_SOURCES  # keep measured sources in sync with bootstrap


def measure(command: list[str]) -> float:
    start = time.perf_counter()
    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=45)
    elapsed = time.perf_counter() - start
    if result.returncode:
        raise RuntimeError(f'compiler failed ({result.returncode}): {result.stderr.decode("utf8", errors="replace")[:1000]}')
    return elapsed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=int, default=5)
    args = parser.parse_args()
    if not (2 <= args.runs <= 30):
        parser.error('--runs must be 2..30')
    source = list(STAGE2_SOURCES)
    folder = ROOT / 'build/perf'
    folder.mkdir(parents=True, exist_ok=True)
    asm_only = folder / 'only.asm'
    asm_full = folder / 'full.asm'
    exe = folder / ('compiler.exe' if sys.platform == 'win32' else 'compiler')
    legacy = folder / ('compiler-legacy.exe' if sys.platform == 'win32' else 'compiler-legacy')
    steps = {
        'check': [str(COMPILER), 'check', '--std-root', 'std', *source],
        'legacy_emit_asm_only': [str(COMPILER), 'build', '--std-root', 'std', '--asm-only', '--asm', str(asm_only), *source],
        'structured_native': [str(COMPILER), 'build', '--std-root', 'std', '-o', str(exe), *source],
        'legacy_native': [str(COMPILER), 'build', '--std-root', 'std', '--legacy-asm', '--asm', str(asm_full), '-o', str(legacy), *source],
    }
    # One warm-up before timing; reverse order on alternating rounds.
    for cmd in steps.values():
        measure(cmd)
    samples: dict[str, list[float]] = {name: [] for name in steps}
    for i in range(args.runs):
        names = list(steps)
        if i % 2 == 1:
            names.reverse()
        for name in names:
            samples[name].append(round(measure(steps[name]), 6))
    if asm_only.read_bytes() != asm_full.read_bytes():
        raise RuntimeError('--asm-only and normal build generated different assembly')
    expected = hashlib.sha256(COMPILER.read_bytes()).hexdigest()
    actual = hashlib.sha256(exe.read_bytes()).hexdigest()
    legacy_hash = hashlib.sha256(legacy.read_bytes()).hexdigest()
    if actual != legacy_hash:
        raise RuntimeError(f'backends differ: structured={actual[:12]} vs legacy={legacy_hash[:12]}')
    if expected != actual:
        raise RuntimeError(f'self-hosted compiler is not byte-identical (fixed-point failure): installed={expected[:12]} vs rebuilt={actual[:12]}')
    # The benchmarked compiler lives in build/perf/, not build/. Its default
    # ../std discovery path therefore differs from the installed compiler.
    # Keep the input check meaningful by passing the real standard-library root.
    result = subprocess.run([str(exe), 'check', '--std-root', str(ROOT / 'std'),
                             'tests/metrics/cases/even_sum/dopant.dp'],
                            cwd=ROOT, capture_output=True, timeout=15)
    if result.returncode or result.stdout.strip() != b'OK':
        detail = (result.stdout + result.stderr).decode('utf8', errors='replace')[:700]
        raise RuntimeError('benchmarked compiler fails ordinary source check: ' + detail)
    medians = {name: round(statistics.median(times), 6) for name, times in samples.items()}
    record = {
        'schema': 1, 'platform': sys.platform,
        'measured_at_utc': datetime.now(timezone.utc).isoformat(),
        'runs': args.runs, 'source_files': list(source), 'compiler_sha256': expected,
        'source_sha256': hashlib.sha256(b''.join((ROOT / p).read_bytes() for p in source)).hexdigest(),
        'samples_seconds': samples, 'median_seconds': medians,
        'binary_bytes': exe.stat().st_size, 'asm_bytes': asm_only.stat().st_size,
        'legacy_binary_bytes': legacy.stat().st_size,
        'fixed_point': True, 'asm_equivalence': True, 'backend_equivalence': True,
        'measurement_note': 'Real compilation, no cache. Structured and legacy backends measured separately on identical sources; --asm-only measures legacy text emission only.',
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(record, indent=2) + '\n', 'utf8')
    for name, value in medians.items():
        print(f'{name:<16} median {value:.3f}s ({args.runs} runs)')
    print(f"Fixed-point: yes; both backends byte-identical; binary {record['binary_bytes']:,} bytes")
    print(f'Report: {OUTPUT.relative_to(ROOT)}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f'PERF FAIL: {exc}', file=sys.stderr)
        sys.exit(1)
