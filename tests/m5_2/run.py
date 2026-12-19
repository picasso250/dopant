#!/usr/bin/env python3
"""M5.2: contextual `for..in` loops, read-only str indexing, string stdlib and panic."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS))
import dopant_runner


FEATURES = Path(__file__).with_name("features.dp")

STR_OOB = """fun main(): void {
    let s = "abc"
    print(str(s[3]))
}
"""

STR_OOB_NEG = """fun main(): void {
    let s = "abc"
    print(str(s[0 - 1]))
}
"""

PANIC_IF = """fun pick(ok_flag: bool): i64 {
    let v = if ok_flag { 41 } else { panic("if branch") }
    ret v + 1
}

fun main(): void {
    print(str(pick(false)))
}
"""

PANIC_MATCH = """fun unwrap(r: option[i64]): i64 {
    ret match r {
        some(v) => v
        none => panic("missing")
    }
}

fun main(): void {
    print(str(unwrap(none)))
}
"""

PANIC_RETURN = """fun require_value(ok_flag: bool): i64 {
    if !ok_flag {
        panic("no value")
    }
    ret 7
}

fun main(): void {
    print(str(require_value(false)))
}
"""

PANIC_DIVERGING = """fun never(): i64 {
    panic("todo")
}

fun main(): void {
    let junk = list_fill(64, 1)
    print(str(never() + junk.len))
}
"""

BAD_ITER = """fun over_map(m: map[str, i64]): void {
    for x in m {
    }
}

fun over_int(n: i64): void {
    for x in n {
    }
}
"""

BAD_STR_METHOD = """fun f(s: str): void {
    let a = s.repeat(2)
    let b = s.contains()
    let c = s.trim("x")
    let d = s.contains(1)
}
"""

BAD_STR_ASSIGN = """fun f(s: str): void {
    s[0] = 65
    s[1] += 1
}
"""

BAD_PANIC = """fun f(): void {
    panic()
    panic(1)
    let g = panic
}
"""

BAD_SHORT_CIRCUIT = """fun a(): i64 {
    false && panic("x")
}

fun b(): i64 {
    assert(true, panic("x"))
}
"""

BAD_RANGE = """fun f(s: str): void {
    for i in s..2 {
    }
    for j in 0..s {
    }
}
"""

IN_CONTEXTUAL = """fun in_word_cond(): i64 {
    let in_word = 3
    let n = 0
    for in_word > 0 {
        n += 1
        in_word -= 1
    }
    ret n
}

fun in_named(): i64 {
    let in = 2
    let n = 0
    for in > 0 {
        n += 1
        in -= 1
    }
    ret n
}

fun main(): void {
    print(str(in_word_cond() + in_named()))
    print("\\n")
}
"""


def run_qi(compiler: Path, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(compiler), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=120,
    )


def check_codes(compiler: Path, work: Path, name: str, source: str, expected: list[str]) -> bool:
    path = work / name
    path.write_text(source, encoding="utf-8", newline="\n")
    res = run_qi(compiler, work, "check", "--error-format=json", name)
    if res.returncode == 0:
        print(f"  FAIL  {name}: check unexpectedly passed")
        return False
    try:
        codes = [d["code"] for d in json.loads(res.stdout)]
    except json.JSONDecodeError:
        print(f"  FAIL  {name}: expected JSON diagnostics, got:\n{res.stdout}\n{res.stderr}")
        return False
    if codes != expected:
        print(f"  FAIL  {name}: expected {expected}, got {codes}\n{res.stdout}")
        return False
    print(f"  PASS  {name} ({', '.join(codes)})")
    return True


def run_trap(compiler: Path, work: Path, name: str, source: str, needle: str) -> bool:
    path = work / name
    path.write_text(source, encoding="utf-8", newline="\n")
    exe = work / (name.removesuffix(".dp") + ("" if sys.platform.startswith("linux") else ".exe"))
    res = run_qi(compiler, work, "build", "-o", str(exe), name)
    if res.returncode != 0:
        print(f"  FAIL  {name}: build failed:\n{res.stdout}\n{res.stderr}")
        return False
    run = subprocess.run([str(exe)], cwd=work, capture_output=True, text=True, timeout=60)
    out = run.stdout + run.stderr
    if run.returncode != 1 or needle not in out:
        print(f"  FAIL  {name}: rc={run.returncode} out={out!r} (want rc=1, {needle!r})")
        return False
    print(f"  PASS  {name} (rc=1, {needle.strip()})")
    return True


def run_clean(compiler: Path, work: Path, name: str, source: str, needle: str) -> bool:
    path = work / name
    path.write_text(source, encoding="utf-8", newline="\n")
    exe = work / (name.removesuffix(".dp") + ("" if sys.platform.startswith("linux") else ".exe"))
    res = run_qi(compiler, work, "build", "-o", str(exe), name)
    if res.returncode != 0:
        print(f"  FAIL  {name}: build failed:\n{res.stdout}\n{res.stderr}")
        return False
    run = subprocess.run([str(exe)], cwd=work, capture_output=True, text=True, timeout=60)
    if run.returncode != 0 or run.stdout.strip() != needle:
        print(f"  FAIL  {name}: rc={run.returncode} out={run.stdout!r} (want {needle!r})")
        return False
    print(f"  PASS  {name} ({needle})")
    return True


def check_native(compiler: Path, work: Path, target: str) -> bool:
    exe = work / ("features.exe" if target == "windows" else "features")
    res = run_qi(compiler, work, "build", "--target", target, "-o", str(exe), FEATURES.name)
    if res.returncode != 0:
        print(f"  FAIL  features build ({target}):\n{res.stdout}\n{res.stderr}")
        return False
    data = exe.read_bytes()
    if target == "windows":
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        optional = pe + 24
        if data[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", data, optional)[0] != 0x20B:
            print("  FAIL  features.exe is not PE32+")
            return False
        if struct.unpack_from("<Q", data, optional + 72)[0] != 8 * 1024 * 1024:
            print("  FAIL  features.exe does not reserve an 8 MiB stack")
            return False
        print("  PASS  features.dp native build (PE32+, 8 MiB stack)")
    else:
        if data[:6] != b"\x7fELF\x02\x01":
            print("  FAIL  features is not ELF64")
            return False
        phoff = struct.unpack_from("<Q", data, 32)[0]
        size, count = struct.unpack_from("<HH", data, 54)
        headers = [struct.unpack_from("<I", data, phoff + i * size)[0] for i in range(count)]
        if 1 not in headers or 2 in headers or 3 in headers:
            print(f"  FAIL  features is not a static zero-libc ELF64: {headers}")
            return False
        print("  PASS  features.dp native build (static zero-libc ELF64)")
    host = "linux" if sys.platform.startswith("linux") else "windows"
    if target == host:
        run = subprocess.run([str(exe)], cwd=work, capture_output=True, text=True, timeout=120)
        if run.returncode != 0 or run.stdout.strip() != "M5.2 OK":
            print(f"  FAIL  features run: rc={run.returncode} out={run.stdout!r} err={run.stderr!r}")
            return False
        print("  PASS  features.dopant runtime (for..in, string stdlib, panic typecheck)")
    return True


def main() -> int:
    compiler = dopant_runner.compiler_path()
    failed = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        fixture = work / FEATURES.name
        fixture.write_bytes(FEATURES.read_bytes())
        for target in ("windows", "linux"):
            if not check_native(compiler, work, target):
                failed = True

        if not run_trap(compiler, work, "str_oob.dp", STR_OOB, "RUNTIME ERROR: str index out of bounds"):
            failed = True
        if not run_trap(compiler, work, "str_oob_neg.dp", STR_OOB_NEG, "RUNTIME ERROR: str index out of bounds"):
            failed = True
        if not run_trap(compiler, work, "panic_if.dp", PANIC_IF, "PANIC (panic_if.dp:2): if branch"):
            failed = True
        if not run_trap(compiler, work, "panic_match.dp", PANIC_MATCH, "PANIC (panic_match.dp:4): missing"):
            failed = True
        if not run_trap(compiler, work, "panic_return.dp", PANIC_RETURN, "PANIC (panic_return.dp:3): no value"):
            failed = True
        if not run_trap(compiler, work, "panic_diverging.dp", PANIC_DIVERGING, "PANIC (panic_diverging.dp:2): todo"):
            failed = True
        if not run_clean(compiler, work, "in_contextual.dp", IN_CONTEXTUAL, "5"):
            failed = True

        cases = [
            ("bad_iter.dp", BAD_ITER, ["E0310", "E0310"]),
            ("bad_str_method.dp", BAD_STR_METHOD, ["E0311", "E0311", "E0311", "E0311"]),
            ("bad_str_assign.dp", BAD_STR_ASSIGN, ["E0317", "E0317"]),
            ("bad_panic.dp", BAD_PANIC, ["E0312", "E0312", "E0311"]),
            ("bad_short_circuit.dp", BAD_SHORT_CIRCUIT, ["E0205", "E0205"]),
            ("bad_range.dp", BAD_RANGE, ["E0310", "E0304"]),
        ]
        for name, source, expected in cases:
            if not check_codes(compiler, work, name, source, expected):
                failed = True

    if failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
