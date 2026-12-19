#!/usr/bin/env python3
"""Real native checked fs semantics + cross-target PE/ELF build."""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
SOURCE = Path(__file__).with_name('checked_fs.dp')
HOST = 'windows' if sys.platform.startswith('win') else 'linux'


def main():
    with tempfile.TemporaryDirectory(prefix='qi-fs-', ignore_cleanup_errors=True) as folder:
        root = Path(folder)
        (root / 'empty-dir').mkdir()
        for target in ('windows', 'linux'):
            binary = root / ('fs-checked.exe' if target == 'windows' else 'fs-checked')
            built = subprocess.run([str(COMPILER), 'build', '--target', target,
                                    '-o', str(binary), str(SOURCE)], cwd=ROOT,
                                   text=True, capture_output=True, timeout=30)
            assert built.returncode == 0, (target, built.stdout, built.stderr)
            assert binary.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')
            legacy = root / ('fs-checked-legacy.exe' if target == 'windows' else 'fs-checked-legacy')
            built_legacy = subprocess.run([str(COMPILER), 'build', '--legacy-asm',
                                           '--target', target, '-o', str(legacy), str(SOURCE)],
                                          cwd=ROOT, text=True, capture_output=True, timeout=30)
            assert built_legacy.returncode == 0, (target, built_legacy.stdout, built_legacy.stderr)
            assert binary.read_bytes() == legacy.read_bytes(), f'{target}: typed vs legacy differ'
            if target == HOST:
                run = subprocess.run([str(binary), str(root)], cwd=ROOT,
                                     capture_output=True, timeout=30)
                assert run.returncode == 0 and run.stdout == b'QI_FS_CHECKED_OK\n', (
                    run.returncode, run.stdout, run.stderr)
        print('PASS checked fs: PE/ELF native builds; typed/text parity, host empty file/dir, absent, invalid NUL, data read')


if __name__ == '__main__':
    main()
