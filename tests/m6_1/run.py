#!/usr/bin/env python3
"""M6.1: unified ?, ??, output builtins, i64::MIN and for true."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS))
from dopant_runner import compiler_path  # noqa: E402


HERE = Path(__file__).resolve().parent

DIAGS = [
    ("fun f(): i64 {\n    let x: option[i64] = some(1)\n    ret x?\n}\n", ["E0405"]),
    ("fun f(): void {\n    let x: option[i64] = some(1)\n    let y = x?\n}\n", ["E0405"]),
    ("fun f(): !i64 {\n    let x: option[i64] = some(1)\n    let y = x?\n    ret y\n}\n", ["E0406"]),
    ("fun g(): !i64 { ret 1 }\nfun f(): option[i64] {\n    let y = g()?\n    ret some(y)\n}\n", ["E0406"]),
    ("fun f(): option[i64] {\n    let x = 42?\n    ret some(x)\n}\n", ["E0406"]),
    ("fun f(): i64 {\n    ret 42 ?? 1\n}\n", ["E0313"]),
    ("fun f(): i64 {\n    ret some(1) ?? \"bad\"\n}\n", ["E0304"]),
    ("fun g(): !i64 { ret 1 }\nfun f(): i64 {\n    ret g() ?? \"bad\"\n}\n", ["E0304"]),
    ("fun f(): void {\n    let b: u8 = -9223372036854775808\n}\n", ["E0304"]),
    ("fun f(): i64 {\n    ret 9223372036854775808\n}\n", ["E0005"]),
    ("fun f(): i64 {\n    ret 0x8000000000000000\n}\n", ["E0005"]),
    ("fun f(): i64 {\n    ret -(9223372036854775808)\n}\n", ["E0005"]),
    ("fun f(): i64 {\n    ret -9223372036854775809\n}\n", ["E0005"]),
    ("fun f(c: bool): i64 {\n    for true {\n        if c {\n            break\n        }\n    }\n}\n", ["E0205"]),
    ("fun f(o: option[i64]): i64 {\n    for true {\n        let x = o ?? break\n    }\n}\n", ["E0205"]),
    ("fun f(o: option[i64]): i64 {\n    let x = o ?? break\n    ret x\n}\n", ["E0112"]),
    ("fun f(o: option[i64]): i64 {\n    let x = o ?? continue\n    ret x\n}\n", ["E0113"]),
]

for _name in ("println", "eprint", "eprintln"):
    DIAGS.append((f"fun f(): void {{\n    {_name}()\n}}\n", ["E0312"]))
    DIAGS.append((f"fun f(): void {{\n    {_name}(1)\n}}\n", ["E0304"]))
    DIAGS.append((f"fun f(): void {{\n    let g = {_name}\n}}\n", ["E0311"]))

MESSY = """fun show(opt: option[i64],flag: bool): option[i64] {
let x=opt??-1
let y=opt??!flag
let z=opt??ret none
let m=-9223372036854775808
ret some(x+y+m)
}
fun maps(opt_map: option[map[str, i64]]): map[str, i64] {
ret opt_map??map[str, i64]{}
}
fun maps2(opt_map: option[map[str, i64]]): map[str, i64] {
ret opt_map??map[str, i64]{ "a": 1 }
}
"""

EXPECTED_FMT = """fun show(opt: option[i64], flag: bool): option[i64] {
    let x = opt ?? -1
    let y = opt ?? !flag
    let z = opt ?? ret none
    let m = -9223372036854775808
    ret some(x + y + m)
}
fun maps(opt_map: option[map[str, i64]]): map[str, i64] {
    ret opt_map ?? map[str, i64] {}
}
fun maps2(opt_map: option[map[str, i64]]): map[str, i64] {
    ret opt_map ?? map[str, i64] { "a": 1 }
}
"""


def build(compiler: Path, source: Path, exe: Path, target: str) -> None:
    subprocess.run(
        [str(compiler), "build", "--target", target, "-o", str(exe), str(source)],
        check=True,
        timeout=60,
    )


def assert_image(data: bytes, target: str) -> None:
    if target == "windows":
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        optional = pe + 24
        assert data[pe:pe + 4] == b"PE\0\0"
        assert struct.unpack_from("<H", data, optional)[0] == 0x20B
    else:
        assert data[:6] == b"\x7fELF\x02\x01"
        phoff = struct.unpack_from("<Q", data, 32)[0]
        size, count = struct.unpack_from("<HH", data, 54)
        headers = [struct.unpack_from("<I", data, phoff + i * size)[0] for i in range(count)]
        assert 1 in headers and 2 not in headers and 3 not in headers


def host_target() -> str:
    if sys.platform.startswith("linux"):
        return "linux"
    return "windows"


def main() -> None:
    compiler = compiler_path()
    host = host_target()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        work = Path(directory)
        for target in ("windows", "linux"):
            for source in (HERE / "features.dp", HERE / "stdio.dp", HERE / "panic_ok.dp", HERE / "panic_none.dp", HERE / "ensures_fail.dp"):
                exe = work / f"{source.stem}-{target}"
                if target == "windows":
                    exe = exe.with_suffix(".exe")
                build(compiler, source, exe, target)
                assert_image(exe.read_bytes(), target)
        suffix = ".exe" if host == "windows" else ""
        features = work / f"features-{host}{suffix}"
        proc = subprocess.run([features], capture_output=True, timeout=30)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == b"M6.1 OK", proc.stdout
        stdio = work / f"stdio-{host}{suffix}"
        proc = subprocess.run([stdio], capture_output=True, timeout=30)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == b"AB\n", proc.stdout
        assert proc.stderr == b"CD\n", proc.stderr
        calm = work / f"panic_ok-{host}{suffix}"
        proc = subprocess.run([calm], capture_output=True, timeout=30)
        assert proc.returncode == 0, proc.stdout
        assert proc.stdout == b"calm\n", proc.stdout
        assert b"PANIC" not in proc.stdout
        boom = work / f"panic_none-{host}{suffix}"
        proc = subprocess.run([boom], capture_output=True, timeout=30)
        assert proc.returncode == 1, proc.stdout
        assert b"PANIC" in proc.stdout and b"boom" in proc.stdout
        assert b"reached" not in proc.stdout
        fail = work / f"ensures_fail-{host}{suffix}"
        proc = subprocess.run([fail], capture_output=True, timeout=30)
        assert proc.returncode == 1, proc.stdout
        assert b"CONTRACT" in proc.stdout
        assert b"reached" not in proc.stdout
        path = work / "diag.dp"
        for source, expected in DIAGS:
            path.write_bytes(source.encode("utf-8"))
            proc = subprocess.run(
                [str(compiler), "check", "--error-format=json", str(path)],
                capture_output=True,
                text=True,
                timeout=20,
            )
            assert proc.returncode == 1, (source, proc.returncode, proc.stdout, proc.stderr)
            codes = [item["code"] for item in json.loads(proc.stdout)]
            assert codes == expected, (source, codes, proc.stdout)
        messy = work / "messy.dp"
        messy.write_bytes(MESSY.encode("utf-8"))
        proc = subprocess.run([str(compiler), "fmt", "--stdout", str(messy)], capture_output=True, timeout=20)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.decode("utf-8") == EXPECTED_FMT, proc.stdout.decode("utf-8")
        once = work / "once.dp"
        once.write_bytes(proc.stdout)
        proc2 = subprocess.run([str(compiler), "fmt", "--stdout", str(once)], capture_output=True, timeout=20)
        assert proc2.returncode == 0, proc2.stderr
        assert proc2.stdout == proc.stdout
    print(f"PASS M6.1 native execution, PE32+, static ELF64, fmt and {len(DIAGS)} diagnostic cases")


if __name__ == "__main__":
    main()
