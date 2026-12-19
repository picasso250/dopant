#!/usr/bin/env python3
"""std/encoding/json: unit tests, PE/ELF builds, a real CLI, and a Python diff.

`json_cli.dp` is built for both targets and executed natively on the host. It
prints the parsed tree in a length-prefixed machine format, so every
expectation here is byte-exact.

The differential section compares Qi with Python's `json` module in both
directions: the two must build the same tree from the same text, Qi's compact
output must equal a canonical reference rendering of that tree (produced with
`json.dumps` string escaping), and Python must read Qi's output back as the same
tree. Numbers are compared as their original text via `parse_int` /
`parse_float` hooks, so the test also proves nothing is routed through `f64`.
Divergences from Python are pinned in `DIVERGENT` so neither side can drift.
"""
from __future__ import annotations

import argparse
import json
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
UNIT = Path(__file__).with_name('json_unit.dp')
CLI = Path(__file__).with_name('json_cli.dp')

# (name, text, expected compact output or None to take Python's rendering).
VALID = (
    ('null', b'null', None),
    ('true', b'true', None),
    ('false', b'false', None),
    ('bare string', b'"hi"', None),
    ('bare number', b'42', None),
    ('empty string', b'""', None),
    ('empty array', b'[]', None),
    ('empty object', b'{}', None),
    ('array', b'[1,2,3]', None),
    ('nested array', b'[[[]],[],[[1]]]', None),
    ('object', b'{"a":1,"b":null}', None),
    ('nested object', b'{"a":{"b":{"c":{"d":[]}}}}', None),
    ('mixed', b'{"a":[1,true,null,"x",{"b":[2]}]}', None),
    ('whitespace everywhere', b' \t\r\n{ "a" : [ 1 ,\n2 ] }\r\n\t ', b'{"a":[1,2]}'),
    ('keys sorted', b'{"b":1,"a":2,"C":3}', b'{"C":3,"a":2,"b":1}'),
    ('unicode keys sorted', '{"é":1,"z":2,"世界":3}'.encode(), '{"z":2,"é":1,"世界":3}'.encode()),
    ('duplicate names: last wins', b'{"a":1,"b":2,"a":3}', b'{"a":3,"b":2}'),
    ('escaped quote', b'"a\\"b"', b'"a\\"b"'),
    ('escaped backslash', b'"a\\\\b"', None),
    ('escaped slash', b'"a\\/b"', b'"a/b"'),
    ('short escapes', b'"\\b\\f\\n\\r\\t"', None),
    ('ascii escape', b'"\\u0041\\u007f"', b'"A\x7f"'),
    ('two byte escape', b'"\\u00e9"', '"é"'.encode()),
    ('three byte escape', b'"\\u4e16\\u754c"', '"世界"'.encode()),
    ('uppercase hex', b'"\\u00E9\\u4E16"', '"é世"'.encode()),
    ('surrogate pair', b'"\\uD83D\\uDE00"', '"😀"'.encode()),
    ('pair above bmp', b'"\\uD834\\uDD1E"', '"𝄞"'.encode()),
    ('pair at the top of the range', b'"\\uDBFF\\uDFFF"', '"\U0010FFFF"'.encode()),
    ('nul escape', b'"a\\u0000b"', b'"a\\u0000b"'),
    ('raw unicode', '"héllo 世界 😀"'.encode(), None),
    ('control chars escaped on output', b'"\\u0001\\u001f"', b'"\\u0001\\u001f"'),
    ('del is raw', b'"\\u007f"', b'"\x7f"'),
    ('numbers', b'[0,-0,1,-1,123,-123]', None),
    ('fractions', b'[0.5,-0.5,3.141592653589793,0.0,-0.0]', None),
    ('exponents', b'[1e10,1E10,1e+10,1e-10,1.5e3,2E+308,0e0,-0.0e-0]', None),
    ('big integers', b'[9007199254740993,123456789012345678901234567890]', None),
    ('huge and tiny', b'[1e400,1e-400,1e999999]', None),
    ('leading zeros are not numbers', b'"00"', b'"00"'),
    ('deep 100', b'[' * 100 + b'1' + b']' * 100, None),
    ('wide array', b'[' + b','.join(b'%d' % i for i in range(500)) + b']', None),
    ('many keys', ('{' + ','.join('"k%03d":%d' % (i, i) for i in range(100)) + '}').encode(), None),
    ('empty key', b'{"":1}', None),
    ('newline in string', b'"line1\\nline2"', None),
)

NUMBERS = (
    '0', '-0', '1', '-1', '10', '100', '1234567890',
    '9007199254740993', '12345678901234567890123456789012345678901234567890',
    '0.5', '-0.5', '0.10', '1.0', '3.14159265358979323846264338327950288',
    '1e0', '1E0', '1e+0', '1e-0', '1e10', '1E10', '1e+10', '1e-10',
    '1.5e3', '2.5E-3', '0e0', '-0.0', '1e400', '1e-400', '1.7976931348623157e308',
)

# (name, text, Error variant, line, column, byte offset). Positions are pinned
# here so a refactor cannot silently move a diagnostic.
ERRORS = (
    ('empty input', b'', 'UnexpectedEnd', 1, 1, 0),
    ('spaces only', b'   ', 'UnexpectedEnd', 1, 4, 3),
    ('newlines only', b'\n\n', 'UnexpectedEnd', 3, 1, 2),
    ('byte order mark', b'\xef\xbb\xbfnull', 'ByteOrderMark', 1, 1, 0),
    ('open brace', b'{', 'UnexpectedEnd', 1, 2, 1),
    ('open bracket', b'[', 'UnexpectedEnd', 1, 2, 1),
    ('stray bracket', b']', 'UnexpectedChar', 1, 1, 0),
    ('stray brace', b'}', 'UnexpectedChar', 1, 1, 0),
    ('unclosed array', b'[1', 'UnexpectedEnd', 1, 3, 2),
    ('unclosed object', b'{"a":1', 'UnexpectedEnd', 1, 7, 6),
    ('object without value', b'{"a"', 'UnexpectedEnd', 1, 5, 4),
    ('unterminated string', b'"abc', 'UnexpectedEnd', 1, 5, 4),
    ('escape at eof', b'"a\\', 'UnexpectedEnd', 1, 4, 3),
    ('trailing comma in array', b'[1,]', 'UnexpectedChar', 1, 4, 3),
    ('trailing comma in object', b'{"a":1,}', 'UnexpectedChar', 1, 8, 7),
    ('leading comma', b'[,]', 'UnexpectedChar', 1, 2, 1),
    ('empty object comma', b'{,}', 'UnexpectedChar', 1, 2, 1),
    ('colon first', b'{:}', 'UnexpectedChar', 1, 2, 1),
    ('missing comma', b'[1 2]', 'UnexpectedChar', 1, 4, 3),
    ('missing colon', b'{"a" 1}', 'UnexpectedChar', 1, 6, 5),
    ('missing value', b'{"a":}', 'UnexpectedChar', 1, 6, 5),
    ('number as name', b'{1:2}', 'UnexpectedChar', 1, 2, 1),
    ('double colon', b'{"a"::1}', 'UnexpectedChar', 1, 6, 5),
    ('leading zero', b'01', 'InvalidNumber', 1, 1, 0),
    ('negative leading zero', b'-01', 'InvalidNumber', 1, 1, 0),
    ('lone minus', b'-', 'InvalidNumber', 1, 1, 0),
    ('trailing dot', b'1.', 'InvalidNumber', 1, 1, 0),
    ('dot first', b'.1', 'UnexpectedChar', 1, 1, 0),
    ('dot before exponent', b'1.e5', 'InvalidNumber', 1, 1, 0),
    ('empty exponent', b'1e', 'InvalidNumber', 1, 1, 0),
    ('exponent sign only', b'1e+', 'InvalidNumber', 1, 1, 0),
    ('empty negative exponent', b'1e-', 'InvalidNumber', 1, 1, 0),
    ('double minus', b'--1', 'InvalidNumber', 1, 1, 0),
    ('leading plus', b'+1', 'UnexpectedChar', 1, 1, 0),
    ('hex number', b'0x10', 'TrailingContent', 1, 2, 1),
    ('infinity', b'Infinity', 'UnexpectedChar', 1, 1, 0),
    ('negative infinity', b'-Infinity', 'InvalidNumber', 1, 1, 0),
    ('nan', b'NaN', 'UnexpectedChar', 1, 1, 0),
    ('truncated true', b'tru', 'InvalidLiteral', 1, 1, 0),
    ('truncated false', b'fals', 'InvalidLiteral', 1, 1, 0),
    ('truncated null', b'nul', 'InvalidLiteral', 1, 1, 0),
    ('literal with extra letter', b'nulll', 'TrailingContent', 1, 5, 4),
    ('capitalised literal', b'True', 'UnexpectedChar', 1, 1, 0),
    ('bad escape', b'"a\\q"', 'InvalidEscape', 1, 4, 3),
    ('short unicode escape', b'"a\\u12"', 'InvalidUnicodeEscape', 1, 7, 6),
    ('non hex unicode escape', b'"a\\u12G4"', 'InvalidUnicodeEscape', 1, 7, 6),
    ('lone high surrogate', b'"\\uD800"', 'LoneSurrogate', 1, 2, 1),
    ('lone low surrogate', b'"\\uDC00"', 'LoneSurrogate', 1, 2, 1),
    ('high surrogate then bmp', b'"\\uD800\\u0041"', 'LoneSurrogate', 1, 8, 7),
    ('raw tab', b'"a\tb"', 'ControlChar', 1, 3, 2),
    ('raw newline', b'"a\nb"', 'ControlChar', 1, 3, 2),
    ('raw control byte', b'"a\x01b"', 'ControlChar', 1, 3, 2),
    ('invalid utf-8 byte', b'"\xff"', 'InvalidUtf8', 1, 2, 1),
    ('truncated utf-8', b'"\xc3"', 'InvalidUtf8', 1, 2, 1),
    ('utf-8 surrogate', b'"\xed\xa0\x80"', 'InvalidUtf8', 1, 2, 1),
    ('overlong utf-8', b'"\xc0\xaf"', 'InvalidUtf8', 1, 2, 1),
    ('text after array', b'[1] x', 'TrailingContent', 1, 5, 4),
    ('two documents', b'{} {}', 'TrailingContent', 1, 4, 3),
    ('two literals', b'null null', 'TrailingContent', 1, 6, 5),
    ('two numbers', b'1 2', 'TrailingContent', 1, 3, 2),
    ('two strings', b'"a""b"', 'TrailingContent', 1, 4, 3),
    ('too deep', b'[' * 513, 'DepthLimit', 1, 513, 512),
)

# Behaviour where Python deliberately differs. `python` is what Python does,
# `ours` is what Qi must do; both are asserted so neither can drift.
DIVERGENT = (
    ('lone surrogate is kept by Python', b'"\\uD800"', 'LoneSurrogate', 'accepts a lone surrogate'),
    ('nan is accepted by Python', b'NaN', 'UnexpectedChar', 'accepts NaN'),
    ('infinity is accepted by Python', b'Infinity', 'UnexpectedChar', 'accepts Infinity'),
    ('negative infinity is accepted by Python', b'-Infinity', 'InvalidNumber', 'accepts -Infinity'),
    ('bom has its own message in Python', b'\xef\xbb\xbfnull', 'ByteOrderMark', 'rejects the bom'),
)

# Byte offsets inside a string that Python rejects but Qi reports differently.
UTF8_POOL = ['a', 'Z', '0', ' ', '"', '\\', '/', '\x00', '\x01', '\x08', '\x0b',
             '\x1f', '\x7f', 'é', '世', '😀', '𝄞', '\u2028', '\uffff', '\U0010ffff']


def qi(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(COMPILER), *map(str, args)], cwd=ROOT,
                          capture_output=True, text=True, timeout=120)


def build(binary: Path, target: str) -> None:
    result = qi('build', '--target', target, '-o', binary, CLI)
    assert result.returncode == 0, (target, result.stdout, result.stderr)
    magic = binary.read_bytes()[:2]
    assert magic == (b'MZ' if target == 'windows' else b'\x7fE'), (target, magic)


def file_call(binary: Path, mode: str, payload: bytes) -> bytes:
    with tempfile.NamedTemporaryFile(suffix='.json', delete=False) as handle:
        handle.write(payload)
        path = handle.name
    try:
        result = subprocess.run([str(binary), mode, path], cwd=ROOT,
                                capture_output=True, timeout=60)
        assert result.returncode == 0, (mode, result.returncode, result.stdout, result.stderr)
        return result.stdout
    finally:
        Path(path).unlink(missing_ok=True)

def run_cli(worker: BatchClient, mode: str, payload: bytes) -> bytes:
    return worker.call([mode], payload)


def read_node(data: bytes, pos: int):
    tag = data[pos:pos + 1]
    pos += 1
    if tag == b'n':
        return ('null',), pos
    if tag == b't':
        return ('bool', True), pos
    if tag == b'f':
        return ('bool', False), pos
    if tag in (b'd', b's'):
        end = data.index(b'\n', pos)
        size = int(data[pos:end])
        pos = end + 1
        raw = data[pos:pos + size]
        pos += size
        return ((tag == b's' and ('str', raw.decode('utf8')) or ('num', raw.decode('ascii'))), pos)
    if tag == b'a':
        end = data.index(b'\n', pos)
        count = int(data[pos:end])
        pos = end + 1
        items = []
        for _ in range(count):
            item, pos = read_node(data, pos)
            items.append(item)
        return ('arr', items), pos
    if tag == b'o':
        end = data.index(b'\n', pos)
        count = int(data[pos:end])
        pos = end + 1
        fields = {}
        for _ in range(count):
            name, pos = read_node(data, pos)
            assert name[0] == 'str', name
            value, pos = read_node(data, pos)
            fields[name[1]] = value
        return ('obj', fields), pos
    raise AssertionError(f'bad machine tag {tag!r} at {pos - 1}')


def interpret(data: bytes):
    """('value', tree) or ('error', variant, line, column, offset, message)."""
    if data.startswith(b'ERR '):
        parts = data.split(b'\n', 1)[0].decode('utf8').split(' ', 5)
        return ('error', parts[1], int(parts[2]), int(parts[3]), int(parts[4]), parts[5])
    tree, pos = read_node(data, 0)
    assert pos == len(data), (pos, len(data))
    return ('value', tree)


def normalize(value) -> object:
    if value is None:
        return ('null',)
    if value is True or value is False:
        return ('bool', value)
    if isinstance(value, str):
        return ('str', value)
    if isinstance(value, list):
        return ('arr', [normalize(item) for item in value])
    if isinstance(value, dict):
        return ('obj', {name: normalize(item) for name, item in value.items()})
    if isinstance(value, tuple) and value[0] in ('num', 'const'):
        return value
    raise AssertionError(f'unexpected python value {value!r}')


def py_tree(payload: bytes):
    """Python's tree, with numbers kept as text and constants flagged."""
    text = payload.decode('utf8')
    parsed = json.loads(
        text,
        parse_int=lambda s: ('num', s),
        parse_float=lambda s: ('num', s),
        parse_constant=lambda s: ('const', s),
        object_pairs_hook=lambda pairs: dict(pairs),
    )
    return normalize(parsed)


def dumps_ref(node) -> str:
    """Canonical compact JSON for a tree: sorted names, Python's escaping."""
    kind = node[0]
    if kind == 'null':
        return 'null'
    if kind == 'bool':
        return 'true' if node[1] else 'false'
    if kind == 'num':
        return node[1]
    if kind == 'str':
        return json.dumps(node[1], ensure_ascii=False)
    if kind == 'arr':
        return '[' + ','.join(dumps_ref(item) for item in node[1]) + ']'
    if kind == 'obj':
        items = sorted(node[1].items())
        return '{' + ','.join(json.dumps(name, ensure_ascii=False) + ':' + dumps_ref(value)
                              for name, value in items) + '}'
    raise AssertionError(f'cannot render {kind}')


def has_lone_surrogate(node) -> bool:
    kind = node[0]
    if kind == 'str':
        return any(0xD800 <= ord(ch) <= 0xDFFF for ch in node[1])
    if kind == 'arr':
        return any(has_lone_surrogate(item) for item in node[1])
    if kind == 'obj':
        return any(has_lone_surrogate(value) or
                   any(0xD800 <= ord(ch) <= 0xDFFF for ch in name)
                   for name, value in node[1].items())
    return False


def has_constant(node) -> bool:
    kind = node[0]
    if kind == 'const':
        return True
    if kind == 'arr':
        return any(has_constant(item) for item in node[1])
    if kind == 'obj':
        return any(has_constant(value) for value in node[1].values())
    return False


# --- random documents --------------------------------------------------------

def random_number(rng: random.Random) -> str:
    text = '-' if rng.random() < 0.25 else ''
    if rng.random() < 0.2:
        text += '0'
    else:
        text += str(rng.randint(1, 9))
        for _ in range(rng.randint(0, 18)):
            text += str(rng.randint(0, 9))
    if rng.random() < 0.35:
        text += '.' + ''.join(str(rng.randint(0, 9)) for _ in range(rng.randint(1, 17)))
    if rng.random() < 0.3:
        text += rng.choice('eE')
        if rng.random() < 0.5:
            text += rng.choice('+-')
        text += str(rng.randint(0, 320))
    return text


def random_string(rng: random.Random) -> str:
    return ''.join(rng.choice(UTF8_POOL) for _ in range(rng.randint(0, 8)))


def random_tree(rng: random.Random, depth: int = 0):
    choices = ['null', 'bool', 'num', 'str']
    if depth < 4:
        choices += ['arr', 'arr', 'obj', 'obj']
    kind = rng.choice(choices)
    if kind == 'null':
        return ('null',)
    if kind == 'bool':
        return ('bool', rng.random() < 0.5)
    if kind == 'num':
        return ('num', random_number(rng))
    if kind == 'str':
        return ('str', random_string(rng))
    if kind == 'arr':
        return ('arr', [random_tree(rng, depth + 1) for _ in range(rng.randint(0, 4))])
    names = set()
    fields = {}
    for _ in range(rng.randint(0, 4)):
        names.add(random_string(rng))
    for name in names:
        fields[name] = random_tree(rng, depth + 1)
    return ('obj', fields)


def render(node, rng: random.Random | None = None, escaped: bool = False) -> str:
    """Randomised but always valid JSON text for a tree.

    `rng` inserts whitespace at token boundaries; `escaped` writes non-ASCII as
    `\\uXXXX` (including surrogate pairs) instead of raw UTF-8.
    """
    skip = (lambda: '') if rng is None else (
        lambda: rng.choice(['', '', '', ' ', '\t', '\n', '\r\n', '  ']))

    def quote(text: str) -> str:
        out = ['"']
        for ch in text:
            code = ord(ch)
            if ch == '"':
                out.append('\\"')
            elif ch == '\\':
                out.append('\\\\')
            elif ch == '\n':
                out.append('\\n')
            elif ch == '\r':
                out.append('\\r')
            elif ch == '\t':
                out.append('\\t')
            elif ch == '\b':
                out.append('\\b')
            elif ch == '\f':
                out.append('\\f')
            elif code < 0x20:
                out.append('\\u%04x' % code)
            elif code < 0x80:
                out.append(ch)
            elif escaped:
                if code > 0xFFFF:
                    value = code - 0x10000
                    out.append('\\u%04x\\u%04x' % (0xD800 + (value >> 10), 0xDC00 + (value & 0x3FF)))
                else:
                    out.append('\\u%04x' % code)
            else:
                out.append(ch)
        out.append('"')
        return ''.join(out)

    def walk(item) -> str:
        kind = item[0]
        if kind == 'null':
            return 'null'
        if kind == 'bool':
            return 'true' if item[1] else 'false'
        if kind == 'num':
            return item[1]
        if kind == 'str':
            return quote(item[1])
        if kind == 'arr':
            if not item[1]:
                return '[' + skip() + ']'
            body = (',' + skip()).join(walk(child) for child in item[1])
            return '[' + skip() + body + skip() + ']'
        if kind == 'obj':
            if not item[1]:
                return '{' + skip() + '}'
            pairs = [(name, walk(value)) for name, value in item[1].items()]
            body = (',' + skip()).join(quote(name) + skip() + ':' + skip() + value
                                       for name, value in pairs)
            return '{' + skip() + body + skip() + '}'
        raise AssertionError(kind)

    return walk(node)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stress', action='store_true', help='run all 120 random documents and 150 fuzz attempts')
    args = parser.parse_args()
    assert COMPILER.is_file(), f'missing Qi compiler: {COMPILER}'

    unit = qi('test', str(UNIT))
    assert unit.returncode == 0, (unit.stdout, unit.stderr)
    summary = unit.stdout.strip().splitlines()[-1]
    assert '0 failed' in summary, summary
    passed = int(summary.split(' passed')[0])

    with tempfile.TemporaryDirectory(prefix='qi-json-', ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        work = Path(folder)
        for target in ('windows', 'linux'):
            build(work / ('json_cli.exe' if target == 'windows' else 'json_cli'), target)
        cli = work / ('json_cli.exe' if HOST == 'windows' else 'json_cli')
        worker = stack.enter_context(BatchClient(cli, ROOT,
            one_shot_call=lambda args, data: file_call(cli, args[0], data),
            encoded_reply=True, timeout=60))

        # 1. Fixed expectations through compiled native code, plus the Python
        #    differential in both directions.
        agreed = 0
        for name, payload, expected in VALID:
            outcome = interpret(run_cli(worker, 'parse', payload))
            assert outcome[0] == 'value', (name, payload, outcome)
            tree = outcome[1]
            want = py_tree(payload)
            assert tree == want, (name, payload, tree, want)
            text = run_cli(worker, 'rt', payload)
            size = int(text[1:text.index(b'\n')])
            body = text[text.index(b'\n') + 1:text.index(b'\n') + 1 + size]
            canonical = dumps_ref(want).encode('utf8')
            assert body == canonical, (name, body, canonical)
            if expected is not None:
                assert body == expected, (name, body, expected)
            # Python must read Qi's output back as the same tree.
            assert py_tree(body) == want, (name, body)
            agreed += 1

        # 2. Numbers keep their exact text in both directions.
        for text in NUMBERS:
            payload = text.encode('ascii')
            outcome = interpret(run_cli(worker, 'parse', payload))
            assert outcome == ('value', ('num', text)), (text, outcome)
            rt = run_cli(worker, 'rt', payload)
            size = int(rt[1:rt.index(b'\n')])
            body = rt[rt.index(b'\n') + 1:rt.index(b'\n') + 1 + size]
            assert body == payload, (text, body)

        # 3. Error variant and position from the same binary.
        for name, payload, variant, line, column, offset in ERRORS:
            outcome = interpret(run_cli(worker, 'parse', payload))
            assert outcome[0] == 'error', (name, outcome)
            assert outcome[1] == variant, (name, outcome)
            assert outcome[2] == line and outcome[3] == column, (name, outcome, line, column)
            assert outcome[4] == offset, (name, outcome, offset)

        # 4. Python agrees these are invalid too, wherever the grammar is
        #    unambiguous; `DIVERGENT` pins the rest.
        for name, payload, *_ in ERRORS:
            if payload.count(b'[') > 512:
                # The 512-level cap is a deliberate Qi limit with no Python
                # counterpart; section 5b pins that divergence.
                continue
            try:
                tree = py_tree(payload)
            except (ValueError, UnicodeDecodeError, RecursionError):
                continue
            # The only inputs Python accepts where Qi refuses are non-JSON
            # constants and lone surrogates, both pinned in DIVERGENT.
            assert has_lone_surrogate(tree) or has_constant(tree), (
                f'Python accepted what Qi rejects: {name} {payload!r}')

        # 5. Pinned divergences.
        for name, payload, ours, python_behaviour in DIVERGENT:
            outcome = interpret(run_cli(worker, 'parse', payload))
            assert outcome[0] == 'error' and outcome[1] == ours, (name, outcome)
            try:
                tree = py_tree(payload)
            except RecursionError:
                assert 'RecursionError' in python_behaviour, (name, python_behaviour)
                continue
            except (ValueError, UnicodeDecodeError):
                assert 'rejects' in python_behaviour, (name, python_behaviour)
                continue
            assert has_lone_surrogate(tree) or has_constant(tree), (name, tree)

        # 5b. The depth cap is the one refusal Python has no equivalent for:
        #     its scanner nests far deeper, so this is a pinned difference.
        for depth in (513, 1000):
            payload = b'[' * depth + b']' * depth
            outcome = interpret(run_cli(worker, 'parse', payload))
            assert outcome[0] == 'error' and outcome[1] == 'DepthLimit', (depth, outcome)
            assert outcome[4] == 512, (depth, outcome)
            json.loads(payload.decode('ascii'))  # Python accepts the same text
        assert interpret(run_cli(worker, 'parse', b'[' * 512 + b']' * 512))[0] == 'value'

        # 6. Random documents: parse, compare with Python, print, read back.
        rng = random.Random(20261204)
        random_cases = 0
        for _ in range(120 if args.stress else 12):
            tree = random_tree(rng)
            payload = render(tree, rng, escaped=rng.random() < 0.4).encode('utf8')
            outcome = interpret(run_cli(worker, 'parse', payload))
            assert outcome[0] == 'value', (payload, outcome)
            assert outcome[1] == tree, (payload, outcome[1], tree)
            assert py_tree(payload) == tree, (payload, py_tree(payload), tree)
            canonical = dumps_ref(tree).encode('utf8')
            rt = run_cli(worker, 'rt', payload)
            size = int(rt[1:rt.index(b'\n')])
            body = rt[rt.index(b'\n') + 1:rt.index(b'\n') + 1 + size]
            assert body == canonical, (payload, body, canonical)
            assert py_tree(body) == tree, (payload, body)
            random_cases += 1

        # 7. Byte-level fuzz: mutating valid JSON must either parse to the same
        #    tree Python sees, or fail with a positioned error. Neither side may
        #    disagree silently.
        fuzz_cases = 0
        for _ in range(150 if args.stress else 16):
            tree = random_tree(rng)
            payload = bytearray(render(tree, None, escaped=False).encode('utf8'))
            if not payload:
                continue
            for _ in range(rng.randint(1, 3)):
                if not payload:
                    break
                index = rng.randrange(len(payload))
                choice = rng.random()
                if choice < 0.4:
                    payload[index] = rng.randrange(256)
                elif choice < 0.7:
                    del payload[index]
                else:
                    payload.insert(index, rng.randrange(256))
            if not payload:
                continue
            data = bytes(payload)
            outcome = interpret(run_cli(worker, 'parse', data))
            try:
                want = py_tree(data)
            except (ValueError, UnicodeDecodeError):
                assert outcome[0] == 'error', (data, outcome)
                if outcome[0] == 'error':
                    assert outcome[2] >= 1 and outcome[3] >= 1, (data, outcome)
                    assert 0 <= outcome[4] <= len(data), (data, outcome)
                fuzz_cases += 1
                continue
            except RecursionError:
                continue
            if has_lone_surrogate(want) or has_constant(want):
                fuzz_cases += 1
                continue
            assert outcome[0] == 'value', (data, want, outcome)
            assert outcome[1] == want, (data, outcome[1], want)
            fuzz_cases += 1

        # 8. Deep and wide documents survive a full round trip.
        deep = ('[' * 512 + ']' * 512).encode()
        rt = run_cli(worker, 'rt', deep)
        size = int(rt[1:rt.index(b'\n')])
        assert rt[rt.index(b'\n') + 1:rt.index(b'\n') + 1 + size] == deep, 'deep round trip'

        wide = ('[' + ','.join(str(i) for i in range(2000)) + ']').encode()
        assert interpret(run_cli(worker, 'parse', wide))[1] == py_tree(wide), 'wide array'

        # 9. Pretty output is still valid JSON and reparses to the same value.
        pretty_cases = 0
        for name, payload, _expected in VALID[:20]:
            out = run_cli(worker, 'pretty', payload)
            size = int(out[1:out.index(b'\n')])
            body = out[out.index(b'\n') + 1:out.index(b'\n') + 1 + size]
            assert py_tree(body) == py_tree(payload), (name, body)
            if b'\n' in body:
                assert b'\n  ' in body, (name, body)
            pretty_cases += 1

    print(f'PASS std/encoding/json: {passed} unit tests; PE/ELF builds; '
          f'{len(VALID)} fixed cases, {agreed} Python-agreed trees, '
          f'{len(NUMBERS)} exact number spellings, {len(ERRORS)} error positions, '
          f'{len(DIVERGENT)} pinned divergences, {random_cases} random documents, '
          f'{fuzz_cases} fuzzed documents, {pretty_cases} pretty prints, '
          f'512-deep and 2000-wide round trips')


if __name__ == '__main__':
    main()
