#!/usr/bin/env python3
"""Optional Windows/SM89 hardware and malformed-SASS regression for the pure-Qi experiment."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
QI = ROOT / 'build' / 'dopant.exe'
SOURCE = HERE / 'vector_add.sass'


def run(exe: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(exe)], cwd=cwd, text=True, capture_output=True, timeout=30)


def main() -> int:
    if sys.platform != 'win32':
        print('requires Windows + NVIDIA SM89 GPU')
        return 2
    for step in (
        [str(QI), 'fmt', '--check', str(HERE)],
        [str(QI), 'check', str(HERE)],
    ):
        subprocess.run(step, cwd=ROOT, check=True)

    with tempfile.TemporaryDirectory(prefix='qi_gpu_') as temp:
        exe = Path(temp) / 'gpu.exe'
        subprocess.run([str(QI), 'build', '-o', str(exe), str(HERE)], cwd=ROOT, check=True)
        good = run(exe, ROOT)
        assert good.returncode == 0, good.stdout + good.stderr
        assert 'SM89 text assembler: byte-exact reference match' in good.stdout
        assert 'vector n=65537 blocks=513: OK' in good.stdout
        print('PASS SASS bytes == reference, 10 scalar and 8 parallel vector cases')

        original = SOURCE.read_text(encoding='utf-8')
        cases = {
            'comments/whitespace': original.replace('MOV R1, c[0][0x28];',
                                                     '  MOV  R1,  c[0][0x28]; // comment'),
            'unsupported mnemonic': original.replace('IADD3 R12', 'IADD9 R12'),
            'unsupported architecture': original.replace('.target SM89', '.target SM90'),
            'missing endkernel': original.replace('.endkernel', ''),
            'missing scoreboard': original.replace('S2R R8, SR_CTAID.X, @sched(dst_wr_sb=0);',
                                                    'S2R R8, SR_CTAID.X;'),
            'wrong ABI': original.replace('.param n, 4, 4', '.param n, 8, 8'),
            'instruction after endkernel': original + '\nEXIT;\n',
        }
        for name, edited in cases.items():
            assert edited != original, f'invalid test fixture: {name}'
            work = Path(temp) / 'input' / 'experiments' / 'gpu_sm89'
            work.mkdir(parents=True, exist_ok=True)
            (work / 'vector_add.sass').write_text(edited, encoding='utf-8')
            result = run(exe, Path(temp) / 'input')
            expected_success = name == 'comments/whitespace'
            assert (result.returncode == 0) == expected_success, name + ': ' + result.stdout + result.stderr
            if expected_success:
                assert 'vector n=65537 blocks=513: OK' in result.stdout
            else:
                assert 'PANIC' in result.stdout or 'ASSERTION FAILED' in result.stdout
            print('PASS', name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
