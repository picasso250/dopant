#!/usr/bin/env python3
"""D contract grammar: contextual pre/post together before the function body."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')


def qi(*args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
    p = subprocess.run([str(COMPILER), *(str(arg) for arg in args)],
                       cwd=ROOT, capture_output=True, text=True, timeout=25)
    assert (p.returncode == 0) == ok, (args, p.stdout, p.stderr)
    return p


def check_error(work: Path, name: str, src: str, code: str, snippet: str) -> None:
    f = work / name
    f.write_text(src, encoding='utf-8')
    p = qi('check', str(f), ok=False)
    assert f'error[{code}]' in p.stdout and snippet in p.stdout, p.stdout
    j = qi('check', '--error-format=json', str(f), ok=False)
    result = json.loads(j.stdout)
    assert code in str(result), result


def main() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='contracts-',
                                     ignore_cleanup_errors=True) as temp:
        w = Path(temp)
        valid = '''fun double(n: i64): i64
    pre n >= 0
    post result == n * 2
{
    if n == 0 { ret 0 }
    ret n * 2
}
fun named(pre: i64, post: i64): i64 { ret pre + post }
fun still_identifiers(requires: i64, ensures: i64): i64 {
    ret requires + ensures
}
fun main(): void {
    assert(double(0) == 0)
    assert(double(21) == 42)
    assert(named(1, 2) == 3)
    assert(still_identifiers(4, 5) == 9)
    println("PRE_POST_OK")
}
'''
        src = w / 'valid.dp'
        src.write_text(valid, encoding='utf-8')
        for target in ('windows', 'linux'):
            qi('check', '--target', target, str(src))
            output = w / ('contracts.exe' if target == 'windows' else 'contracts-elf')
            qi('build', '--target', target, '-o', str(output), str(src))
            binary = output.read_bytes()
            assert binary.startswith(b'MZ' if target == 'windows' else b'\x7fELF')
            if (sys.platform.startswith('win') and target == 'windows') or (sys.platform.startswith('linux') and target == 'linux'):
                p = subprocess.run([str(output)], cwd=ROOT, capture_output=True,
                                   text=True, timeout=10)
                assert p.returncode == 0 and p.stdout.strip() == 'PRE_POST_OK', (p.stdout, p.stderr)
        demo = ROOT / 'tests/contracts/native_smoke.dp'
        qi('check', '--target', 'windows', str(demo))
        qi('check', '--target', 'linux', str(demo))
        print('PASS D contracts: self-hosted native Windows and Linux output, multiple ret, contextual names')

        for old, new in [('requires', 'pre'), ('ensures', 'post')]:
            snippet = f'fun f(x: i64): i64\n    {old} x >= 0\n{{ ret x }}\n'
            check_error(w, f'old-{old}.dp', snippet, 'E0114', f"use '{new}'")
        check_error(w, 'after-body.dp', '''fun f(n: i64): i64 {
    ret n
}
post result >= 0
''', 'E0114', "before the function body")
        check_error(w, 'pre-after-body.dp', '''fun f(n: i64): i64 {
    ret n
}
pre n >= 0
''', 'E0114', "before the function body")
        check_error(w, 'single-require.dp', '''fun f(n: i64): i64
    require n >= 0
{
    ret n
}
''', 'E0101', 'require')
        print('PASS D contracts: legacy clauses, after-body clauses and single require rejected')

        check_error(w, 'pre-type.dp', '''fun f(n: i64): i64
    pre 7
{
    ret n
}
''', 'E0301', 'pre condition must be bool')
        check_error(w, 'post-type.dp', '''fun f(n: i64): i64
    post 7
{
    ret n
}
''', 'E0301', 'post condition must be bool')
        print('PASS D contracts: precise static type errors')

        for clause, source in [
            ('pre', '''fun f(n: i64): i64
    pre n > 0
{
    ret n
}
fun main(): void { f(0) }
'''),
            ('post', '''fun f(n: i64): i64
    post result > 0
{
    if n == 0 { ret 0 }
    ret n
}
fun main(): void { f(0) }
'''),
        ]:
            file = w / f'fail-{clause}.dp'
            file.write_text(source, encoding='utf-8')
            out = w / (f'fail-{clause}.exe' if sys.platform.startswith('win') else f'fail-{clause}')
            qi('build', '-o', str(out), str(file))
            p = subprocess.run([str(out)], cwd=ROOT, capture_output=True,
                               text=True, timeout=10)
            assert p.returncode != 0 and f'CONTRACT VIOLATION ({clause})' in (p.stdout + p.stderr), (clause, p.stdout, p.stderr)
        print('PASS D contracts: runtime pre entry and post on early ret')

        messy = '''fun double(n:i64):i64
pre n>=0
post result==n*2
{
ret n*2
}
'''
        fmt = w / 'messy.dp'
        fmt.write_text(messy, encoding='utf-8')
        normalized = qi('fmt', '--stdout', str(fmt)).stdout
        assert '    pre n >= 0\n    post result == n * 2\n{\n' in normalized, normalized
        fmt.write_text(normalized, encoding='utf-8')
        assert qi('fmt', '--stdout', str(fmt)).stdout == normalized
        qi('check', str(fmt))
        print('PASS D contracts: canonical formatter and byte-identical format fixed point')
    print('PASS native D pre/post header contract syntax')


if __name__ == '__main__':
    main()
