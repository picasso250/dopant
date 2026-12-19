#!/usr/bin/env python3
"""Direct map-pair iteration: semantics, diagnostics, native PE/ELF and fmt."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
import dopant_runner


def call(compiler: Path, *args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
    p = subprocess.run([str(compiler), *[str(a) for a in args]],
                       cwd=ROOT, text=True, capture_output=True, timeout=35)
    assert (p.returncode == 0) == ok, (args, p.stdout, p.stderr)
    return p


def error_case(compiler: Path, work: Path, name: str, source: str, code: str, phrase: str) -> None:
    file = work / name
    file.write_text(source, encoding='utf-8')
    result = call(compiler, 'check', file, ok=False)
    assert f'error[{code}]' in result.stdout and phrase in result.stdout, result.stdout
    j = call(compiler, 'check', '--error-format=json', file, ok=False)
    data = json.loads(j.stdout)
    assert code in str(data), data


def main() -> None:
    compiler = dopant_runner.compiler_path()
    source = HERE / 'features.dp'
    for target in ('windows', 'linux'):
        call(compiler, 'check', '--target', target, source)
    result = call(compiler, 'test', source)
    assert '2 passed, 0 failed' in result.stdout, result.stdout
    print('PASS map pairs: native tests, empty, key types, mutation/GC, nested, break/continue')

    with tempfile.TemporaryDirectory(prefix='qi-map-pairs-', dir=ROOT / 'build',
                                     ignore_cleanup_errors=True) as temp:
        work = Path(temp)
        for target in ('windows', 'linux'):
            output = work / ('map-pairs.exe' if target == 'windows' else 'map-pairs-elf')
            call(compiler, 'build', '--target', target, '-o', output, source)
            data = output.read_bytes()
            assert data.startswith(b'MZ' if target == 'windows' else b'\x7fELF')
            if (sys.platform.startswith('win') and target == 'windows') or (sys.platform.startswith('linux') and target == 'linux'):
                result = subprocess.run([str(output)], cwd=work, capture_output=True,
                                        text=True, timeout=15)
                assert result.returncode == 0 and result.stdout.strip() == 'QI_MAP_PAIRS_OK', (result.stdout, result.stderr)
        print('PASS map pairs: native Windows PE / Linux ELF builds and host execution')
        indexing = HERE / 'indexing.dp'
        for target in ('windows', 'linux'):
            call(compiler, 'check', '--target', target, indexing)
            image = work / ('index.exe' if target == 'windows' else 'index-elf')
            call(compiler, 'build', '--target', target, '-o', image, indexing)
            assert image.read_bytes().startswith(b'MZ' if target == 'windows' else b'ELF')
            if (sys.platform.startswith('win') and target == 'windows') or (sys.platform.startswith('linux') and target == 'linux'):
                result = subprocess.run([str(image)], cwd=work, capture_output=True, text=True, timeout=15)
                assert result.returncode == 0 and result.stdout.strip() == 'QI_MAP_INDEX_OK', (result.stdout, result.stderr)
        print('PASS map indexing: get option, insert/overwrite, nested map, u8 keys/values on both targets')
        error_case(compiler, work, 'removed-get.dp', """fun f(): void {
    let m: map[str, i64] = map[str, i64]{}
    let x = m.get("x")
}
""", 'E0311', 'use m[k] instead')
        error_case(compiler, work, 'removed-set.dp', """fun f(): void {
    let m: map[str, i64] = map[str, i64]{}
    m.set("x", 1)
}
""", 'E0311', 'use m[k] = v instead')
        error_case(compiler, work, 'index-wrong-key.dp', '''fun f(): void {
    let m: map[str, i64] = map[str, i64]{}
    let x = m[3]
}
''', 'E0310', 'map subscript key type mismatch')
        error_case(compiler, work, 'index-wrong-value.dp', '''fun f(): void {
    let m: map[str, i64] = map[str, i64]{}
    m["x"] = "wrong"
}
''', 'E0304', 'map assignment value type mismatch')
        error_case(compiler, work, 'index-no-compound.dp', '''fun f(): void {
    let m: map[str, i64] = map[str, i64]{}
    m["x"] += 1
}
''', 'E0317', 'map indexing does not support compound assignment')


        error_case(compiler, work, 'pairs-on-list.dp', '''fun f(): void {
    let xs = list[i64]{ 1, 2, 3 }
    for k, v in xs { print(str(k)) }
}
''', 'E0310', 'requires map[K, V]')
        error_case(compiler, work, 'pairs-on-int.dp', '''fun f(): void {
    for k, v in 3 { print(str(k)) }
}
''', 'E0310', 'requires map[K, V]')
        error_case(compiler, work, 'duplicate-pairs.dp', '''fun f(): void {
    let m: map[str, i64] = map[str, i64]{}
    for k, k in m { print(k) }
}
''', 'E0307', 'duplicate map iteration binding')
        error_case(compiler, work, 'single-on-map.dp', '''fun f(): void {
    let m: map[str, i64] = map[str, i64]{}
    for k in m { print(k) }
}
''', 'E0310', 'cannot iterate over type')
        print('PASS map pairs: non-map, duplicate bindings and single-variable rejection')

        ugly = work / 'ugly.dp'
        ugly.write_text('''fun f():void {
let m:map[str,i64]=map[str, i64]{ "one": 1 }
for  k,v  in m {
println(k+str(v))
}
}
''', encoding='utf8')
        normalized = call(compiler, 'fmt', '--stdout', ugly).stdout
        assert '    for k, v in m {' in normalized, normalized
        ugly.write_text(normalized, encoding='utf8')
        assert call(compiler, 'fmt', '--stdout', ugly).stdout == normalized
        call(compiler, 'check', ugly)
        print('PASS map pairs: canonical syntax, formatter fixed point and check')
    print('PASS for k, v in map[K, V]')


if __name__ == '__main__':
    main()
