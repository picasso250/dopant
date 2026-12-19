#!/usr/bin/env python3
"""std/flag: unit tests, cross-target PE/ELF builds and a real CLI run."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
HOST = 'windows' if sys.platform.startswith('win') else 'linux'
UNIT = Path(__file__).with_name('flag_unit.dp')
CLI = Path(__file__).with_name('flag_cli.dp')
MISUSE = Path(__file__).with_name('flag_misuse.dp')

CLI_OK = (
    'port=9000\n'
    'verbose=true\n'
    'output=result.txt\n'
    'args=1\n'
    'arg=input.json\n'
)

# (argv, expected stderr first line)
CLI_ERRORS = (
    (['--bogus'], 'app: unknown flag "bogus"'),
    (['--port'], 'app: missing value for flag "port"'),
    (['--port=abc'], 'app: invalid i64 value "abc" for flag "port"'),
    (['--port=9223372036854775808'], 'app: invalid i64 value "9223372036854775808" for flag "port"'),
    (['--verbose=maybe'], 'app: invalid bool value "maybe" for flag "verbose"'),
    (['--=1'], 'app: bad flag syntax "--=1"'),
)


def qi(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(COMPILER), *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)


def build(binary: Path, source: Path, target: str) -> None:
    result = qi('build', '--target', target, '-o', str(binary), str(source))
    assert result.returncode == 0, (target, source.name, result.stdout, result.stderr)
    magic = binary.read_bytes()[:2]
    assert magic == (b'MZ' if target == 'windows' else b'\x7fE'), (target, magic)


def main() -> None:
    assert COMPILER.is_file(), f'missing Qi compiler: {COMPILER}'

    unit = qi('test', str(UNIT))
    assert unit.returncode == 0, (unit.stdout, unit.stderr)
    assert '0 failed' in unit.stdout, unit.stdout
    passed = unit.stdout.strip().splitlines()[-1]
    assert ' passed, ' in passed, passed

    with tempfile.TemporaryDirectory(prefix='qi-flag-', ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        for target in ('windows', 'linux'):
            build(work / ('flag-cli.exe' if target == 'windows' else 'flag-cli'), CLI, target)
            build(work / ('flag-misuse.exe' if target == 'windows' else 'flag-misuse'), MISUSE, target)

        cli = work / ('flag-cli.exe' if HOST == 'windows' else 'flag-cli')
        good = subprocess.run([str(cli), '--port=9000', '--verbose', '--output', 'result.txt', 'input.json'],
                              cwd=ROOT, capture_output=True, text=True, timeout=30)
        assert good.returncode == 0, (good.returncode, good.stdout, good.stderr)
        assert good.stdout == CLI_OK, good.stdout

        for argv, first_line in CLI_ERRORS:
            bad = subprocess.run([str(cli), *argv], cwd=ROOT, capture_output=True, text=True, timeout=30)
            assert bad.returncode == 2, (argv, bad.returncode, bad.stderr)
            lines = bad.stderr.splitlines()
            assert lines and lines[0] == first_line, (argv, lines[:1])
            assert 'Usage: app [options] [args]' in bad.stderr, (argv, bad.stderr)
            assert good.stdout != bad.stdout, argv

        misuse = work / ('flag-misuse.exe' if HOST == 'windows' else 'flag-misuse')
        for mode, expected in (('type', 'flag "port" is a i64 flag, not a bool flag'),
                               ('missing', 'flag "missing" is not defined')):
            outcome = subprocess.run([str(misuse), mode], cwd=ROOT, capture_output=True, text=True, timeout=30)
            assert outcome.returncode == 1, (mode, outcome.returncode, outcome.stdout)
            assert expected in outcome.stdout, (mode, outcome.stdout)

    print(f'PASS std/flag: {passed.strip()}; PE/ELF builds; real CLI parses '
          f'--port=9000 --verbose --output result.txt input.json; 6 usage errors exit 2; '
          f'getter misuse panics with named flag and types')


if __name__ == '__main__':
    main()
