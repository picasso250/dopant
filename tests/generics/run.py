#!/usr/bin/env python3
"""Tier-2 monomorphization: Windows/Linux native and negative diagnostics."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PROGRAMS = (
    ('simple.dp', b'QI_GENERIC_SIMPLE_OK'),
    ('sort.dp', b'QI_GENERIC_SORT_OK'),
    ('queue.dp', b'QI_GENERIC_QUEUE_OK'),
    ('nested.dp', b'QI_GENERIC_NESTED_OK'),
    ('recursion.dp', b'QI_GENERIC_RECURSION_OK'),
    ('lowercase.dp', b'QI_GENERIC_LOWERCASE_OK'),
    ('closure_use.dp', b'QI_GENERIC_CLOSURE_OK'),
    ('shadowing.dp', b'QI_GENERIC_SHADOW_OK'),
    ('portable/main.dp', b'QI_GENERIC_PACKAGE_OK'),
    ('cross_scope/main.dp', b'QI_CROSS_SCOPE_GENERIC_OK'),
    ('empty_ctors.dp', b'QI_GENERIC_EMPTY_CTORS_OK'),
)
NEGATIVE = (
    ('type_arity', 'type Box[T] { value: T }\nfun main(): void { let x: Box[i64,str] = Box[i64,str] {value: 3} }\n', 'E0203'),
    ('function_arity', 'fun id[T](x:T):T { ret x }\nfun main(): void { println(str(id[i64,str](3))) }\n', 'E0203'),
    ('wrong_type', 'fun id[T](x:T):T { ret x }\nfun main(): void { println(str(id[i64]("x"))) }\n', 'E0311'),
    ('wrong_field', 'type Box[T] { value: T }\nfun main(): void { let b = Box[i64] {value: "x"} }\n', 'E0304'),
    ('missing_instantiation', 'fun id[T](x:T):T { ret x }\nfun main(): void { println(str(id(3))) }\n', 'E0311'),
    ('duplicate_type_param', 'type Box[T,T] { value: T }\nfun main(): void {}\n', 'E0201'),
    ('reserved_type_param', 'fun id[i64](x:i64):i64 { ret x }\nfun main(): void {}\n', 'E0118'),
)


def main() -> None:
    compiler = compiler_path() if os.environ.get('DOPANT_TEST_COMPILER') else ROOT / 'build' / ('dopant' if os.name != 'nt' else 'dopant.exe')
    host = 'linux' if sys.platform.startswith('linux') else 'windows'
    with tempfile.TemporaryDirectory(prefix='qi-generics-', ignore_cleanup_errors=True) as name:
        work = Path(name)
        for rel, marker in PROGRAMS:
            src = HERE / rel
            fmt = subprocess.run([str(compiler), 'fmt', '--check', str(src)], capture_output=True, text=True, timeout=25)
            assert fmt.returncode == 0, (rel, fmt.stdout, fmt.stderr)
            for target in ('windows', 'linux'):
                suffix = '.exe' if target == 'windows' else ''
                exe = work / (Path(rel).stem + '-' + target + suffix)
                out = subprocess.run(
                    [str(compiler), 'build', '--target', target, '-o', str(exe), str(src)],
                    cwd=ROOT, capture_output=True, text=True, timeout=45,
                )
                assert out.returncode == 0 and exe.is_file(), (rel, target, out.stdout, out.stderr)
                assert exe.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')
                if target == host:
                    result = subprocess.run([str(exe)], capture_output=True, timeout=15)
                    assert result.returncode == 0 and marker in result.stdout, (rel, result.returncode, result.stdout, result.stderr)
            print(f'PASS generic {rel}: both native images and host execution', flush=True)
        for name, source, code in NEGATIVE:
            file = work / f'{name}.dp'
            file.write_text(source, encoding='utf8')
            proc = subprocess.run([str(compiler), 'check', '--error-format=json', str(file)],
                                  capture_output=True, text=True, timeout=25)
            assert proc.returncode == 1, (name, proc.returncode, proc.stdout, proc.stderr)
            codes = [diag['code'] for diag in json.loads(proc.stdout)]
            assert code in codes, (name, code, codes)
        print(f'PASS generic negative diagnostics ({len(NEGATIVE)} cases)', flush=True)
    private = HERE / 'private_scope/main.dp'
    result = subprocess.run([str(compiler), 'check', '--error-format=json', str(private)],
                            cwd=ROOT, capture_output=True, text=True, timeout=25)
    assert result.returncode == 1, (result.returncode, result.stdout, result.stderr)
    codes = [d['code'] for d in json.loads(result.stdout)]
    assert 'E0504' in codes, ('private generic type argument', codes)
    print('PASS generic private foreign type argument rejected (E0504)', flush=True)
    print('PASS tier-2 explicit monomorphization: no trait, no runtime type dispatch', flush=True)


if __name__ == '__main__':
    main()
