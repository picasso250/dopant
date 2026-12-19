#!/usr/bin/env python3
"""std/encoding/csv: unit tests, PE/ELF builds, a real CLI, and a Python diff.

`csv_cli.dp` is built for both targets and executed natively on the host. It
prints rows in a length-prefixed machine format, so every expectation here is
byte-exact. The third section compares Qi with Python's `csv` module on the
samples where both must agree; the fourth pins the documented divergences so
they cannot drift silently.
"""
from __future__ import annotations

import csv
import io
import random
import subprocess
from contextlib import ExitStack
from batch_client import BatchClient
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
HOST = 'windows' if sys.platform.startswith('win') else 'linux'
UNIT = Path(__file__).with_name('csv_unit.dp')
CLI = Path(__file__).with_name('csv_cli.dp')

# (name, text, expected rows, Python csv agrees?). Blank lines are skipped;
# a record whose only field is empty is spelled `""`.
CASES = (
    ('empty input', '', [], True),
    ('one blank line', '\n', [], False),
    ('crlf blank line', '\r\n', [], False),
    ('three blank lines', '\n\n\n', [], False),
    ('one empty field', '""', [['']], True),
    ('quoted empty with terminator', '""\n', [['']], True),
    ('two empty fields', ',', [['', '']], True),
    ('two empty fields with terminator', ',\n', [['', '']], True),
    ('three empty fields', ',,', [['', '', '']], True),
    ('single field', 'a', [['a']], True),
    ('single field terminated', 'a\n', [['a']], True),
    ('plain two columns', 'a,b', [['a', 'b']], True),
    ('trailing delimiter', 'a,', [['a', '']], True),
    ('leading empty field', ',a', [['', 'a']], True),
    ('empty middle field', 'a,,b\n', [['a', '', 'b']], True),
    ('two records', 'a,b\nc,d\n', [['a', 'b'], ['c', 'd']], True),
    ('crlf records', 'a\r\nb\r\n', [['a'], ['b']], True),
    ('mixed terminators', 'a,b\r\nc,d\ne,f\r\ng,h',
     [['a', 'b'], ['c', 'd'], ['e', 'f'], ['g', 'h']], True),
    ('blank line between records', 'a\n\nb\n', [['a'], ['b']], False),
    ('quoted comma', '"a,b",c\n', [['a,b', 'c']], True),
    ('escaped quotes', '"say ""hi""",x\n', [['say "hi"', 'x']], True),
    ('field is one quote', '""""', [['"']], True),
    ('field is two quotes', '""""""', [['""']], True),
    ('quoted newline', '"line1\nline2",x\n', [['line1\nline2', 'x']], True),
    ('quoted crlf kept', '"a\r\nb",c\r\n', [['a\r\nb', 'c']], True),
    ('quoted blank line kept', '"a\n\nb"\n', [['a\n\nb']], True),
    ('spaces are data', ' a , b \n', [[' a ', ' b ']], True),
    ('unicode', '名称,数量\n苹果,3\n', [['名称', '数量'], ['苹果', '3']], True),
    ('unicode quoted', '"汉字,逗号","引号""内""部"\n',
     [['汉字,逗号', '引号"内"部']], True),
    ('lone cr is data', 'a\rb\n', [['a\rb']], False),
)

ERRORS = (
    ('bare quote', 'a"b\n', 'BareQuote', 1, 2,
     'bare quote in unquoted field at line 1, column 2'),
    ('bare quote in second record', 'ok\nbad"x\n', 'BareQuote', 2, 4,
     'bare quote in unquoted field at line 2, column 4'),
    ('bare quote after a wide character', 'é"a\n', 'BareQuote', 1, 2,
     'bare quote in unquoted field at line 1, column 2'),
    ('extraneous quote', '"a"b\n', 'ExtraneousQuote', 1, 4,
     'extraneous quote after quoted field at line 1, column 4'),
    ('unterminated', '"abc\n', 'UnterminatedQuote', 1, 1,
     'unterminated quoted field at line 1, column 1'),
    ('multiline unterminated', 'a,b\nc,"d\ne\n', 'UnterminatedQuote', 2, 3,
     'unterminated quoted field at line 2, column 3'),
    ('multiline extraneous', '"x\ny"z\n', 'ExtraneousQuote', 2, 3,
     'extraneous quote after quoted field at line 2, column 3'),
)

# Behaviour where Python's csv module deliberately differs. Both sides are
# pinned: `ours` is what Qi must return, `theirs` is what Python returns.
DIVERGENT = (
    ('blank line is a record in Python', '\n', [], [[]]),
    ('blank line inside records', 'a\n\nb\n', [['a'], ['b']], [['a'], [], ['b']]),
    ('bare quote is lenient in Python', 'a"b\n', 'BareQuote', [['a"b']]),
    ('text after a closing quote is dropped in Python', '"a"b\n', 'ExtraneousQuote', [['ab']]),
    ('unterminated quote runs to EOF in Python', '"a\n', 'UnterminatedQuote', [['a\n']]),
    ('lone cr terminates a record in Python', 'a\rb\n', [['a\rb']], [['a'], ['b']]),
    ('trailing cr is stripped in Python', 'a\r', [['a\r']], [['a']]),
)

FIELD_ALPHABET = [
    '', 'a', 'abc', 'a,b', 'a"b', '""', '"', 'line\nbreak', 'cr\r\nlf', 'cr\ronly',
    ' leading', 'trailing ', ' ', '\t', '0', '名称', 'é', 'a b', ',', '\n', 'x,y"z',
]


def qi(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(COMPILER), *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, timeout=90)


def build(binary: Path, target: str) -> None:
    result = qi('build', '--target', target, '-o', binary, CLI)
    assert result.returncode == 0, (target, result.stdout, result.stderr)
    magic = binary.read_bytes()[:2]
    assert magic == (b'MZ' if target == 'windows' else b'\x7fE'), (target, magic)


def machine_rows(rows: list[list[str]]) -> bytes:
    out = bytearray()
    for row in rows:
        out += b'R%d\n' % len(row)
        for field in row:
            data = field.encode('utf8')
            out += b'L%d\n' % len(data)
            out += data + b'\n'
    out += b'END\n'
    return bytes(out)


def parse_machine(data: bytes) -> list[list[str]]:
    rows: list[list[str]] = []
    pos = 0
    while True:
        end = data.index(b'\n', pos)
        line = data[pos:end].decode('utf8')
        pos = end + 1
        if line == 'END':
            return rows
        assert line.startswith('R'), line
        row: list[str] = []
        for _ in range(int(line[1:])):
            end = data.index(b'\n', pos)
            header = data[pos:end].decode('utf8')
            pos = end + 1
            assert header.startswith('L'), header
            size = int(header[1:])
            row.append(data[pos:pos + size].decode('utf8'))
            pos += size + 1
        rows.append(row)


def interpret(data: bytes):
    """('rows', rows) or ('error', kind, line, column, message)."""
    if data.startswith(b'ERR '):
        parts = data.split(b'\n', 1)[0].decode('utf8').split(' ', 4)
        return ('error', parts[1], int(parts[2]), int(parts[3]), parts[4])
    return ('rows', parse_machine(data))


def file_call(binary: Path, mode: str, data: bytes, work: Path) -> bytes:
    path = work / ("case.csv" if mode == "parse" else "rows.bin")
    path.write_bytes(data)
    result = subprocess.run([str(binary), mode, str(path)], cwd=ROOT,
                            capture_output=True, timeout=30)
    assert result.returncode == 0, (mode, result.returncode, result.stdout, result.stderr)
    return result.stdout

def run_cli(worker: BatchClient, mode: str, payload: bytes) -> bytes:
    return worker.call([mode], payload)


def python_rows(text: str):
    try:
        return list(csv.reader(io.StringIO(text, newline='')))
    except csv.Error as exc:
        return ('exception', str(exc))


def main() -> None:
    assert COMPILER.is_file(), f'missing Qi compiler: {COMPILER}'

    unit = qi('test', str(UNIT))
    assert unit.returncode == 0, (unit.stdout, unit.stderr)
    summary = unit.stdout.strip().splitlines()[-1]
    assert '0 failed' in summary, summary
    passed = int(summary.split(' passed')[0])

    with tempfile.TemporaryDirectory(prefix='qi-csv-', ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        work = Path(folder)
        for target in ('windows', 'linux'):
            build(work / ('csv_cli.exe' if target == 'windows' else 'csv_cli'), target)
        cli = work / ('csv_cli.exe' if HOST == 'windows' else 'csv_cli')
        worker = stack.enter_context(BatchClient(cli, ROOT,
            one_shot_call=lambda args, data: file_call(cli, args[0], data, work),
            encoded_reply=True))

        # 1. Fixed expectations through compiled native code.
        for name, text, want, _py in CASES:
            outcome = interpret(run_cli(worker, 'parse', text.encode('utf8')))
            assert outcome[0] == 'rows', (name, text, outcome)
            assert outcome[1] == want, (name, text, outcome[1], want)

        # 2. Error kind, line, column and message from the same binary.
        for name, text, kind, line, column, message in ERRORS:
            outcome = interpret(run_cli(worker, 'parse', text.encode('utf8')))
            assert outcome[0] == 'error', (name, outcome)
            assert outcome[1:] == (kind, line, column, message), (name, outcome[1:])

        # 3. Differential test: Python must agree wherever the sample is
        #    unambiguous, and must disagree where we claim it does.
        agreed = 0
        for name, text, want, py_comparable in CASES:
            got = python_rows(text)
            if py_comparable:
                assert got == want, (name, text, got, want)
                agreed += 1
            else:
                assert got != want, (name, text, got, want)

        # 4. Divergences are pinned, not accidental.
        for name, text, ours, theirs in DIVERGENT:
            outcome = interpret(run_cli(worker, 'parse', text.encode('utf8')))
            if isinstance(ours, str):
                assert outcome[0] == 'error' and outcome[1] == ours, (name, outcome)
            else:
                assert outcome[0] == 'rows' and outcome[1] == ours, (name, outcome)
            assert python_rows(text) == theirs, (name, python_rows(text), theirs)

        # 5. Randomised round trip: rows -> stringify -> parse -> rows, plus an
        #    interop check that Python reads our output as the same rows.
        rng = random.Random(20261204)
        random_cases = 0
        for _ in range(120):
            rows = [[rng.choice(FIELD_ALPHABET) for _ in range(rng.randint(1, 4))]
                    for _ in range(rng.randint(0, 4))]
            payload = machine_rows(rows)
            data = run_cli(worker, 'rt', payload)
            assert data.startswith(b'T'), data[:40]
            end = data.index(b'\n')
            size = int(data[1:end])
            text = data[end + 1:end + 1 + size]
            outcome = interpret(data[end + 1 + size + 1:])
            assert outcome[0] == 'rows', (rows, outcome)
            assert outcome[1] == rows, (rows, text, outcome[1])
            assert python_rows(text.decode('utf8')) == rows, (rows, text)
            random_cases += 1

        # 6. A zero-field record has no CSV spelling: panic by row index.
        zero = subprocess.run([str(cli), 'zero'], cwd=ROOT, capture_output=True, text=True, timeout=30)
        assert zero.returncode == 1, (zero.returncode, zero.stdout, zero.stderr)
        assert 'csv.stringify: row 0 has no fields' in zero.stdout, zero.stdout

    print(f'PASS std/encoding/csv: {passed} unit tests; PE/ELF builds; '
          f'{len(CASES)} parse cases, {len(ERRORS)} error positions, '
          f'{agreed} Python-agreed samples, {len(DIVERGENT)} pinned divergences, '
          f'{random_cases} random round trips checked by Qi and Python; '
          f'zero-field record panics with its row index')


if __name__ == '__main__':
    main()
