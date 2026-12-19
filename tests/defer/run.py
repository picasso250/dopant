#!/usr/bin/env python3
"""Native defer semantics on Windows and Linux; precise unsupported-form errors."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COMPILER = ROOT / 'build' / ('dopant.exe' if os.name == 'nt' else 'dopant')
HOST = 'windows' if os.name == 'nt' else 'linux'


def qi(*args: object, expect_ok: bool = True) -> str:
    proc = subprocess.run([str(COMPILER), *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, timeout=30)
    if expect_ok:
        assert proc.returncode == 0, (args, proc.stdout, proc.stderr)
    else:
        assert proc.returncode != 0, (args, proc.stdout, proc.stderr)
    return proc.stdout + proc.stderr


def main() -> None:
    assert COMPILER.is_file(), f'missing Qi compiler: {COMPILER}'
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='defer-', ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        for target in ('windows', 'linux'):
            qi('check', '--target', target, HERE / 'semantics.dp')
            qi('check', '--target', target, HERE / 'main.dp')
            exe = folder / ('main-' + target + ('.exe' if target == 'windows' else ''))
            qi('build', '--target', target, '-o', exe, HERE / 'main.dp')
            assert exe.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')
            if target == HOST:
                proc = subprocess.run([str(exe)], cwd=ROOT, capture_output=True,
                                      text=True, timeout=8)
                assert proc.returncode == 0 and proc.stdout == 'BEFORE\nCLEANUP\n', (proc.stdout, proc.stderr)
        test = qi('test', HERE / 'semantics.dp')
        assert '3 passed, 0 failed' in test, test
        print('PASS defer: LIFO, ?/err/ret/fallthrough, untouched return payload, and native main on both targets')

        negatives = (
            ('reserved-local', 'fun f(): void { let defer = 14 }', 'E0101'),
            ('reserved-fn', 'fun defer(): void {}', 'E0101'),
            ('fallible-call', 'fun g(): !i64 { ret 1 }\nfun f(): void { defer { g() } }', 'E0422'),
            ('nested', 'fun f(): void {\n    if true { defer { println("x") } }\n}\n', 'E0418'),
            ('loop', 'fun f(): void {\n    for i in 0..2 { defer { println("x") } }\n}\n', 'E0418'),
            ('two', 'fun f(): void {\n    defer { println("x")\n        println("y") }\n}\n', 'E0419'),
            ('return', 'fun f(): void {\n    defer { ret }\n}\n', 'E0419'),
            ('try', 'fun g(): !i64 { ret 1 }\nfun f(): !i64 {\n    defer { println(str(g()?)) }\n    ret 2\n}\n', 'E0420'),
            ('unhandled', 'fun g(): !i64 { ret 1 }\nfun f(): void {\n    defer { g() }\n}\n', 'E0422'),
        )
        for name, source, expected in negatives:
            file = folder / (name + '.dp')
            file.write_text(source, encoding='utf8')
            for target in ('windows', 'linux'):
                output = qi('check', '--target', target, file, expect_ok=False)
                assert expected in output, (name, target, expected, output)
        print('PASS defer: nine precise negative diagnostics on both targets')

        fmt = folder / 'formatted.dp'
        fmt.write_bytes((HERE / 'semantics.dp').read_bytes())
        qi('fmt', fmt)
        formatted = fmt.read_bytes()
        qi('fmt', fmt)
        assert fmt.read_bytes() == formatted
        qi('check', fmt)
        print('PASS defer: dopant fmt idempotent; formatted source compiles')


if __name__ == '__main__':
    main()
