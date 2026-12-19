#!/usr/bin/env python3
"""Open error ABI regression: M9.2 suites migrated from inferred error sets.

Unlike the retired inference contract, changing callee implementation must
NOT force caller changes. Exercise failure identity and payload on both images.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
HOST = 'windows' if sys.platform.startswith('win') else 'linux'
EXAMPLES = [
    ('native_smoke.dp', 'QI_M9_2_NATIVE_OK'),
    ('native_vars.dp', 'QI_M9_2_VARS_OK'),
    ('cross_pkg.dp', 'QI_M9_2_CROSS_OK'),
    ('native_net.dp', 'QI_M9_2_NET_OK'),
]


def qi(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run([str(COMPILER), *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, timeout=35)
    assert (proc.returncode == 0) == success, (args, proc.stdout[:2000], proc.stderr)
    return proc


def negative(work: Path, source: str, code: str) -> None:
    path = work / 'invalid.dp'
    path.write_text(source, encoding='utf8')
    result = qi('check', '--error-format=json', path, success=False)
    codes = [item['code'] for item in json.loads(result.stdout)]
    assert code in codes, (code, codes, result.stdout[:2500])


def execute(work: Path, name: str, source: str, expect: str) -> None:
    file = work / (name + '.dp')
    file.write_text(source, encoding='utf8')
    image = work / (name + ('.exe' if HOST == 'windows' else ''))
    qi('build', '-o', image, file)
    result = subprocess.run([str(image)], cwd=ROOT, capture_output=True,
                            text=True, timeout=20)
    assert result.returncode == 0 and result.stdout.strip() == expect, (
        name, result.returncode, result.stdout, result.stderr)


def main() -> None:
    assert COMPILER.is_file(), 'build Qi with python build.py first'
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='open-errors-',
                                     ignore_cleanup_errors=True) as dirname:
        work = Path(dirname)
        for name, expected in EXAMPLES:
            source = HERE / name
            for target in ('windows', 'linux'):
                qi('check', '--target', target, source)
                binary = work / f'{Path(name).stem}-{target}'
                if target == 'windows':
                    binary = binary.with_suffix('.exe')
                qi('build', '--target', target, '-o', binary, source)
                assert binary.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')
                if target == HOST:
                    result = subprocess.run([str(binary)], cwd=ROOT,
                                            capture_output=True, text=True, timeout=20)
                    assert result.returncode == 0 and result.stdout.strip() == expected, (
                        name, result.returncode, result.stdout, result.stderr)
        print('PASS open !T: filesystem/TCP/cross-package identity, values, PE/ELF')

        # A signature remains stable when the implementation gains a new source of failure.
        before = '''enum Original { A }
enum Later { B }
fun extra(): !i64 { err Later.B }
fun service(): !i64 { err Original.A }
fun main(): void {
    match service() {
        ok(_) => panic("unexpected success")
        err(e) => println(str(e))
    }
}
'''
        execute(work, 'before', before, 'Original.A')
        after = before.replace('fun service(): !i64 { err Original.A }',
                               'fun service(): !i64 {\n    let x = extra()?\n    ret x\n}')
        execute(work, 'after', after, 'Later.B')
        print('PASS open !T: changed internal error origin, unchanged signature and caller')

        private_dir = work / 'privacy'
        private_dir.mkdir()
        pkg_dir = private_dir / 'lib'
        pkg_dir.mkdir()
        (pkg_dir / 'lib.dp').write_text('''enum Secret { Hidden(i64) }
pub fun sample(): !i64 { err Secret.Hidden(42) }
''', encoding='utf8')
        (private_dir / 'main.dp').write_text('''import "lib"
fun main(): void {
    match lib.sample() {
        ok(_) => panic("bad")
        err(e) => assert(str(e) == "lib.Secret.Hidden")
    }
    println("PRIVATE_OK")
}
''', encoding='utf8')
        file = private_dir / 'main.dp'
        image = work / ('private.exe' if HOST == 'windows' else 'private')
        qi('build', '-o', image, file)
        result = subprocess.run([str(image)], cwd=ROOT, capture_output=True,
                                text=True, timeout=20)
        assert result.returncode == 0 and result.stdout.strip() == 'PRIVATE_OK', result.stdout
        print('PASS open !T: private errors may remain private across package boundaries')

        negative(work, '''fun invalid(): !i64 { ret "unexpected" }
''', 'E0305')
        negative(work, '''fun broken(): !i64 {
    let x: option[i64] = some(1)
    ret x?
}
''', 'E0406')
        negative(work, '''enum MyError { Oops }
fun f(): !i64 { err MyError.Oops }
fun main(): void {
    match f() { ok(n) => println(str(n)) }
}
''', 'E0401')
        negative(work, '''fun main(): void {
    let a: !i64 = 0
    match a { ok(v) => println(str(v)), err(_) => {} }
}
''', 'E0122')
        negative(work, '''enum E { A }
fun f(): !i64 { err E.A }
fun main(): void {
    match f() { ok(n) => {}, err(e) => e.as(Nonexistent) }
}
''', 'E0203')
        print('PASS open !T: invalid successful return, option mismatch, exhaustive match, typing, projection diagnostics')
    print('PASS open error carrier; retired inferred error-set tests replaced by stable ABI checks')


if __name__ == '__main__':
    main()
