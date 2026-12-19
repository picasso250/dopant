#!/usr/bin/env python3
"""Verify Dopant self-hosting: build Gen 2 and prove Gen 2 == Gen 3.

Run test.py separately for behavioral tests. --cold rebuilds the live Python seed.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import subprocess
import sys
import time

from build import BUILD, ROOT, STAGE2_SOURCES, EXE_EXT, compile_self, sha256_file


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cold', action='store_true', help='rebuild the live Python seed before verifying')
    args = parser.parse_args()
    start = time.perf_counter()
    command = [sys.executable, str(ROOT / 'build.py')]
    if args.cold:
        command.append('--cold')
    print('=== VERIFY: build current Gen 2 ===', flush=True)
    subprocess.run(command, cwd=ROOT, check=True)

    gen2 = BUILD / 'gen2' / f'dopant{EXE_EXT}'
    gen3 = BUILD / 'gen3' / f'dopant{EXE_EXT}'
    final = BUILD / f'dopant{EXE_EXT}'
    print('=== VERIFY: Gen 2 compiles the same Stage 2 sources ===', flush=True)
    seconds = compile_self(gen2, gen3, STAGE2_SOURCES)
    if gen2.read_bytes() != gen3.read_bytes():
        raise RuntimeError(f'Fixed-point mismatch: gen2={sha256_file(gen2)}, gen3={sha256_file(gen3)}')

    # Publish a verification record only *after* byte comparison succeeds.
    # Ordinary build.py always records fixed_point: null.
    report_path = BUILD / 'metrics' / 'bootstrap.json'
    report = json.loads(report_path.read_text('utf8'))
    if report.get('schema') != 4 or report.get('fixed_point') is not None:
        raise RuntimeError('Unexpected build report: expected an unverified schema-4 build')
    report['fixed_point'] = True
    report['phase_count'] += 1
    report['total_seconds'] = round(time.perf_counter() - start, 6)
    report['measured_at_utc'] = datetime.now(timezone.utc).isoformat()
    report['stages']['stage2_gen3'] = {
        'binary': gen3.relative_to(ROOT).as_posix(),
        'seconds': round(seconds, 6),
        'cached': False,
        'bytes': gen3.stat().st_size,
        'sha256': sha256_file(gen3),
    }
    # Gen 3 is byte-identical to the already published Gen 2; no need to
    # replace the compiler used by subsequent tests.
    if sha256_file(final) != sha256_file(gen3):
        raise RuntimeError('Published compiler does not match verified Gen 3')
    temp = report_path.with_suffix('.tmp')
    temp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
    temp.replace(report_path)
    print(f'VERIFIED: byte-identical fixed point; {gen2.stat().st_size:,} bytes; {report["total_seconds"]:.3f}s', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
