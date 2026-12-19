#!/usr/bin/env python3
"""Assembly-only profiling must be equivalent to real compilation."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
SOURCE = ROOT / 'tests/metrics/cases/even_sum/dopant.dp'


def invoke(*args: str, ok: bool = True) -> str:
    result = subprocess.run([str(QI), *map(str, args)], cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    assert (result.returncode == 0) == ok, (args, result.returncode, result.stdout, result.stderr)
    return result.stdout


def main() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='qi-asm-only-', ignore_cleanup_errors=True) as td:
        folder = Path(td)
        asm_only = folder / 'only.asm'
        asm_full = folder / 'full.asm'
        unused_exe = folder / 'must_not_create.exe'
        actual = folder / ('normal.exe' if sys.platform.startswith('win') else 'normal')
        invoke('build', '--asm-only', '--asm', asm_only, '-o', unused_exe, SOURCE)
        assert asm_only.is_file() and not unused_exe.exists()
        invoke('build', '--asm', asm_full, '-o', actual, SOURCE)
        assert actual.is_file()
        assert asm_only.read_bytes() == asm_full.read_bytes()
        invoke('build', '--asm-only', SOURCE, ok=False)
        invoke('check', '--asm-only', '--asm', asm_only, SOURCE, ok=False)
        print('PASS --asm-only: byte-identical assembly, no executable, invalid modes rejected')


if __name__ == '__main__':
    main()
