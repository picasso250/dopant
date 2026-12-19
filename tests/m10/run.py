#!/usr/bin/env python3
"""M10: compiler preflight and source-located runtime checks."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ.get('DOPANT_TEST_COMPILER', ROOT / 'build' / 'dopant.exe')).resolve()
HOST = 'linux' if sys.platform.startswith('linux') else 'windows'


def qi(*args: str, ok: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run([str(COMPILER), *[str(x) for x in args]], cwd=ROOT,
                       capture_output=True, text=True, timeout=30)
    assert (p.returncode == 0) == ok, (args, p.returncode, p.stdout[:400], p.stderr[:200])
    return p


def run_case(work: Path, name: str, body: str, error: str, line: int) -> None:
    source = work / (name + '.dp')
    source.write_text(body, encoding='utf8')
    qi('check', source)
    target = work / (name + ('.exe' if HOST == 'windows' else ''))
    qi('build', '-o', target, source)
    p = subprocess.run([str(target)], cwd=work, capture_output=True, text=True, timeout=10)
    expected = f'{error} at {source}:{line}:'
    assert p.returncode == 1 and p.stderr == '' and p.stdout.startswith(expected), (name, p.returncode, p.stdout, p.stderr)
    assert p.stdout.endswith('\n') and p.stdout.count('\n') == 1, (name, p.stdout)


def error_case(work: Path, name: str, source_text: str, code: str, message: str,
               line: int | None = None) -> None:
    source = work / (name + '.dp')
    source.write_text(source_text, encoding='utf8')
    out = qi('check', '--error-format=json', source, ok=False)
    diags = json.loads(out.stdout)
    assert diags and diags[0]['code'] == code, (name, diags[:3])
    assert message in diags[0]['message'], (name, diags[:2])
    if line is not None:
        assert diags[0]['line'] == line, (name, diags[0])


def main() -> None:
    source = HERE / 'smoke.dp'
    for target in ('windows', 'linux'):
        qi('check', '--target', target, source)
        with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='m10-smoke-') as folder:
            suffix = '.exe' if target == 'windows' else ''
            out = Path(folder) / ('smoke' + suffix)
            qi('build', '--target', target, '-o', out, source)
            assert out.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')
            if target == HOST:
                p = subprocess.run([str(out)], capture_output=True, text=True, timeout=10)
                assert p.returncode == 0 and p.stdout.strip() == 'QI_M10_OK', (p.returncode, p.stdout)
    print('PASS M10: normal division/remainder/indexing and both native targets')

    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='m10-fail-') as folder:
        work = Path(folder)
        run_case(work, 'divzero', (HERE/'divzero.dp').read_text('utf8'),
                 'RUNTIME ERROR: integer division by zero', 4)
        run_case(work, 'overflow', (HERE/'overflow.dp').read_text('utf8'),
                 'RUNTIME ERROR: integer division overflow', 4)
        run_case(work, 'oob', (HERE/'oob.dp').read_text('utf8'),
                 'RUNTIME ERROR: list index out of bounds', 3)
        run_case(work, 'u8_divzero', (HERE/'u8_divzero.dp').read_text('utf8'),
                 'RUNTIME ERROR: integer division by zero', 4)
        run_case(work, 'modzero', 'fun main(): void {\n    let a = 8\n    let b = 0\n    println(str(a % b))\n}\n',
                 'RUNTIME ERROR: integer division by zero', 4)
        run_case(work, 'modoverflow', 'fun main(): void {\n    let a = -9223372036854775808\n    let b = -1\n    println(str(a % b))\n}\n',
                 'RUNTIME ERROR: integer division overflow', 4)
        run_case(work, 'str_oob', 'fun main(): void {\n    let s = "abc"\n    println(str(s[5]))\n}\n',
                 'RUNTIME ERROR: str index out of bounds', 3)
        run_case(work, 'list_write', 'fun main(): void {\n    let xs = list[i64]{ 1 }\n    xs[3] = 9\n}\n',
                 'RUNTIME ERROR: list index out of bounds', 3)
        run_case(work, 'list_compound', 'fun main(): void {\n    let xs = list[i64]{ 1 }\n    xs[3] += 9\n}\n',
                 'RUNTIME ERROR: list index out of bounds', 3)
        run_case(work, 'slice_oob', 'fun main(): void {\n    let xs = list[i64]{ 1, 2 }\n    let s = xs[0..1]\n    println(str(s[3]))\n}\n',
                 'RUNTIME ERROR: view index out of bounds', 4)
        run_case(work, 'list_range', 'fun main(): void {\n    let xs = list[i64]{ 1, 2 }\n    let s = xs[0..3]\n}\n',
                 'RUNTIME ERROR: list slice out of bounds', 3)
        print('PASS M10: 11 distinct runtime traps report source location and exit 1')

        error_case(work, 'deep', 'fun main(): void {\nlet x = ' + '(' * 4000 + '1' + ')' * 4000 + '\n}\n',
                   'E0120', 'nesting exceeds 256 levels', 2)
        error_case(work, 'deep_brackets', 'fun main(): void {' + chr(10) + 'let x = ' + '[' * 300 + '1' + ']' * 300 + chr(10) + '}' + chr(10),
                   'E0120', 'nesting exceeds 256 levels', 2)
        error_case(work, 'long', 'fun main(): void {\nlet x = ' + '1+' * 50000 + '1\n}\n',
                   'E0120', 'exceeds 4096 tokens', 2)
        error_case(work, 'brace', 'type S {\n    x: i64\n\nfun main(): void {\n    println("hi")\n}\n',
                   'E0121', "expected '}'", 1)
        # An unclosed function should not suppress diagnostics in later funcs.
        error_src = 'fun a(): void {\nlet x = 1\nfun b(): void {\nlet y = never_defined\n}\n'
        path = work / 'recovery.dp'
        path.write_text(error_src, encoding='utf8')
        out = qi('check', '--error-format=json', path, ok=False)
        ds = json.loads(out.stdout)
        assert ds[0]['code'] == 'E0121' and any(x['code']=='E0306' for x in ds), ds
        print('PASS M10: 4000-level parentheses, 50000-term addition, missing brace and recovery')

    print('PASS M10 runtime failure reliability')


if __name__ == '__main__':
    main()
