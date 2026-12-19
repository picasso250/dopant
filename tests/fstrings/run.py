#!/usr/bin/env python3
"""Native string interpolation: parse, type-check, exact output, and formatting."""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tests'))
from dopant_runner import compiler_path
QI = compiler_path()
HOST = 'windows' if sys.platform.startswith('win') else 'linux'


def run(*args: object, good: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([str(QI), *(str(x) for x in args)], cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    assert (result.returncode == 0) == good, (args, result.returncode, result.stdout, result.stderr)
    return result


def main() -> None:
    source = HERE / 'fstring_smoke.dp'
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='qi-fstr-',
                                     ignore_cleanup_errors=True) as td:
        work = Path(td)
        for target in ('windows', 'linux'):
            run('check', '--target', target, source)
            binary = work / ('string.exe' if target == 'windows' else 'string-elf')
            run('build', '--target', target, '-o', binary, source)
            assert binary.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')
            if target == HOST:
                result = subprocess.run([str(binary)], cwd=ROOT, capture_output=True,
                                        text=True, timeout=20)
                assert result.returncode == 0 and result.stdout.strip() == 'FSTR_OK', (result.stdout, result.stderr)
        print('PASS f-strings: native Windows/Linux images, i64/u8/bool/str/f32/f64, nested expressions, once-only evaluation')

        formatted = run('fmt', '--stdout', source).stdout
        assert 'f"{m["red"] ?? 0},{m["blue"] ?? 0}"' in formatted, formatted
        assert 'f"{f"{a}"}"' in formatted, formatted
        normalized = work / 'fmt.dp'
        normalized.write_text(formatted, encoding='utf8')
        assert run('fmt', '--stdout', normalized).stdout == formatted
        run('check', normalized)
        assert (chr(92) + 'n{a}') in formatted and '{a},{b}' in formatted
        print('PASS f-strings: fmt preserves nested quotes and escapes, reaches fixed point and recompiles')

        broken_cases = [
            ('let s = itoa(42)', 'E0311'),
            ('let s = str(list[i64]{ 1 })', 'E0304'),
            ('let s = str()', 'E0312'),
            ('let s = str(1, 2)', 'E0312'),
            ('let s = f"{}"', 'E0101'),
            ('let s = f"bad }"', 'E0101'),
            ('let s = f"{1"', 'E0001'),
            ('let s = f"' + chr(92) + 'z"', 'E0002'),
            ('let s = f"{1 2}"', 'E0101'),
            ('let xs = list[i64]{ 1 }\n    let s = f"{xs}"', 'E0304'),
        ]
        for index, (body, expected) in enumerate(broken_cases):
            file = work / f'bad-{index}.dp'
            file.write_text('fun main(): void {\n    ' + body + '\n}\n', encoding='utf8')
            result = run('check', '--error-format=json', file, good=False)
            codes = [d['code'] for d in json.loads(result.stdout)]
            assert expected in codes, (body, expected, codes)
        for signature, code in (
            ('fun (p: P) str(): i64 { ret 1 }', 'E0304'),
            ('fun (p: P) str(n: i64): str { ret "x" }', 'E0304'),
        ):
            file = work / 'bad_method.dp'
            file.write_text('type P { n: i64 }' + chr(10) + signature + chr(10)
                            + 'fun main() { println(str(P { n: 1 })) }', encoding='utf8')
            errors = json.loads(run('check', '--error-format=json', file, good=False).stdout)
            assert code in [d['code'] for d in errors], errors
        file = work / 'retired_error.dp'
        file.write_text('fun fail(): !void { err "bad" }' + chr(10)
            + 'fun main() { match fail() { ok(_) => {} err(e) => println(e.message()) } }', encoding='utf8')
        errors = json.loads(run('check', '--error-format=json', file, good=False).stdout)
        assert 'E0311' in [d['code'] for d in errors], errors
        # An ordinary user method named message no longer participates in error formatting.
        file = work / 'ordinary_method.dp'
        file.write_text('''enum Old { Bad }
fun (e: Old) message(): str { ret "ordinary" }
fun fail(): !void { err Old.Bad }
fun main() {
    assert(Old.Bad.message() == "ordinary")
    match fail() {
        ok(_) => panic("expected error")
        err(e) => assert(str(e) == "Old.Bad")
    }
}
''', encoding='utf8')
        image = work / ('ordinary.exe' if HOST == 'windows' else 'ordinary')
        run('build', '-o', image, file)
        result = subprocess.run([str(image)], capture_output=True, text=True, timeout=20)
        assert result.returncode == 0, (result.stdout, result.stderr)
        print('PASS retired builtins: itoa and error.message rejected; ordinary message methods not dynamically dispatched')
        pkg = work / 'private_fmt'
        pkg.mkdir()
        (pkg / 'private_fmt.dp').write_text('pub type P { n: i64 }' + chr(10)
            + 'fun (p: P) str(): str { ret "private" }', encoding='utf8')
        file = work / 'private.dp'
        file.write_text('import "private_fmt"' + chr(10)
            + 'fun main() { println(str(private_fmt.P { n: 1 })) }', encoding='utf8')
        errors = json.loads(run('check', '--error-format=json', file, good=False).stdout)
        assert 'E0504' in [d['code'] for d in errors], errors
        print('PASS str conversion: rejects wrong method signatures and private cross-package methods')
        print('PASS f-strings: rejects empty/unterminated/bad-escape/trailing-token/unsupported-value holes')


if __name__ == '__main__':
    main()
