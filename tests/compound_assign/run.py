#!/usr/bin/env python3
"""Compound assignment `*= /= %= &= |= ^= <<= >>=`: semantics, formatting and diagnostics."""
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

EXPECTED = """18
4
1
2
10
9
48
12
-4
15
20
160
70
1
"""


def qi(*args: str, ok: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run([str(COMPILER), *[str(x) for x in args]], cwd=ROOT,
                       capture_output=True, text=True, timeout=60)
    assert (p.returncode == 0) == ok, (args, p.returncode, p.stdout[:400], p.stderr[:400])
    return p


def error_case(work: Path, name: str, body: str, code: str, message: str) -> None:
    source = work / (name + '.dp')
    source.write_text(body, encoding='utf8')
    out = qi('check', '--error-format=json', source, ok=False)
    diags = json.loads(out.stdout)
    assert diags and diags[0]['code'] == code, (name, diags[:3])
    assert message in diags[0]['message'], (name, diags[:3])


def main() -> None:
    source = HERE / 'compound_assign.dp'
    for target in ('windows', 'linux'):
        qi('check', '--target', target, source)
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='compound-assign-') as folder:
        work = Path(folder)
        target = work / ('compound_assign' + ('.exe' if HOST == 'windows' else ''))
        qi('build', '-o', target, source)
        p = subprocess.run([str(target)], cwd=work, capture_output=True, text=True, timeout=10)
        assert p.returncode == 0 and p.stderr == '', (p.returncode, p.stdout, p.stderr)
        assert p.stdout == EXPECTED, (p.stdout, EXPECTED)

        byte_source = HERE / 'u8.dp'
        for platform in ('windows', 'linux'):
            byte_exe = work / ('u8-' + platform + ('.exe' if platform == 'windows' else ''))
            qi('build', '--target', platform, '-o', byte_exe, byte_source)
            if platform == HOST:
                result = subprocess.run([str(byte_exe)], cwd=work, capture_output=True, text=True, timeout=10)
                assert result.returncode == 0 and result.stdout.strip() == 'QI_U8_COMPOUND_OK', (result.returncode, result.stdout, result.stderr)
        for name, body, code, message in (
            ('bad_value', 'fun main(): void {\n    let a = 1\n    a *= "x"\n}\n',
             'E0304', "type mismatch in assignment to 'a'"),
            ('bad_shift', 'fun main(): void {\n    let a = 1\n    a <<= "x"\n}\n',
             'E0304', "type mismatch in assignment to 'a'"),
            ('bad_byte_float', 'fun main(): void { let b: u8 = 1\n b += 1.5\n }',
             'E0304', 'compound assignment to u8 requires integer operand'),
            ('bad_byte_bool', 'fun main(): void { let b: u8 = 1\n b ^= true\n }',
             'E0304', 'compound assignment to u8 requires integer operand'),
            ('bad_byte_narrow', 'fun main(): void { let b: u8 = 1\n let n = 300\n b = n\n }',
             'E0304', 'type mismatch in assignment'),
            ('bad_float_bitwise', 'fun main(): void {\n    let f: f64 = 2.0\n    f &= 1.0\n}\n',
             'E0304', "invalid target for '&='"),
        ):
            error_case(work, name, body, code, message)

        zero = work / 'zero.dp'
        zero.write_text('fun main(): void {\n    let b = 7\n    b %= 0\n}\n', encoding='utf8')
        zero_exe = work / ('zero' + ('.exe' if HOST == 'windows' else ''))
        qi('build', '-o', zero_exe, zero)
        z = subprocess.run([str(zero_exe)], cwd=work, capture_output=True, text=True, timeout=10)
        assert z.returncode == 1 and 'integer division by zero' in z.stdout and z.stderr == '', (
            z.returncode, z.stdout, z.stderr)

        for name, code, message in [
            ('byte_divzero', 'fun main(): void { let b: u8 = 1\n b /= 0\n }', 'integer division by zero'),
            ('byte_modzero', 'fun main(): void { let b: u8 = 1\n b %= 0\n }', 'integer division by zero'),
            ('byte_shift64', 'fun main(): void { let b: u8 = 1\n b <<= 64\n }', ''),
            ('byte_shift_negative', 'fun main(): void { let b: u8 = 1\n b >>= -1\n }', ''),
            ('byte_shrink', 'fun shrink(xs: list[u8]): i64 { xs.len = 0\n ret 1\n }\nfun main(): void { let xs: list[u8] = list[u8]{ 1, 2 }\n xs[1] += shrink(xs)\n }', 'list index out of bounds'),
        ]:
            bad = work / (name + '.dp')
            bad.write_text(code, encoding='utf8')
            image = work / (name + ('.exe' if HOST == 'windows' else ''))
            qi('build', '-o', image, bad)
            result = subprocess.run([str(image)], cwd=work, capture_output=True, text=True, timeout=10)
            assert result.returncode == 1 and message in result.stdout, (name, result.returncode, result.stdout, result.stderr)
        print('PASS u8 compound: ten operators, integer RHS, wrap, local/field/list/pointer, once-only evaluation, grow/shrink, traps')

        messy = work / 'messy.dp'
        messy.write_text(
            'fun main():void{\nlet a=6\na*=2\na/=3\na%=2\na&=3\na|=8\na^=1\na<<=2\na>>=1\nprintln(str(a))\n}\n',
            encoding='utf8')
        normalized = qi('fmt', '--stdout', str(messy)).stdout
        assert '    a *= 2\n    a /= 3\n    a %= 2\n    a &= 3\n    a |= 8\n    a ^= 1\n    a <<= 2\n    a >>= 1\n' in normalized, normalized
        messy.write_text(normalized, encoding='utf8')
        assert qi('fmt', '--stdout', str(messy)).stdout == normalized
        qi('check', str(messy))
    print('PASS compound_assign: *= /= %= &= |= ^= <<= >>= semantics, once-only LHS, formatting and diagnostics')


if __name__ == '__main__':
    main()
