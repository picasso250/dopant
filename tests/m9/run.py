#!/usr/bin/env python3
"""M9.1 integration: std namespace, target-specific Qi sources and regressions."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / 'build' / ('dopant' if sys.platform.startswith('linux') else 'dopant.exe')
HOST = 'linux' if sys.platform.startswith('linux') else 'windows'


def qi(*args: str, cwd: Path = ROOT, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([str(COMPILER), *map(str, args)], cwd=cwd,
                            capture_output=True, text=True, timeout=35)
    if success:
        assert result.returncode == 0, (args, result.stdout, result.stderr)
    else:
        assert result.returncode != 0, (args, 'unexpectedly succeeded', result.stdout)
    return result


def write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf8')
    return path


def check_run(executable: Path, expected: str, cwd: Path = ROOT) -> None:
    outcome = subprocess.run([str(executable)], cwd=cwd, capture_output=True, text=True, timeout=12)
    assert outcome.returncode == 0 and outcome.stdout.strip() == expected, (
        str(executable), outcome.returncode, outcome.stdout, outcome.stderr)


def main() -> None:
    assert COMPILER.is_file(), f'missing Qi compiler: {COMPILER}'
    with tempfile.TemporaryDirectory(prefix='qi-m9-', ignore_cleanup_errors=True) as td:
        work = Path(td)
        probe = write(work/'main.dp', '''import "std/os"
fun main(): void { println(os.platform()) }
''')
        # Independently of cwd and any shadowing ./std, use compiler std root.
        write(work/'std/os/os.dp', 'pub fun platform(): str { ret "SHADOW" }\n')
        for target in ('windows', 'linux'):
            qi('check', '--target', target, str(probe), cwd=work)
            suffix = '.exe' if target == 'windows' else ''
            binary = work/f'probe-{target}{suffix}'
            qi('build', '--target', target, '-o', str(binary), str(probe), cwd=work)
            assert binary.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')
            if target == HOST:
                check_run(binary, target, cwd=work)
        print('PASS M9.1 std/ resolution independent of caller cwd and local shadowing')

        # Explicit --std-root supports a relocated library; no silent fallback.
        custom = work/'installed-std'
        write(custom/'custompkg/hello.dp', 'pub fun number(): i64 { ret 73 }\n')
        custom_main = write(work/'custom_main.dp', '''import "std/custompkg"
fun main(): void { println(str(custompkg.number())) }
''')
        qi('check', str(custom_main), cwd=work, success=False)
        qi('check', '--std-root', str(custom), str(custom_main), cwd=work)
        relocated = work/('relocated.exe' if HOST == 'windows' else 'relocated')
        qi('build', '--std-root', str(custom), '-o', str(relocated), str(custom_main), cwd=work)
        check_run(relocated, '73', cwd=work)
        print('PASS M9.1 --std-root relocation and no silent fallback')

        # Imported directory: shared code plus exactly one OS implementation.
        pkg = work/'fixture'
        write(pkg/'public.dp', '''pub fun selected(): str { ret platform_value() }
''')
        write(pkg/'impl_windows.dp', 'fun platform_value(): str { ret "windows" }\n')
        write(pkg/'impl_linux.dp', 'fun platform_value(): str { ret "linux" }\n')
        package_main = write(work/'package_main.dp', '''import "fixture"
fun main(): void { println(fixture.selected()) }
''')
        for target in ('windows', 'linux'):
            qi('check', '--target', target, str(package_main))
            binary = work/f'package-{target}{"" if target == "linux" else ".exe"}'
            qi('build', '--target', target, '-o', str(binary), str(package_main))
            if target == HOST:
                check_run(binary, target)
        # Deliberately invalid syntax in non-selected variant must be ignored.
        write(pkg/'impl_linux.dp', '%% intentionally invalid Linux-only syntax\n')
        qi('check', '--target', 'windows', str(package_main))
        qi('check', '--target', 'linux', str(package_main), success=False)
        print('PASS M9.1 package imported sources select only --target implementation')

        # Root directory packages obey the same selection rule.
        root_pkg = work/'root_pkg'
        write(root_pkg/'main.dp', '''import "std/os"
fun main(): void { println(platform_value()) }
test "target selection" { assert(platform_value() == os.platform()) }
''')
        write(root_pkg/'flavor_windows.dp', 'fun platform_value(): str { ret "windows" }\n')
        write(root_pkg/'flavor_linux.dp', 'fun platform_value(): str { ret "linux" }\n')
        for target in ('windows', 'linux'):
            binary = work/f'root-{target}{"" if target == "linux" else ".exe"}'
            qi('build', '--target', target, '-o', str(binary), str(root_pkg))
            if target == HOST:
                check_run(binary, target)
        tested = qi('test', '--target', HOST, str(root_pkg))
        assert 'PASS' in tested.stdout or 'passed' in tested.stdout.lower(), tested.stdout
        other = 'linux' if HOST == 'windows' else 'windows'
        emitted = work/('target-test.exe' if other == 'windows' else 'target-test')
        qi('test', '--target', other, '--emit-only', '-o', str(emitted), str(root_pkg))
        assert emitted.is_file()
        print('PASS M9.1 root package selection; dopant test native/cross-target')

        # M9.1.1 regression: either suffix order means a *target-specific test*.
        # Test files are excluded by `build` for BOTH targets; `test` loads
        # them only for the requested target. Invalid non-selected source must
        # never poison another target's compilation or check.
        test_pkg = work/'target_tests'
        write(test_pkg/'main.dp', 'fun main(): void { println("test pkg main") }' + chr(10))
        variants = (
            ('windows', 'alpha_windows_test.dp'),
            ('windows', 'beta_test_windows.dp'),
            ('linux', 'gamma_linux_test.dp'),
            ('linux', 'delta_test_linux.dp'),
        )
        for selected, filename in variants:
            path = write(test_pkg/filename, '%% invalid test file' + chr(10))
            opposite = 'linux' if selected == 'windows' else 'windows'
            # No tests at all in the opposite platform, even for `dopant check`.
            qi('check', '--target', opposite, str(test_pkg))
            qi('build', '--target', opposite, '-o',
               str(work/f'other-{filename}.bin'), str(test_pkg))
            qi('build', '--target', selected, '-o',
               str(work/f'selected-{filename}.bin'), str(test_pkg))
            bad_test = qi('test', '--target', selected, '--emit-only',
                          '-o', str(work/f'bad-{filename}.bin'), str(test_pkg),
                          success=False)
            assert 'error[' in bad_test.stdout or 'Parse error' in bad_test.stdout, (
                filename, bad_test.stdout)
            path.unlink()
        # Both suffix variants of both targets execute as Qi tests.
        for selected, filename in variants:
            write(test_pkg/filename,
                  f'import "std/os"\ntest "{filename}" {{ assert(os.platform() == "{selected}") }}' + chr(10))
        native = qi('test', '--target', HOST, str(test_pkg))
        assert 'PASS' in native.stdout or 'passed' in native.stdout.lower(), native.stdout
        cross = 'linux' if HOST == 'windows' else 'windows'
        qi('test', '--target', cross, '--emit-only',
           '-o', str(work/f'cross-target-tests-{cross}.bin'), str(test_pkg))
        print('PASS M9.1 target-specific test suffixes in both orders, both targets')

        # Target with no matching implementation reports missing usable Qi source.
        only_pkg = work/'only'
        write(only_pkg/'feature_windows.dp', 'pub fun feature(): i64 { ret 1 }\n')
        only_main = write(work/'only_main.dp', '''import "only"
fun main(): void { println(str(only.feature())) }
''')
        qi('check', '--target', 'windows', str(only_main))
        missing = qi('check', '--target', 'linux', str(only_main), success=False)
        assert 'E0502' in missing.stdout and 'target linux' in missing.stdout, missing.stdout

        # Shared + selected platform duplicate symbols must not silently override.
        collision = work/'collision'
        write(collision/'common.dp', 'pub fun which(): str { ret "shared" }\n')
        write(collision/'other_windows.dp', 'pub fun which(): str { ret "bad" }\n')
        conflicting = write(work/'duplicate.dp', '''import "collision"
fun main(): void { println(collision.which()) }
''')
        clash = qi('check', '--target', 'windows', str(conflicting), success=False)
        assert 'E0201' in clash.stdout, clash.stdout
        qi('check', '--target', 'linux', str(conflicting))
        print('PASS M9.1 missing target implementations and duplicate definitions')

        # Imported aliases, malformed std paths, and relative compatibility.
        alias = write(work/'alias.dp', '''import "std/fs" as thing
import "std/os" as thing
fun main(): void {}
''')
        duplicate = qi('check', str(alias), success=False)
        assert 'E0503' in duplicate.stdout, duplicate.stdout
        for path in ('std/../os', 'std//os', 'std/./os', 'std/a-b', 'std/os/', 'std/2num'):
            bad = write(work/'bad.dp', f'import "{path}"\nfun main(): void {{}}\n')
            check = qi('check', str(bad), success=False)
            assert 'E0502' in check.stdout and 'invalid std import path' in check.stdout, (path, check.stdout)
        legacy = write(work/'legacy/foo.dp', 'pub fun number(): i64 { ret 42 }\n')
        assert legacy.is_file()
        legacy_main = write(work/'legacy_main.dp', '''import "legacy"
fun main(): void { println(str(legacy.number())) }
''')
        legacy_binary = work/('legacy.exe' if HOST == 'windows' else 'legacy_elf')
        qi('build', '-o', str(legacy_binary), str(legacy_main))
        check_run(legacy_binary, '42')
        write(work/'cycle_a/a.dp', 'import "../cycle_b"' + chr(10) + 'pub fun a(): i64 { ret 1 }' + chr(10))
        write(work/'cycle_b/b.dp', 'import "../cycle_a"' + chr(10) + 'pub fun b(): i64 { ret 2 }' + chr(10))
        cycle_root = write(work/'cycle_root.dp', 'import "cycle_a"' + chr(10) + 'fun main(): void {}' + chr(10))
        cyclic = qi('check', str(cycle_root), success=False)
        assert 'E0501' in cyclic.stdout, cyclic.stdout
        print('PASS M9.1 diagnostics, relative imports and circular imports')

        # Real repo fixture uses both std/fs and std/os, on both targets.
        fixture = ROOT/'tests/m9/smoke.dp'
        for target in ('windows', 'linux'):
            qi('check', '--target', target, str(fixture))
            binary = work/f'm9-{target}{".exe" if target == "windows" else ""}'
            qi('build', '--target', target, '-o', str(binary), str(fixture))
            if target == HOST:
                check_run(binary, 'QI_M9_STDLIB_OK')
        print('PASS M9.1 real std/fs and std/os native smoke + cross-target images')

        # Reproducibility: std paths embedded in error type names and runtime
        # diagnostics must normalize to canonical "std/..." independent of host
        # --std-root location.
        repro_pkg = '''pub enum Error {
    Boom
}
pub fun fail(): !i64 {
    err Error.Boom
}
pub fun checked_get(xs: list[i64], idx: i64): i64
    pre idx >= 0
{
    assert(xs.len > 0, "empty")
    if idx == 99 { panic("boom") }
    ret xs[idx]
}
'''
        std_alpha = work/'std-alpha'
        std_beta = work/'nested'/'std-beta'
        write(std_alpha/'repro/repro.dp', repro_pkg)
        write(std_beta/'repro/repro.dp', repro_pkg)
        repro_main = write(work/'repro_main.dp', '''import "std/repro"
fun main(): void {
    let args = __os_args()
    if args.len > 1 && args[1] == "panic" {
        let _ = repro.checked_get(list[i64]{ 1 }, 99)
    }
    if args.len > 1 && args[1] == "bounds" {
        let _ = repro.checked_get(list[i64]{ 1 }, 5)
    }
    match repro.fail() {
        ok(_) => panic("expected err")
        err(e) => {
            println(str(e))
            match e.as(repro.Error) {
                some(v) => assert(v == repro.Error.Boom)
                none => panic("expected repro.Error")
            }
        }
    }
}
''')
        for target in ('windows', 'linux'):
            ext = '.exe' if target == 'windows' else ''
            bin_a = work/f'repro-a-{target}{ext}'
            bin_b = work/f'repro-b-{target}{ext}'
            qi('build', '--target', target, '--std-root', str(std_alpha), '-o', str(bin_a), 'repro_main.dp', cwd=work)
            qi('build', '--target', target, '--std-root', str(std_beta), '-o', str(bin_b), 'repro_main.dp', cwd=work)
            bytes_a = bin_a.read_bytes()
            bytes_b = bin_b.read_bytes()
            assert bytes_a == bytes_b, f'relocated --std-root binaries differ for {target}'
            for marker in (b'std-alpha', b'std-beta', work.name.encode('utf8')):
                assert marker not in bytes_a, f'host path marker {marker!r} leaked into {target} binary'
            for expected_str in (
                b'std/repro::Error',
                b'std/repro.Error.Boom',
                b'std/repro/repro.dp:',
            ):
                assert expected_str in bytes_a, f'missing canonical std string {expected_str!r} in {target} binary'
            if target == HOST:
                check_run(bin_a, 'std/repro.Error.Boom', cwd=work)
                panic_run = subprocess.run([str(bin_a), 'panic'], cwd=work, capture_output=True, text=True, timeout=12)
                assert panic_run.returncode != 0 and 'PANIC (std/repro/repro.dp:' in panic_run.stdout, panic_run.stdout
                bounds_run = subprocess.run([str(bin_a), 'bounds'], cwd=work, capture_output=True, text=True, timeout=12)
                assert bounds_run.returncode != 0 and 'at std/repro/repro.dp:' in bounds_run.stdout, bounds_run.stdout

        # Real std packages: auto-discovered std vs explicit --std-root must be
        # byte-identical and free of host repository paths.
        real_app = write(work/'real_std_app.dp', '''import "std/encoding/json"
import "std/fs"
fun main(): void {
    match json.parse("{") {
        ok(_) => panic("bad")
        err(e) => {
            assert(e.is(json.Error))
            println("JSON_ERR_OK")
        }
    }
    match fs.read_all("missing-file-for-repro-check") {
        ok(_) => {}
        err(e) => assert(e.is(fs.Error))
    }
}
''')
        ext = '.exe' if HOST == 'windows' else ''
        real_auto = work/f'real-auto{ext}'
        real_explicit = work/f'real-explicit{ext}'
        qi('build', '-o', str(real_auto), 'real_std_app.dp', cwd=work)
        qi('build', '--std-root', str(ROOT/'std'), '-o', str(real_explicit), 'real_std_app.dp', cwd=work)
        real_bytes = real_auto.read_bytes()
        assert real_bytes == real_explicit.read_bytes(), 'auto vs explicit --std-root binaries differ'
        root_posix = ROOT.as_posix().encode('utf8').lower()
        assert root_posix not in real_bytes.lower(), 'host repo path leaked into app binary'
        assert root_posix not in COMPILER.read_bytes().lower(), 'host repo path leaked into compiler binary'
        check_run(real_auto, 'JSON_ERR_OK', cwd=work)
        print('PASS M9.1 canonical std/ paths and reproducible binaries across --std-root')
    print('PASS M9.1 standard namespace / target-source integration')


if __name__ == '__main__':
    main()
