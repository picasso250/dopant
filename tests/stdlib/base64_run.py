#!/usr/bin/env python3
"""std/encoding/base64: unit tests, PE/ELF builds, a real CLI, and a Python diff.

`base64_cli.dp` is built for both targets and executed natively on the host. It
prints encoded text or a length-prefixed hex dump, so every expectation here is
byte-exact. The third section diffs Qi against Python's `base64` module in both
directions; the fourth pins the documented divergences so they cannot drift.
"""
from __future__ import annotations

import argparse
import base64 as pybase64
import binascii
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
UNIT = Path(__file__).with_name('base64_unit.dp')
CLI = Path(__file__).with_name('base64_cli.dp')

# (name, payload, encoded) — the first seven are RFC 4648 section 10.
CASES = (
    ('rfc empty', b'', ''),
    ('rfc f', b'f', 'Zg=='),
    ('rfc fo', b'fo', 'Zm8='),
    ('rfc foo', b'foo', 'Zm9v'),
    ('rfc foob', b'foob', 'Zm9vYg=='),
    ('rfc fooba', b'fooba', 'Zm9vYmE='),
    ('rfc foobar', b'foobar', 'Zm9vYmFy'),
    ('one nul', b'\x00', 'AA=='),
    ('three nuls', b'\x00\x00\x00', 'AAAA'),
    ('all ones', b'\xff\xff\xff', '////'),
    ('nul then ff', b'\x00\xff', 'AP8='),
    ('ff then nul', b'\xff\x00', '/wA='),
    ('one byte 0x80', b'\x80', 'gA=='),
    ('two bytes 0x80 0x81', b'\x80\x81', 'gIE='),
    ('every length mod three', b'abcdefg', 'YWJjZGVmZw=='),
    ('utf8 chinese', '你好'.encode(), '5L2g5aW9'),
    ('utf8 emoji', '😀'.encode(), '8J+YgA=='),
    ('long ascii', b'qi-lang base64 standard library', 'cWktbGFuZyBiYXNlNjQgc3RhbmRhcmQgbGlicmFyeQ=='),
)

# (name, text, kind, offset, message). Offsets are 0-based byte offsets.
ERRORS = (
    ('invalid character', 'Zg!=', 'InvalidCharacter', 2,
     'invalid base64 character (byte 33) at offset 2'),
    ('invalid character at start', '!Zgv', 'InvalidCharacter', 0,
     'invalid base64 character (byte 33) at offset 0'),
    ('space is not skipped', 'AB C', 'InvalidCharacter', 2,
     'invalid base64 character (byte 32) at offset 2'),
    ('url-safe dash', '-_==', 'InvalidCharacter', 0,
     'invalid base64 character (byte 45) at offset 0'),
    ('url-safe underscore', 'a_==', 'InvalidCharacter', 1,
     'invalid base64 character (byte 95) at offset 1'),
    ('embedded newline', 'Zg\n=', 'InvalidCharacter', 2,
     'invalid base64 character (byte 10) at offset 2'),
    ('length one', 'Z', 'InvalidLength', -1,
     'invalid base64 length 1'),
    ('length three', 'Zg=', 'InvalidLength', -1,
     'invalid base64 length 3'),
    ('trailing newline', 'Zg==\n', 'InvalidLength', -1,
     'invalid base64 length 5'),
    ('unpadded', 'Zg', 'InvalidLength', -1,
     'invalid base64 length 2'),
    ('inner padding', 'Zg==Zg==', 'InvalidPadding', 2,
     'invalid base64 padding at offset 2'),
    ('padding then data', 'Zg=A', 'InvalidPadding', 3,
     'invalid base64 padding at offset 3'),
    ('three pads', 'Z===', 'InvalidPadding', 1,
     'invalid base64 padding at offset 1'),
    ('four pads', '====', 'InvalidPadding', 0,
     'invalid base64 padding at offset 0'),
    ('non-canonical one pad', 'Zh==', 'NonZeroTrailingBits', 1,
     'non-zero trailing bits at offset 1'),
    ('non-canonical two pads', 'Zm9=', 'NonZeroTrailingBits', 2,
     'non-zero trailing bits at offset 2'),
)

# Where Python deliberately differs. `ours` is what Qi must do, `theirs` is
# what Python's base64.b64decode does with validate=False. For malformed
# text containing an already-padded group, Python versions disagree about
# whether to stop decoding or continue; both are intentionally accepted here.
DIVERGENT = (
    ('python ignores a trailing newline', 'Zg==\n', ('error', 'InvalidLength', -1), b'f'),
    ('python accepts non-canonical trailing bits', 'Zh==', ('error', 'NonZeroTrailingBits', 1), b'f'),
    ('python accepts a non-canonical two-bit tail', 'Zm9=', ('error', 'NonZeroTrailingBits', 2), b'fo'),
    ('python accepts inner padding (version-dependent bytes)', 'Zg==Zg==',
     ('error', 'InvalidPadding', 2), (b'f', bytes((102, 6, 96)))),
    ('python accepts an all-padding string', '====', ('error', 'InvalidPadding', 0), b''),
)


def qi(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(COMPILER), *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, timeout=90)


def build(binary: Path, target: str) -> None:
    result = qi('build', '--target', target, '-o', binary, CLI)
    assert result.returncode == 0, (target, result.stdout, result.stderr)
    magic = binary.read_bytes()[:2]
    assert magic == (b'MZ' if target == 'windows' else b'\x7fE'), (target, magic)


def file_call(binary: Path, mode: str, payload: bytes) -> bytes:
    with tempfile.NamedTemporaryFile(delete=False, suffix='.bin') as handle:
        handle.write(payload)
        path = Path(handle.name)
    try:
        result = subprocess.run([str(binary), mode, str(path)], cwd=ROOT,
                                capture_output=True, timeout=30)
        assert result.returncode == 0, (mode, result.returncode, result.stdout, result.stderr)
        return result.stdout
    finally:
        path.unlink(missing_ok=True)

def run_cli(worker: BatchClient, mode: str, payload: bytes) -> bytes:
    return worker.call([mode], payload)


def encode(worker: BatchClient, payload: bytes) -> str:
    out = run_cli(worker, 'encode', payload)
    assert out.endswith(b'\n'), out[:40]
    text = out[:-1]
    assert all(32 <= b < 127 for b in text), text[:40]
    return text.decode('ascii')


def interpret(data: bytes):
    """('ok', bytes) or ('error', kind, offset, message)."""
    head, _, rest = data.partition(b'\n')
    line = head.decode('utf8')
    if line.startswith('ERR '):
        _, kind, offset, message = line.split(' ', 3)
        return ('error', kind, int(offset), message)
    tag, size = line.split(' ')
    assert tag in ('OK', 'RT'), line
    assert int(size) == len(bytes.fromhex(rest.decode('ascii'))), (line, rest)
    return ('ok', bytes.fromhex(rest.decode('ascii')))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stress', action='store_true', help='run all 300 seeded random differential cases')
    args = parser.parse_args()
    assert COMPILER.is_file(), f'missing Qi compiler: {COMPILER}'

    unit = qi('test', str(UNIT))
    assert unit.returncode == 0, (unit.stdout, unit.stderr)
    summary = unit.stdout.strip().splitlines()[-1]
    assert '0 failed' in summary, summary
    passed = int(summary.split(' passed')[0])

    with tempfile.TemporaryDirectory(prefix='qi-b64-', ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        work = Path(folder)
        for target in ('windows', 'linux'):
            build(work / ('base64_cli.exe' if target == 'windows' else 'base64_cli'), target)
        cli = work / ('base64_cli.exe' if HOST == 'windows' else 'base64_cli')
        worker = stack.enter_context(BatchClient(cli, ROOT,
            one_shot_call=lambda args, data: file_call(cli, args[0], data),
            encoded_reply=True))

        # 1. Fixed RFC vectors and curated payloads through native code.
        for name, payload, want in CASES:
            got = encode(worker, payload)
            assert got == want, (name, payload, got, want)
            assert len(got) == 4 * ((len(payload) + 2) // 3), (name, len(got))
            outcome = interpret(run_cli(worker, 'decode', got.encode('ascii')))
            assert outcome == ('ok', payload), (name, outcome)
            rt = interpret(run_cli(worker, 'rt', payload))
            assert rt == ('ok', payload), (name, 'rt', rt)

        # 2. Error kind, offset and message from the same binary.
        for name, text, kind, offset, message in ERRORS:
            outcome = interpret(run_cli(worker, 'decode', text.encode('ascii')))
            assert outcome == ('error', kind, offset, message), (name, outcome)

        # 3. Differential test in both directions against Python.
        agreed = 0
        for name, payload, _want in CASES:
            theirs = pybase64.b64encode(payload).decode('ascii')
            assert encode(worker, payload) == theirs, (name, payload)
            assert pybase64.b64decode(encode(worker, payload), validate=True) == payload, name
            assert interpret(run_cli(worker, 'decode', theirs.encode('ascii'))) == ('ok', payload), name
            agreed += 1

        # 4. Random payloads: Qi encodes what Python encodes, each decodes the
        #    other's output, and `rt` survives the round trip.
        rng = random.Random(20261204)
        random_cases = 0
        for _ in range(300 if args.stress else 16):
            size = rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 15, 16, 17,
                               rng.randint(0, 64), rng.randint(0, 300)])
            payload = bytes(rng.randrange(256) for _ in range(size))
            ours = encode(worker, payload)
            theirs = pybase64.b64encode(payload).decode('ascii')
            assert ours == theirs, (size, payload, ours, theirs)
            assert pybase64.b64decode(ours, validate=True) == payload, (size, 'python read ours')
            assert interpret(run_cli(worker, 'decode', theirs.encode('ascii'))) == ('ok', payload), (size, 'qi read python')
            assert interpret(run_cli(worker, 'rt', payload)) == ('ok', payload), (size, 'rt')
            random_cases += 1

        # 5. Divergences are pinned, not accidental.
        for name, text, ours, theirs in DIVERGENT:
            outcome = interpret(run_cli(worker, 'decode', text.encode('ascii')))
            assert outcome[:3] == ours, (name, outcome, ours)
            python_result = pybase64.b64decode(text, validate=False)
            if isinstance(theirs, tuple):
                assert python_result in theirs, (name, 'python', python_result)
            else:
                assert python_result == theirs, (name, 'python', python_result)

        # 6. Python rejects the same malformed shapes that Qi rejects, so the
        #    strictness claim is not just an internal convention. The one
        #    leniency Python keeps even in strict mode is the pad bits, which is
        #    why `Zh==` is pinned above rather than claimed here.
        for text in ('Zg!=', 'AB C', '-_==', 'Zg=A', 'Z===', '====', 'Zg==\n'):
            try:
                pybase64.b64decode(text, validate=True)
            except (binascii.Error, ValueError):
                pass
            else:
                raise AssertionError(f'python validate=True accepted {text!r}')
        assert pybase64.b64decode('Zh==', validate=True) == b'f'

    print(f'PASS std/encoding/base64: {passed} unit tests; PE/ELF builds; '
          f'{len(CASES)} fixed vectors, {len(ERRORS)} error positions, '
          f'{agreed} Python-agreed vectors, {random_cases} random payloads '
          f'diffed against Python in both directions, '
          f'{len(DIVERGENT)} pinned divergences')


if __name__ == '__main__':
    main()
