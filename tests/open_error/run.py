#!/usr/bin/env python3
"""Open !T contract: native values, precise payload recovery, cross-target ABI."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
HOST = 'linux' if sys.platform.startswith('linux') else 'windows'


def qi(*args: object, success: bool = True) -> str:
    proc = subprocess.run([str(COMPILER), *[str(v) for v in args]], cwd=ROOT,
                          capture_output=True, text=True, timeout=35)
    assert (proc.returncode == 0) == success, (args, proc.returncode, proc.stdout[:4000], proc.stderr[:1000])
    return proc.stdout


def main() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='open-error-', ignore_cleanup_errors=True) as dirname:
        d = Path(dirname)
        for source, expected in ((HERE / 'open.dp', 'QI_OPEN_ERROR_OK'),
                                 (HERE / 'first_class.dp', 'QI_FIRST_CLASS_OK'),
                                 (HERE / 'error_stmt.dp', 'QI_ERR_STATEMENT_OK'),
                                 (HERE / 'selective.dp', 'QI_SELECTIVE_TRY_OK'),
                                 (HERE / 'selective_pkg.dp', 'QI_SELECTIVE_PKG_OK'),
                                 (HERE / 'typed_match.dp', 'QI_TYPED_MATCH_OK'),
                                 (HERE / 'register_abi.dp', 'QI_REGISTER_ABI_OK'),
                                 (HERE / 'conversion.dp', 'QI_ERROR_CONVERSION_OK')):
            for target in ('windows', 'linux'):
                qi('check', '--target', target, source)
                binary = d / (source.stem + '-' + target + ('.exe' if target == 'windows' else ''))
                qi('build', '--target', target, '-o', binary, source)
                assert binary.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF'), binary
                if target == HOST:
                    out = subprocess.run([str(binary)], cwd=ROOT, capture_output=True,
                                         text=True, timeout=15)
                    assert out.returncode == 0 and out.stdout.strip() == expected, (source, out.stdout, out.stderr)
        print('PASS open !T: eight host programs including zero-allocation register ABI, err statement, recoverable payload, PE & ELF')

        # A separately-named source simulates a nominal error moving
        # through a modern open !T function without losing its original value.
        typed = d / 'typed_lift.dp'
        typed.write_text('''enum E { Corrupt(str) }
fun low(): !i64 { err E.Corrupt("raw") }
fun high(): !i64 { ret low()? }
fun again(): !i64 { ret high()? }
fun main(): void {
    match again() {
        ok(_) => panic("should fail")
        err(e) => {
            assert(str(e) == "E.Corrupt")
            match e.as(E) {
                some(value) => match value {
                    E.Corrupt(msg) => assert(msg == "raw")
                }
                none => panic("lost nominal error")
            }
        }
    }
    println("QI_TYPED_LIFT_OK")
}
''', encoding='utf8')
        image = d / ('typed_lift.exe' if HOST == 'windows' else 'typed_lift')
        qi('build', '-o', image, typed)
        p = subprocess.run([str(image)], capture_output=True, text=True, timeout=15)
        assert p.returncode == 0 and p.stdout.strip() == 'QI_TYPED_LIFT_OK', (p.returncode, p.stdout, p.stderr)
        print('PASS open !T: nominal error preserves type and payload through hops')

        text_file = d / 'string_failure.dp'
        text_file.write_text('''fun low(): !i64 { err "disk full" }
fun high(): !i64 { ret low()? }
fun main(): void {
    match high() {
        ok(_) => panic("wrong")
        err(e) => {
            assert(str(e) == "disk full")
            assert(e.as(str) == some("disk full"))
            assert(!e.is(i64))
        }
    }
    println("QI_STRING_ERROR_OK")
}
''', encoding='utf8')
        image = d / ('string_failure.exe' if HOST == 'windows' else 'string_failure')
        qi('build', '-o', image, text_file)
        p = subprocess.run([str(image)], capture_output=True, text=True, timeout=15)
        assert p.returncode == 0 and p.stdout.strip() == 'QI_STRING_ERROR_OK', (p.returncode, p.stdout)
        print('PASS open !T: human-readable string errors pass unchanged through propagation')

        bad = d / 'invalid.dp'
        bad.write_text('''fun main(): void {
    let x: !i64 = 4
}
''', encoding='utf8')
        errors = json.loads(qi('check', '--error-format=json', bad, success=False))
        assert any(x['code'] == 'E0122' for x in errors), errors
        print('PASS open !T: return-only type syntax')
        # Return-only syntax, immediate consumption and alias/generic bypasses.
        header = 'fun f(): !i64 { ret 1 }\nfun g(): !void { ret }\n'
        restrictions = [
            ('fun main(): void { f() }', 'E0422'),
            ('fun main(): void { g() }', 'E0422'),
            ('fun old(): result[i64,str] { ret ok(1) }\nfun main(): void { old() }', 'E0122'),
            ('fun old(): result[i64,str] { ret ok(1) }\nfun main(): void { match true { true => old() false => old() } }', 'E0122'),
            ('fun main(): void { let x = f() }', 'E0422'),
            ('fun main(): void { let xs = list[i64]{ f() } }', 'E0422'),
            ('fun main(): void { let m = map[i64, i64]{ 1: f() } }', 'E0422'),
            ('fun main(): void { let x = some(f()) }', 'E0422'),
            ('fun use(x: i64): void {}\nfun main(): void { use(f()) }', 'E0422'),
            ('fun main(): void { let x = 0\n x = f() }', 'E0422'),
            ('type Box { x: !i64 }', 'E0122'),
            ('enum Box { X(!i64) }', 'E0122'),
            ('fun take(x: !i64): void {}', 'E0122'),
            ('fun main(): void { let xs: list[!i64] = list[i64]{} }', 'E0122'),
            ('fun main(): void { let xs: option[!i64] = none }', 'E0122'),
            ('fun main(): void { let x: result[i64,error] = f() }', 'E0122'),
            ('fun nested(): !!i64 { ret 1 }', 'E0122'),
            ('fun nested(): !list[!i64] { ret list[i64]{} }', 'E0122'),
            ('fun nested(): !i64 {}', 'E0205'),
            ('fun main(): void { let x = fun(): !i64 {} }', 'E0205'),
            ('fun id[T](x: T): T { ret x }\nfun main(): void { id[!i64](f()) }', 'E0122'),
            ('fun id[T](x: T): T { ret x }\nfun main(): void { id[i64](f()) }', 'E0422'),
        ]
        for source, code in restrictions:
            bad.write_text(header + source + '\n', encoding='utf8')
            errors = json.loads(qi('check', '--error-format=json', bad, success=False))
            assert code in [e['code'] for e in errors], (source, code, errors)
        print('PASS return-only !T: bare calls, storage, arguments, aliases, nested types, generic arguments and fallthrough rejected')
        negative_cases = [
            ('err "oops"', 'void', 'E0405'),
            ('err', '!i64', 'E0118'),
            ('ret fail("legacy")', '!i64', 'E0114'),
            ('ret err("bad")', '!i64', 'E0114'),
            ('ret ok(1)', '!i64', 'E0114'),
            ('let x = err("bad")', 'void', 'E0114'),
            ('let x = error()', 'void', 'E0312'),
            ('let x = error(1, 2)', 'void', 'E0312'),
            ('let x = error(println("bad"))', 'void', 'E0314'),
        ]
        for body, ret_type, code in negative_cases:
            bad.write_text('fun invalid(): ' + ret_type + ' {' + chr(10) + '    ' + body + chr(10) + '}' + chr(10), encoding='utf8')
            errors = json.loads(qi('check', '--error-format=json', bad, success=False))
            assert code in [x['code'] for x in errors], (body, errors)
        print('PASS err: invalid return type, missing payload, legacy syntax migration diagnostic')
        reserved = [
            'fun main(): void { let err = 1 }',
            'fun err(): void {}',
            'fun f(err: i64): void {}',
            'type X { err: i64 }',
            'enum X { err }',
            'fun main(): void { let x = err }',
        ]
        for source in reserved:
            bad.write_text(source, encoding='utf8')
            for target in ('windows', 'linux'):
                errors = json.loads(qi('check', '--target', target, '--error-format=json', bad, success=False))
                assert any(e['code'] == 'E0101' for e in errors), (source, target, errors)
        print('PASS reserved err: local, function, parameter, field, enum variant and bare expression rejected')

        typed_header = 'type LocalError { code: i64 }' + chr(10) + 'fun work(): !i64 { err LocalError { code: 42 } }' + chr(10)
        typed_negative = [
            ('ok(_) => 0 err(e: LocalError) => e.code', 'E0401'),
            ('ok(_) => 0 err(_: LocalError) => 1 err(_: LocalError) => 2 err(_) => 3', 'E0402'),
            ('ok(_) => 0 err(_) => 1 err(_: LocalError) => 2', 'E0402'),
            ('ok(_) => 0 err(_: Missing) => 1 err(_) => 2', 'E0401'),
            ('ok(_) => 0 err(_: void) => 1 err(_) => 2', 'E0401'),
            ('ok(_) => 0 err(_: error) => 1 err(_) => 2', 'E0401'),
            ('ok(_) => 0 err(e: LocalError) => e.missing err(_) => 2', 'E0309'),
        ]
        for arms, code in typed_negative:
            arms = arms.replace(' err(', chr(10) + ' err(')
            bad.write_text(typed_header + 'fun main() { let n = match work() { ' + arms + ' } }', encoding='utf8')
            errors = json.loads(qi('check', '--error-format=json', bad, success=False))
            assert code in [x['code'] for x in errors], (arms, errors)
        bad.write_text('fun old(): result[i64,str] { err "bad" }' + chr(10) + 'fun main() { match old() { ok(_) => {} err(_: str) => {} err(_) => {} } }', encoding='utf8')
        errors = json.loads(qi('check', '--error-format=json', bad, success=False))
        assert any(x['code'] == 'E0122' for x in errors), errors
        private_pkg = d / 'private_error'
        private_pkg.mkdir()
        (private_pkg / 'private_error.dp').write_text('type Hidden { code: i64 }' + chr(10) + 'pub fun fail(): !i64 { err Hidden { code: 42 } }', encoding='utf8')
        bad.write_text('import "private_error"' + chr(10) + 'fun main() { match private_error.fail() { ok(_) => {} err(e: private_error.Hidden) => println(str(e.code)) err(_) => {} } }', encoding='utf8')
        errors = json.loads(qi('check', '--error-format=json', bad, success=False))
        assert any(x['code'] == 'E0504' for x in errors), errors
        formatted_typed = qi('fmt', '--stdout', HERE / 'typed_match.dp')
        assert formatted_typed == (HERE / 'typed_match.dp').read_text(encoding='utf8')
        print('PASS typed error arms: open exhaustiveness, duplicates, ordering, invalid types, field checking and legacy result rejection')

        selective_negative = [
            ('let n = read()? { _ => 0 }', '!i64', 'E0401'),
            ('let n = read()? { Other.Missing(_) => 0 }', '!i64', 'E0401'),
            ('let n = read()? { E.NotFound(_) => "bad" }', '!i64', 'E0304'),
            ('let n = read()? { E.NotFound(_) => 0' + chr(10) + '        E.NotFound(_) => 1 }', '!i64', 'E0402'),
            ('let n = read()? { E.NotFound(_) => { println("recovering") } }', '!i64', 'E0304'),
            ('let n = read()? { E.NotFound(_) => 0 }', 'void', 'E0405'),
        ]
        header = 'enum E { NotFound(str) }' + chr(10) + 'fun read(): !i64 { err E.NotFound("missing") }' + chr(10)
        for body, ret_type, code in selective_negative:
            bad.write_text(header + 'fun invalid(): ' + ret_type + ' {' + chr(10) + '    ' + body + chr(10) + '    ret 1' + chr(10) + '}' + chr(10), encoding='utf8')
            errors = json.loads(qi('check', '--error-format=json', bad, success=False))
            assert code in [x['code'] for x in errors], (body, code, errors)
        print('PASS selective ?: wildcard/unknown/type/duplicate/fallthrough/invalid-context diagnostics')
        formatted = qi('fmt', '--stdout', HERE / 'selective.dp')
        fixed = d / 'fmt_selective.dp'
        fixed.write_text(formatted, encoding='utf8')
        assert qi('fmt', '--stdout', fixed) == formatted
        qi('check', fixed)
        print('PASS selective ?: formatter is byte-idempotent, output compiles')
    print('PASS open error language contract')


if __name__ == '__main__':
    main()
