#!/usr/bin/env python3
"""Cross-compile std/os and exercise host process/stdio/time semantics."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name('os_unit.dp')


def build(compiler: Path, target: str, source: Path, output: Path) -> None:
    result = subprocess.run(
        [str(compiler), 'build', '--target', target, '-o', str(output), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0 and output.is_file(), result.stdout + result.stderr


def main() -> None:
    compiler = (compiler_path() if os.environ.get('DOPANT_TEST_COMPILER')
                else ROOT / 'build' / ('dopant' if sys.platform.startswith('linux') else 'dopant.exe'))
    host = 'linux' if sys.platform.startswith('linux') else 'windows'
    with tempfile.TemporaryDirectory(prefix='qi-os-', ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        root = work / 'workdir'
        root.mkdir()
        for target in ('windows', 'linux'):
            exe = work / (f'os-{target}.exe' if target == 'windows' else 'os-linux')
            build(compiler, target, SOURCE, exe)
            assert exe.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF'), target
            if target != host:
                continue
            env = dict(os.environ)
            env['QI_OS_TEST_SET'] = 'hello-env'
            env['QI_OS_TEST_EMPTY'] = ''
            run = subprocess.run(
                [str(exe), str(root)], input=b'abcdXYZ',
                capture_output=True, env=env, timeout=20,
            )
            assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)
            assert run.stdout == b'OS_UNIT_OK\n', run.stdout
            assert (root / 'created').is_dir()

            # A merely plausible epoch number is not sufficient: Windows
            # FILETIME->Unix conversion needs a full 64-bit offset.
            clock_src = work / 'clock.dp'
            clock_src.write_text(
                'import "std/time"\n'
                'fun main(): void {\n'
                '    println(str(time.now_ms() ?? panic("clock")))\n'
                '}\n', encoding='utf8'
            )
            clock_exe = work / ('clock.exe' if target == 'windows' else 'clock')
            build(compiler, target, clock_src, clock_exe)
            before = time.time() * 1000
            clock = subprocess.run([str(clock_exe)], capture_output=True, timeout=10)
            after = time.time() * 1000
            assert clock.returncode == 0, clock.stderr
            value = int(clock.stdout.strip())
            assert before - 5000 < value < after + 5000, (value, before, after)
    print('PASS std/os: Windows/Linux builds; native env/cwd/mkdir/clock/sleep/stdin/EOF')


if __name__ == '__main__':
    main()
