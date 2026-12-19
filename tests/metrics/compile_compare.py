#!/usr/bin/env python3
"""Compare *compilation* on the same Windows host using C, Go, Rust, Qi.

All generated programs run and are checked. This benchmark compares fast
no-debug builds, NOT optimization quality or equivalent compiler codebases.
Go main package is recompiled on every sample by changing a trailing comment;
Go standard-library dependencies remain cached. Everything includes the
compiler process and final native link. None of the samples run with Qi's
Stage 1 bootstrap cache.

    python tests/metrics/compile_compare.py --runs 5
    python tests/metrics/compile_compare.py --sizes 200 1000 --runs 3
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / 'build' / 'metrics' / 'cross-compiler-inputs'
REPORT = ROOT / 'build' / 'metrics' / 'cross-compiler.json'
QI = ROOT / 'build' / ('dopant.exe' if sys.platform == 'win32' else 'dopant')
LANGS = ('c', 'go', 'rust', 'dopant')
EXT = {'c': 'c', 'go': 'go', 'rust': 'rs', 'dopant': 'dp'}
NL = chr(92) + 'n'  # literal backslash-n in a generated C string


def source(task: str, lang: str, n: int | None = None) -> Path:
    folder = DIR / task
    folder.mkdir(parents=True, exist_ok=True)
    result = folder / ('main.' + EXT[lang])
    if n is None:
        if lang == 'c':
            code = ('#include <stdio.h>\n#include <stdlib.h>\n#include <stdint.h>\n'
                    'int main(int argc, char **argv) {\n'
                    '  int64_t n = argc > 1 ? atoll(argv[1]) : 0, total = 0;\n'
                    '  for (int64_t i=0;i<=n;i++) if (i % 2 == 0) total += i;\n'
                    f'  printf("%lld{NL}", (long long)total);\n'
                    '  return 0;\n}\n')
            result.write_text(code, 'utf8')
        else:
            original = ROOT / 'tests' / 'metrics' / 'cases' / 'even_sum' / {'dopant': 'dopant.dp', 'rust': 'rust.rs', 'go': 'go.go'}[lang]
            shutil.copyfile(original, result)
    else:
        if n % 100 or n <= 0:
            raise ValueError('synthetic cases require positive multiples of 100')
        lines = []
        if lang == 'c':
            lines.extend(['#include <stdio.h>', '#include <stdint.h>'])
        elif lang == 'go':
            lines.extend(['package main', 'import "fmt"'])
        for i in range(n):
            expr = f'fn_{i-1}(x) + 1' if i % 100 else 'x + 1'
            if lang == 'c':
                lines.append(f'static long long fn_{i}(long long x) {{ return {expr}; }}')
            elif lang == 'go':
                lines.append(f'func fn_{i}(x int64) int64 {{ return {expr} }}')
            elif lang == 'rust':
                lines.append(f'fn fn_{i}(x: i64) -> i64 {{ {expr} }}')
            else:
                lines.append(f'fun fn_{i}(x: i64): i64 {{ ret {expr} }}')
        expr = ' + '.join(f'fn_{i}(0)' for i in range(99, n, 100))
        if lang == 'c':
            lines.append(f'int main(void) {{ printf("%lld{NL}", {expr}); return 0; }}')
        elif lang == 'go':
            lines.append(f'func main() {{ fmt.Println({expr}) }}')
        elif lang == 'rust':
            lines.append(f'fn main() {{ println!("{{}}", {expr}); }}')
        else:
            lines.append(f'fun main(): void {{ println(str({expr})) }}')
        result.write_text('\n'.join(lines) + '\n', 'utf8')
    return result


def compile_command(lang: str, src: Path, exe: Path) -> list[str]:
    if lang == 'c':
        return ['gcc', '-O0', '-g0', str(src), '-o', str(exe)]
    if lang == 'go':
        return ['go', 'build', '-o', str(exe), str(src)]
    if lang == 'rust':
        return ['rustc', '--edition=2021', '-C', 'opt-level=0', '-C', 'debuginfo=0', '-o', str(exe), str(src)]
    return [str(QI), 'build', '-o', str(exe), str(src)]


def measure(task: str, lang: str, n: int | None, runs: int) -> dict:
    src = source(task, lang, n)
    initial = src.read_bytes()
    exe = src.parent / (lang + '.exe' if sys.platform == 'win32' else lang + '.out')
    command = compile_command(lang, src, exe)
    times = []
    try:
        # Warm OS page cache. The Go source is deliberately different on every
        # iteration: otherwise `go build` may just reuse its old object file.
        for trial in range(runs + 1):
            if lang == 'go':
                src.write_bytes(initial + f'\n// forced_go_main_recompile_{task}_{trial}\n'.encode('utf8'))
            start = time.perf_counter()
            result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=110)
            elapsed = time.perf_counter() - start
            if result.returncode:
                raise RuntimeError(f'{task}/{lang}: compile failed: {result.stderr.decode("utf8", errors="replace")[:1300]}')
            if trial > 0:
                times.append(round(elapsed, 5))
    finally:
        if lang == 'go':
            src.write_bytes(initial)
    args = ['10'] if n is None else []
    expected = b'30\n' if n is None else (str(n) + '\n').encode()
    executed = subprocess.run([str(exe), *args], cwd=ROOT, capture_output=True, timeout=15)
    if executed.returncode or executed.stdout.replace(b'\r\n', b'\n') != expected or executed.stderr:
        raise RuntimeError(f'{task}/{lang}: wrong runtime behavior: {executed.returncode}, {executed.stdout!r}, {executed.stderr[:150]!r}')
    return {
        'median_seconds': round(statistics.median(times), 5),
        'samples_seconds': times,
        'binary_bytes': exe.stat().st_size,
        'source_bytes': len(initial),
        'source_lines': len(initial.splitlines()),
        'correct': True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sizes', nargs='+', type=int, default=[200, 1000, 2000, 8000])
    parser.add_argument('--runs', type=int, default=5)
    args = parser.parse_args()
    if args.runs < 2 or args.runs > 20:
        parser.error('--runs must be 2 to 20')
    if any(n <= 0 or n % 100 for n in args.sizes):
        parser.error('--sizes must be positive multiples of 100')
    if not QI.is_file():
        raise RuntimeError('Qi compiler missing; run python build.py first')
    for executable in ('gcc', 'go', 'rustc'):
        if shutil.which(executable) is None:
            raise RuntimeError(f'missing compiler {executable}')
    versions = {}
    for tool in ('gcc', 'go', 'rustc'):
        proc = subprocess.run([tool, '--version'] if tool != 'go' else ['go', 'version'], capture_output=True, text=True)
        versions[tool] = proc.stdout.splitlines()[0]
    sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True)
    report = {
        'schema': 1, 'date_utc': datetime.now(timezone.utc).isoformat(),
        'host': platform.platform(), 'git_revision': sha.stdout.strip(),
        'versions': versions,
        'modes': {'c': 'gcc -O0 -g0', 'go': 'go build (fresh main package, cached stdlib)',
                  'rust': 'rustc -C opt-level=0 -C debuginfo=0', 'dopant': 'dopant build (no cache)'},
        'note': 'Process launch, compilation and linking included; warm filesystem caches; synthetic functions are not representative of full compiler complexity.',
        'cases': {},
    }
    print('Task           C        Go       Rust     Qi       (seconds, medians)')
    for task, n in [('even_sum', None), *[(f'chain_{x}', x) for x in args.sizes]]:
        records = {}
        for lang in LANGS:
            records[lang] = measure(task, lang, n, args.runs)
        report['cases'][task] = records
        print(f'{task:<13} ' + '  '.join(f'{records[lang]["median_seconds"]:.3f}' for lang in LANGS), flush=True)
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', 'utf8')
    print('Behavior checked for every generated binary; report:', REPORT.relative_to(ROOT))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:

        print('COMPILE BENCH FAILED:', exc, file=sys.stderr)
        sys.exit(1)
