#!/usr/bin/env python3
"""Byte-for-byte PE/ELF parity: typed instruction list vs old text backend."""
from __future__ import annotations
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
sys.path.insert(0, str(ROOT))
from build import STAGE2_SOURCES  # the identical source set as fixed-point bootstrap
COMPILER = tuple(ROOT / name for name in STAGE2_SOURCES)
SMALL = (
    ROOT / 'tests/metrics/cases/even_sum/dopant.dp',
    ROOT / 'tests/fstrings/fstring_smoke.dp',
    ROOT / 'tests/open_error/selective.dp',
    ROOT / 'tests/floats/features.dp',
)


def build(target: str, files: tuple[Path, ...], output: Path, legacy: bool) -> None:
    # Match bootstrap's explicit relative std-root: source-located runtime
    # diagnostics embed the path spelling, so a default absolute std-root
    # is a different build input even when it resolves to the same files.
    cmd = [str(QI), 'build', '--target', target, '--std-root', 'std',
           '-o', str(output), *(path.relative_to(ROOT).as_posix() for path in files)]
    if legacy:
        cmd.insert(2, '--legacy-asm')
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=40)
    assert result.returncode == 0, (cmd, result.stdout.decode('utf8', 'replace'), result.stderr.decode('utf8', 'replace'))


def main() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='qi-typed-asm-',
                                     ignore_cleanup_errors=True) as td:
        folder = Path(td)
        for target in ('windows', 'linux'):
            for index, files in enumerate((*[(src,) for src in SMALL], COMPILER)):
                structured = folder / f'new-{target}-{index}'
                legacy = folder / f'old-{target}-{index}'
                build(target, files, structured, False)
                build(target, files, legacy, True)
                new = structured.read_bytes()
                old = legacy.read_bytes()
                assert new == old, (target, index, len(new), len(old),
                                    hashlib.sha256(new).hexdigest(), hashlib.sha256(old).hexdigest())
                assert new.startswith(b'MZ' if target == 'windows' else b'\x7fELF')
                if len(files) == len(COMPILER) and target == ('windows' if sys.platform.startswith('win') else 'linux'):
                    assert new == QI.read_bytes(), 'Stage2 fixed point changed unexpectedly'
                print(f'PASS structured ASM: byte-identical {target} image, case {index}, {len(new):,} bytes')
        print('PASS typed instructions vs legacy assembler: 10 binaries identical (PE + ELF, with xmm0 collision)')


if __name__ == '__main__':
    main()
