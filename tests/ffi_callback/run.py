#!/usr/bin/env python3
"""Raw code address: native ABI, data-pointer casts, and rejected captures."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / 'experiments' / 'dopant_win32_callback'
COMPILER = Path(os.environ.get('DOPANT_TEST_COMPILER', str(ROOT / 'build' / ('dopant.exe' if os.name == 'nt' else 'dopant'))))

# Every case must produce a real compiler error rather than silently yielding
# the address of a closure descriptor, builtin, main, or non-Win64-ABI function.
NEGATIVE = (
    ('main', 'fun main(): void { let p = ptr(main) }', 'E0312'),
    ('closure', 'fun main(): void { let f = fun(x: i64): i64 { ret x }; let p = ptr(f) }', 'E0312'),
    ('lambda', 'fun main(): void { let p = ptr(fun(): i64 { ret 1 }) }', 'E0312'),
    ('value', 'fun main(): void { let p = ptr(123) }', 'E0312'),
    ('arity', 'fun main(): void { let p = ptr() }', 'E0312'),
    ('arg_str', 'fun bad(s: str): i64 { ret s.len }\nfun main(): void { let p = ptr(bad) }', 'E0312'),
    ('arg_float', 'fun bad(x: f64): i64 { ret 7 }\nfun main(): void { let p = ptr(bad) }', 'E0312'),
    ('arg_managed_struct', 'type S { name: str }\nfun bad(s: S): i64 { ret 0 }\nfun main(): void { let p = ptr(bad) }', 'E0312'),
    ('arg_nested_struct', 'type P { n: i64 }\ntype S { p: P }\nfun bad(s: S): i64 { ret 0 }\nfun main(): void { let p = ptr(bad) }', 'E0312'),
    ('arg_list_struct', 'type S { items: list[i64] }\nfun bad(s: S): i64 { ret 0 }\nfun main(): void { let p = ptr(bad) }', 'E0312'),
    ('ret_struct', 'type S { n: i64 }\nfun bad(): S { ret S { n: 0 } }\nfun main(): void { let p = ptr(bad) }', 'E0312'),
    ('ret_str', 'fun bad(): str { ret "oops" }\nfun main(): void { let p = ptr(bad) }', 'E0312'),
    ('local_shadow', 'fun f(x: i64): i64 { ret x }\nfun main(): void { let f = 13; let p = ptr(f) }', 'E0312'),
    ('method', 'type S { n: i64 }\nfun (s: S) probe(x: i64): i64 { ret s.n + x }\nfun main(): void { let p = ptr(probe) }', 'E0312'),
    ('extern', 'extern "kernel32.dll" fun GetLastError(): i64\nfun main(): void { let p = ptr(GetLastError) }', 'E0312'),
)


def check(*args: str, ok: int = 0, marker: bytes | None = None) -> None:
    run = subprocess.run([str(COMPILER), *args], cwd=ROOT, capture_output=True, timeout=40)
    assert run.returncode == ok, (args, run.returncode, run.stdout, run.stderr)
    if marker is not None:
        assert marker in run.stdout, (args, marker, run.stdout)


def main() -> None:
    host = 'windows' if os.name == 'nt' else 'linux'
    for rel in ('addr_probe.dp', 'enum_windows.dp', 'enum_locales.dp', 'wndproc.dp'):
        check('fmt', '--check', str(DEMO / rel))

    with tempfile.TemporaryDirectory(prefix='qi-fnptr-', ignore_cleanup_errors=True) as name:
        temp = Path(name)
        # Raw function address works as a compile-time symbol reference on both
        # native image targets; no wrapper is executed at runtime.
        src = DEMO / 'addr_probe.dp'
        for target in ('windows', 'linux'):
            output = temp / ('fnaddr.exe' if target == 'windows' else 'fnaddr')
            check('build', '--target', target, '-o', str(output), str(src))
            assert output.is_file()
            if target == host:
                run = subprocess.run([str(output)], capture_output=True, timeout=10)
                assert run.returncode == 0 and b'QI_RAW_ADDR_OK' in run.stdout, (run.returncode, run.stdout, run.stderr)
        print('PASS raw top-level function address: PE/ELF compilation and native execution', flush=True)

        for target in ('windows', 'linux'):
            output = temp / ('borrow.exe' if target == 'windows' else 'borrow')
            check('build', '--target', target, '-o', str(output), str(Path(__file__).with_name('borrow.dp')))
            if target == host:
                run = subprocess.run([str(output)], capture_output=True, timeout=10)
                assert run.returncode == 0 and b'QI_FOREIGN_STRUCT_OK' in run.stdout, (run.returncode, run.stdout, run.stderr)
        print('PASS borrowed scalar struct: foreign stack memory, field reads/writes, canary, fifth parameter', flush=True)

        # Foreign Win64 call back into Qi without using an interactive desktop.
        if os.name == 'nt':
            output = temp / 'locale_callback.exe'
            check('build', '--target', 'windows', '-o', str(output), str(DEMO / 'enum_locales.dp'))
            run = subprocess.run([str(output)], capture_output=True, timeout=10)
            assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)
            assert b'QI_NATIVE_ABI_CALLBACK_OK' in run.stdout and b'QI_NATIVE_ABI_EXIT_OK' in run.stdout, run.stdout
            print('PASS kernel32 EnumSystemLocalesEx synchronously calls real Dopant function', flush=True)
        else:
            print('SKIP Windows-specific callback execution on non-Windows host', flush=True)

        # Ordinary raw byte-buffer address can be placed in a Win64 structure,
        # but ptr(f) must not quietly accept function descriptors.
        raw = temp / 'raw_ptr.dp'
        raw.write_text("fun main(): void {\n    let s = \"ok\"\n    let p = ptr(s.data)\n    assert(p != 0)\n}\n", encoding="utf8")
        output = temp / ('raw_ptr.exe' if host == 'windows' else 'raw_ptr')
        check('build', '--target', host, '-o', str(output), str(raw))
        assert subprocess.run([str(output)], capture_output=True, timeout=10).returncode == 0
        print('PASS raw data pointer cast is nonzero', flush=True)

        for label, source, expected in NEGATIVE:
            path = temp / f'{label}.dp'
            path.write_text(source.replace(chr(92) + "n", "\n").replace("; ", "\n    ") + "\n", encoding="utf8")
            result = subprocess.run([str(COMPILER), 'check', '--error-format=json', str(path)],
                                    cwd=ROOT, capture_output=True, text=True, timeout=15)
            assert result.returncode == 1, (label, result.returncode, result.stdout, result.stderr)
            codes = [diag['code'] for diag in json.loads(result.stdout)]
            assert expected in codes, (label, expected, codes, result.stdout)
        print(f'PASS function address negative diagnostics ({len(NEGATIVE)} cases)', flush=True)

    print('PASS raw function pointer FFI: no closure ABI cross-over', flush=True)


if __name__ == '__main__':
    main()
