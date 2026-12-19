#!/usr/bin/env python3
"""Binary Buffer: real cross-target Qi check/build and native test."""
from pathlib import Path
import os
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).resolve().parent / 'bytes_test.dp'
COMPILER = ROOT / 'build' / ('dopant.exe' if os.name == 'nt' else 'dopant')

def qi(*args: object) -> str:
    proc = subprocess.run([str(COMPILER), *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0, (args, proc.stdout, proc.stderr)
    return proc.stdout

def main() -> None:
    for target in ('windows', 'linux'):
        assert qi('check', '--target', target, SOURCE).strip() == 'OK'
    assert '2 passed, 0 failed' in qi('test', SOURCE)
    print('PASS std/bytes Buffer: binary append/snapshot/suffix/clear, Windows/Linux typechecked and host tests')

if __name__ == '__main__':
    main()
