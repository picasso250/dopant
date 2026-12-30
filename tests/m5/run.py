#!/usr/bin/env python3
"""M5.1 surface syntax, recovery, runtime and executable format regressions."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path


FEATURES = Path(__file__).with_name("features.dp")
# Each snippet must identify the root cause without unrelated diagnostics.
ERRORS = [
    ("let x = []", "E0118"),
    ("let x = {}", "E0118"),
    ("let x = list[i64]{ 1, false }", "E0304"),
    ('let x = list[i64]{ print("") }', "E0304"),
    ('let x = map[i64, i64]{ 1: print("") }', "E0304"),
    ('let x = map[str, bool]{ print(""): true }', "E0304"),
    ("let x = map[list[i64], bool]{ list[i64]{ 1 }: true }", "E0316"),
    ("let x: list[u8] = list[u8]{ n }", "E0304"),
    ("let x: map[u8, str] = map[u8, str]{ n: s }", "E0304"),
    ("let x: map[str, u8] = map[str, u8]{ s: n }", "E0304"),
    ("let x: u8 = if true { 1 } else { n }", "E0304"),
    ("let x = if true { 1 } else { false }", "E0304"),
    ("let x = if 1 { 1 } else { 2 }", "E0301"),
    ("let x = if true { 1 }", "E0101"),
    ("let x = if true { 1 2 } else { 3 }", "E0101"),
    ("let f = fun(): i64 { assert(true, if true { ret 1 } else { ret 2 }) }", "E0205"),
    ("let f = fun(): i64 { let x = false && (if true { ret 1 } else { ret 2 }) }", "E0205"),
    ("let x = match true { true => 1, false => { n = 1 } }", "E0304"),
    ("b += false", "E0304"),
    ("b -= s", "E0304"),
    ("s -= s", "E0304"),
    ("n += s", "E0304"),
    ("let f = fun(): void { n += 1 }", "E0317"),
    ("let f = fun(): void { b += 1 }", "E0317"),
    ("sl.len -= 1", "E0317"),
    ("sl[0] += 1", "E0317"),
    ("m.len -= 1", "E0317"),
    ("s.len += 1", "E0317"),
    ("s.data[0] += 1", "E0317"),
    ("s.data += 1", "E0317"),
    ("let f = parse_i64", "E0311"),
    ("let x = parse_i64(1)", "E0312"),
    ("match maybe {\nnone => 1 +\nsome(v) => v\n}", "E0118"),
    ("match maybe {\nsome(v) => maybe ??\nnone => 2\n}", "E0118"),
    ("match maybe {\nsome( => n\nnone => n\n}", "E0101"),
    ("match maybe {\nnone { ret }\nsome(v) => ret\n}", "E0101"),
    ("match maybe {\nnone => let x = map[i64, i64]{ 1: 2 }\nsome(v) => ret\n}", "E0118"),
    ("let x = list[i64]{ 1 2 }", "E0101"),
    ('let x = list[i64]{ map[str, i64]{ "a" 1 }, 2 }', "E0101"),
    ('let x = list[map[i64, i64]]{ map[i64, i64]{ 1: 2 },, map[i64, i64]{ 3: 4 } }', "E0118"),
    ('let x = list[map[i64, i64]]{ map[i64, i64]{ 1: 2 }, 3 }', "E0304"),
    ('let x = map[str, i64]{ "a": 2', "E0101"),
    ('let x = map[str, list[i64]]{ "a": list[i64]{ 1 2 }, "b": list[i64]{ 3 } }', "E0101"),
    ('let x = map[str, i64]{ "a" 1 }', "E0101"),
    ("let x = [1, 2]", "E0118"),
    ('let x = {"a": 1}', "E0118"),
]
PREFIX = """fun check(n: i64, b: u8, s: str, xs: list[i64], sl: view[i64], m: map[str, i64], maybe: option[i64]): void {
"""


def main():
    compiler = compiler_path()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        # Give the main fixture a nonzero closure ID base when merging source files.
        prelude = work / "prelude.dp"
        prelude.write_text("fun dummy(): fun(): i64 { ret fun(): i64 { ret 1 } }\nfun main(): void { run_features() }\n", encoding="utf-8")
        fixture = work / FEATURES.name
        fixture.write_bytes(FEATURES.read_bytes())
        for target in ("windows", "linux"):
            exe = work / ("features.exe" if target == "windows" else "features")
            subprocess.run([compiler, "build", "--target", target, "-o", exe, prelude, fixture],
                           check=True, timeout=30)
            data = exe.read_bytes()
            if target == "windows":
                pe = struct.unpack_from("<I", data, 0x3C)[0]
                optional = pe + 24
                assert data[pe:pe + 4] == b"PE\0\0"
                assert struct.unpack_from("<H", data, optional)[0] == 0x20B
                assert struct.unpack_from("<Q", data, optional + 72)[0] == 8 * 1024 * 1024
            else:
                assert data[:6] == b"\x7fELF\x02\x01"
                phoff = struct.unpack_from("<Q", data, 32)[0]
                size, count = struct.unpack_from("<HH", data, 54)
                headers = [struct.unpack_from("<I", data, phoff + i * size)[0] for i in range(count)]
                assert 1 in headers and 2 not in headers and 3 not in headers
            if target == ("linux" if sys.platform.startswith("linux") else "windows"):
                proc = subprocess.run([exe], capture_output=True, check=True, timeout=30)
                assert proc.stdout.strip() == b"M5.1 OK", proc.stdout
        path = work / "invalid.dp"
        for snippet, expected in ERRORS:
            # An independent error after the damaged construct proves recovery stayed in the function.
            path.write_text(PREFIX + snippet + '\nprint(missing)\n}\n', encoding="utf-8")
            proc = subprocess.run([compiler, "check", "--error-format=json", path],
                                  capture_output=True, text=True, timeout=10)
            assert proc.returncode == 1, (snippet, proc.returncode, proc.stdout)
            codes = [d["code"] for d in json.loads(proc.stdout)]
            # M10 adds an opener-position diagnostic for incomplete delimiters.
            if "E0121" in codes:
                assert codes[0] == "E0121" and codes[1:] == [expected, "E0306"], (snippet, codes, proc.stdout)
            else:
                assert codes == [expected, "E0306"], (snippet, codes, proc.stdout)
    print(f"PASS M5.1 native execution, PE32+, static ELF64 and {len(ERRORS)} diagnostic cases")


if __name__ == "__main__":
    main()
