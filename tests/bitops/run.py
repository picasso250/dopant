#!/usr/bin/env python3
"""Bitwise xor `^` and complement `~`: semantics, precedence, formatting and diagnostics."""
from __future__ import annotations

import json
import os
import random
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ.get('DOPANT_TEST_COMPILER', ROOT / 'build' / 'dopant.exe')).resolve()
HOST = 'linux' if sys.platform.startswith('linux') else 'windows'

EXPECTED = """4
0
-1
-1
0
-1
7
-1
0
-9223372036854775808
9223372036854775807
5
239
-1
-256
6
1
2
4
5
-1
-4
"""


def qi(*args: str, ok: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run([str(COMPILER), *[str(x) for x in args]], cwd=ROOT,
                       capture_output=True, text=True, timeout=60)
    assert (p.returncode == 0) == ok, (args, p.returncode, p.stdout[:400], p.stderr[:400])
    return p


def error_case(work: Path, name: str, body: str, message: str) -> None:
    source = work / (name + '.dp')
    source.write_text(body, encoding='utf8')
    out = qi('check', '--error-format=json', source, ok=False)
    diags = json.loads(out.stdout)
    assert diags and diags[0]['code'] == 'E0313', (name, diags[:3])
    assert message in diags[0]['message'], (name, diags[:3])


def compact_immediate_oracle(work: Path) -> None:
    # Check the imm8/imm32 sign-extension boundaries and full-width fallback
    # using an independent Python oracle. Test expression and branch lowering.
    rng = random.Random(20261209)
    limits = [-(1 << 63), -(1 << 31)-1, -(1 << 31), -129, -128, -1, 0,
              1, 127, 128, (1 << 31)-1, 1 << 31, (1 << 32)-1, (1 << 63)-1]
    def signed(n: int) -> int:
        return (n + (1 << 63)) % (1 << 64) - (1 << 63)
    ops = {
        '+': lambda a, b: signed(a+b), '-': lambda a, b: signed(a-b),
        '&': lambda a, b: a&b, '|': lambda a, b: a|b, '^': lambda a, b: a^b,
        '==': lambda a, b: a==b, '!=': lambda a, b: a!=b, '<': lambda a, b: a<b,
        '>': lambda a, b: a>b, '<=': lambda a, b: a<=b, '>=': lambda a, b: a>=b,
    }
    lines = ['fun touch(c: list[i64], x: i64): i64 {',
             '    c[0] += 1', '    ret x', '}', 'fun main() {', '    let c = list[i64]{ 0 }']
    count = 0
    for b in limits:
        for a in (b, rng.choice(limits), rng.randrange(-(1 << 63), 1 << 63)):
            for op, fn in ops.items():
                v = fn(a, b)
                expected = str(v).lower()
                expr = f'touch(c, {a}) {op} {b}'
                lines.append(f'    assert(({expr}) == {expected})')
                count += 1
                if isinstance(v, bool):
                    lines.append(f'    if {expr} {{ assert({expected}) }} else {{ assert(!{expected}) }}')
                    count += 1
    lines += [f'    assert(c[0] == {count})',
              '    let b: u8 = 255', '    let w: u32 = 4294967295',
              '    assert(b + 1 == 256 && w + 1 == 4294967296)',
              '    assert(w > 2147483647 && w == 4294967295)',
              '    assert((w & 0x80000000) == 2147483648)',
              '    println("QI_COMPACT_IMMEDIATE_OK")', '}']
    src = work / 'compact.dp'
    src.write_text(chr(10).join(lines) + chr(10), encoding='utf8')
    for target in ('windows', 'linux'):
        image = work / ('compact-' + target + ('.exe' if target == 'windows' else ''))
        qi('build', '--target', target, '-o', image, src)
        if target == HOST:
            p = subprocess.run([str(image)], capture_output=True, text=True, timeout=15)
            assert p.returncode == 0 and p.stdout.strip() == 'QI_COMPACT_IMMEDIATE_OK', (p.returncode, p.stdout, p.stderr)
    print(f'PASS compact immediates: {count} independent integer checks, once-only evaluation, unsigned widening, PE + ELF')


def main() -> None:
    source = HERE / 'bitops.dp'
    for target in ('windows', 'linux'):
        qi('check', '--target', target, source)
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='bitops-') as folder:
        work = Path(folder)
        compact_immediate_oracle(work)
        target = work / ('bitops' + ('.exe' if HOST == 'windows' else ''))
        qi('build', '-o', target, source)
        p = subprocess.run([str(target)], cwd=work, capture_output=True, text=True, timeout=10)
        assert p.returncode == 0 and p.stderr == '', (p.returncode, p.stdout, p.stderr)
        assert p.stdout == EXPECTED, (p.stdout, EXPECTED)

        for name, body, message in (
            ('not_bool', 'fun main(): void {\n    let x = ~true\n}\n', "unary '~' requires integer operand"),
            ('xor_str', 'fun main(): void {\n    let x = "a" ^ "b"\n}\n', "operator '^' requires integer operand"),
            ('xor_bool', 'fun main(): void {\n    let x = true ^ false\n}\n', "operator '^' requires integer operand"),
        ):
            error_case(work, name, body, message)

        messy = work / 'messy.dp'
        messy.write_text('fun main():void{\nlet a=1^2\nlet b=~ a\nlet c=a^ ~b\nprintln(str(c))\n}\n',
                         encoding='utf8')
        normalized = qi('fmt', '--stdout', str(messy)).stdout
        assert '    let a = 1 ^ 2\n    let b = ~a\n    let c = a ^ ~b\n' in normalized, normalized
        messy.write_text(normalized, encoding='utf8')
        assert qi('fmt', '--stdout', str(messy)).stdout == normalized
        qi('check', str(messy))
    print('PASS bitops: ^ and ~ semantics, precedence, u8 widening, formatting and diagnostics')


if __name__ == '__main__':
    main()
