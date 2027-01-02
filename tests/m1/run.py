#!/usr/bin/env python3
"""M1 & M1.5 verifier, trust-chain regression, and first-class test suite for Qi."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


TESTS = Path(__file__).resolve().parents[1]
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS))
import dopant_runner


MULTI_ERROR_SRC = """type Point {
    x: i64
    y: i64
}

fun add(a: i64, b: i64): i64 {
    if a {
        ret a + b
    }
}

fun broken(p: Point): void {
    let v = p.z
    let n = add("oops", 2)
    let k = missing_var + 1
}
"""

VALID_LIB_SRC = """type Pair {
    first: i64
    second: bool
}

fun negate_if(x: i64, flip: bool): i64 {
    if flip && !false {
        ret -x
    }
    ret x
}

fun sum_list(xs: list[i64]): i64 {
    let total = 0
    let i = 0
    for i < xs.len {
        total = total + xs[i]
        i = i + 1
    }
    ret total
}
"""

BUILD_AND_TEST_SRC = """fun abs_val(x: i64): i64 {
    if x < 0 {
        ret -x
    }
    ret x
}

fun make_nums(): list[i64] {
    let xs: list[i64] = list[i64]{}
    push(xs, 10)
    push(xs, 20)
    push(xs, 12)
    ret xs
}

fun sum_nums(xs: list[i64]): i64 {
    let acc = 0
    let i = 0
    for i < xs.len {
        acc = acc + xs[i]
        i = i + 1
    }
    ret acc
}

fun __dp_test_0(): i64 {
    ret 77
}

test "bool and unary ops" {
    let ok = true
    assert(ok, "ok should be true")
    assert(!false, "!false should be true")
    assert(abs_val(-7) == 7, "abs(-7) == 7")
    assert(abs_val(5) == 5)
    assert(__dp_test_0() == 77, "user __dp_test_0 does not collide")
}

test "list direct indexing and nested lists" {
    let xs: list[i64] = list[i64]{}
    push(xs, 10)
    push(xs, 20)
    assert(xs[0] == 10, "xs[0] == 10")
    assert(xs[1] == 20, "xs[1] == 20")
    xs[1] = 32
    assert(xs[1] == 32, "xs[1] mutated to 32")
    assert(sum_nums(xs) == 42, "10 + 32 == 42")

    let flags: list[bool] = list[bool]{}
    push(flags, true)
    push(flags, false)
    assert(flags.len == 2, "list[bool].len == 2")
    assert(flags[0] && !flags[1], "list[bool] indexing")

    let grid: list[list[i64]] = list[list[i64]]{}
    push(grid, xs)
    assert(grid.len == 1, "nested list len")
    assert(grid[0][1] == 32, "nested list indexing")
}

test "block scope shadowing and cross-type shadowing" {
    let x = 1
    if true {
        let x = 2
        assert(x == 2, "inner x == 2")
    }
    assert(x == 1, "outer x preserved as 1")

    let v = 7
    if true {
        let v = "inner"
        assert(v == "inner", "inner str shadow")
    }
    assert(v == 7, "outer i64 v preserved as 7")
}

test "filter target alpha" {
    assert(1 + 1 == 2, "math works")
}

fun main(): void {
    let xs = make_nums()
    print(str(sum_nums(xs)) + "\\n")
}
"""

OOB_SRC = """fun main(): void {
    let xs: list[i64] = list[i64]{}
    push(xs, 10)
    let bad = xs[1]
    print(str(bad) + "\\n")
}
"""

FAILING_TEST_SRC = """test "should fail cleanly" {
    assert(2 + 2 == 5, "boom: math mismatch")
}
"""

ASSERT_CMP_CASES = [
    (
        "int_eq",
        'test "int" {\n    let a = 2\n    assert(a == 1)\n}\n',
        "2 == 1 is false",
    ),
    (
        "mixed_int",
        'test "mixed" {\n    let b: u8 = u8(65)\n    assert(b == 66)\n}\n',
        "65 == 66 is false",
    ),
    (
        "signed_i32",
        'test "i32" {\n    let x: i32 = i32(-5)\n    assert(x > 0)\n}\n',
        "-5 > 0 is false",
    ),
    (
        "unsigned_u32",
        'test "u32" {\n    let x: u32 = u32(3000000000)\n    assert(x == 1)\n}\n',
        "3000000000 == 1 is false",
    ),
    (
        "bool_eq",
        'test "bool" {\n    let ok = true\n    assert(ok == false)\n}\n',
        "true == false is false",
    ),
    (
        "str_eq",
        'test "str_eq" {\n    let s = "abc"\n    assert(s == "ab")\n}\n',
        '"abc" == "ab" is false',
    ),
    (
        "str_lt",
        'test "str_lt" {\n    assert("b" < "a")\n}\n',
        '"b" < "a" is false',
    ),
    (
        "float_eq",
        'test "f64" {\n    let x: f64 = 1.25\n    assert(x == 1.5)\n}\n',
        "1.25 == 1.5 is false",
    ),
    (
        "float_nan",
        'test "nan" {\n    let nan = f64_from_bits(0x7ff8000000000000)\n    assert(nan == nan)\n}\n',
        "nan == nan is false",
    ),
    (
        "eval_once",
        """type Counter { n: i64 }
fun bump(c: Counter): i64 {
    c.n = c.n + 1
    print("tick:" + str(c.n) + "\\n")
    ret c.n
}
test "once" {
    let c = Counter { n: 0 }
    assert(bump(c) < bump(c))
    assert(c.n == 2)
    assert(bump(c) == bump(c))
}
""",
        "3 == 4 is false",
    ),
    (
        "fallback_struct",
        """type Pair { a: i64, b: i64 }
test "struct" {
    let p = Pair { a: 1, b: 2 }
    let q = Pair { a: 1, b: 3 }
    assert(p == q)
}
""",
        "condition was false",
    ),
]

EARLY_EXIT_TEST_SRC = """test "sneaky exit" {
    exit(0)
}

test "must not be skipped" {
    assert(false, "unreachable if early exit succeeds")
}
"""

TYPE_SAFETY_REGRESS_SRC = """type error {
    x: i64
}

extern "kernel32.dll" fun Sleep(ms: i64): void

fun noop(): void {
}

fun widen(e: error): bool {
    ret e
}

fun bad_checks(): void {
    let a = noop() == noop()
    Sleep(true)
    let s = str(list[i64]{ 123 })
    main()
}

fun main(): void {
}
"""

RECOVERY_SRC = """fun a(): void {
    let x = 1
fun b(): void {
    let y = missing_in_b
}
fun c(): void {
    let z = missing_in_c
}
"""

INCOMPLETE_LET_SRC = """fun f(): void {
    let x =
    if x {
    }
}
"""

CHAR_NEWLINE_SRC = """fun f(): void {
    let c = '
    let y = missing_line_3
}
"""

NUL_DUP_TEST_SRC = """test "a\\0b" {
}
test "a\\0b" {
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
        timeout=30,
    )


def main() -> int:
    compiler = dopant_runner.compiler_path()
    is_linux = sys.platform.startswith("linux")
    cross_target = "windows" if is_linux else "linux"
    cross_magic = b"MZ" if is_linux else b"\x7fELF"

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)

        # 1. Exact multi-error JSON diagnostics (no spurious extras)
        (work / "multi_err.dp").write_text(MULTI_ERROR_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "multi_err.dp")
        if res.returncode == 0:
            print("  FAIL  multi_err.dp unexpectedly passed dopant check")
            return 1
        diags = json.loads(res.stdout)
        codes = [d["code"] for d in diags]
        expected_codes = ["E0301", "E0205", "E0309", "E0311", "E0306"]
        if codes != expected_codes:
            print(f"  FAIL  expected exact diagnostic codes {expected_codes}, got {codes}\n{res.stdout}")
            return 1
        field_diag = next(d for d in diags if d["code"] == "E0309")
        if "x, y" not in field_diag["hint"]:
            print(f"  FAIL  E0309 hint did not list available fields: {field_diag}")
            return 1
        print("  PASS  dopant check --error-format=json collected exact 5 diagnostics with spans & hints")

        # 2. Clean library check (default text returns OK; json returns [])
        (work / "lib.dp").write_text(VALID_LIB_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "lib.dp")
        if res.returncode != 0 or res.stdout.strip() != "OK":
            print(f"  FAIL  valid library text check failed: rc={res.returncode} out={res.stdout!r}")
            return 1
        res = run_qi(compiler, work, "check", "--error-format=json", "lib.dp")
        if res.returncode != 0 or json.loads(res.stdout) != []:
            print(f"  FAIL  valid library json check failed: rc={res.returncode} out={res.stdout!r}")
            return 1
        print("  PASS  dopant check returns OK (text) and [] (json) on main-less library")

        # 2b. Default self-contained text diagnostics: source line, at: slice, def:, and truncation
        res = run_qi(compiler, work, "check", "multi_err.dp")
        if res.returncode == 0:
            print("  FAIL  multi_err.dp unexpectedly passed default text check")
            return 1
        must_contain = [
            "error[E0309] multi_err.dp:13:",
            "13 |     let v = p.z",
            "def: type Point { x: i64, y: i64 } (multi_err.dp:1)",
            "error[E0311] multi_err.dp:14:",
            '14 |     let n = add("oops", 2)',
            'at: "oops"',
            "def: fun add(a: i64, b: i64): i64 (multi_err.dp:6)",
        ]
        for needle in must_contain:
            if needle not in res.stdout:
                print(f"  FAIL  default text diagnostic missing {needle!r}:\n{res.stdout}")
                return 1
        many_lines = ["fun spam(): void {"] + [f"    let v{i} = missing_{i}" for i in range(20)] + ["}", ""]
        (work / "many_err.dp").write_text("\n".join(many_lines), encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "many_err.dp")
        if res.returncode == 0 or "... and 5 more error(s)" not in res.stdout:
            print(f"  FAIL  default text diagnostic did not cap at 15 errors:\n{res.stdout}")
            return 1
        print("  PASS  default text diagnostics include source line, at: slice, def:, and 15-error cap")

        # 3. `dopant test` exercises P0 list indexing, list[bool], nested lists, shadowing, and __dp_test_0
        (work / "app.dp").write_text(BUILD_AND_TEST_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "app.dp")
        if res.returncode != 0 or "4 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  dopant test failed: rc={res.returncode}\n{res.stdout}\n{res.stderr}")
            return 1
        leftovers = list(work.glob(".dopant_test_*"))
        if leftovers:
            print(f"  FAIL  dopant test left temp files behind: {leftovers}")
            return 1
        print("  PASS  dopant test verified list[T] indexing, nested lists, block shadowing, and cleanup")

        # 4. Out-of-bounds list index fails cleanly at runtime
        (work / "oob.dp").write_text(OOB_SRC, encoding="utf-8", newline="\n")
        oob_exe = work / ("oob" if is_linux else "oob.exe")
        res = run_qi(compiler, work, "build", "-o", str(oob_exe), "oob.dp")
        if res.returncode != 0:
            print(f"  FAIL  oob.dp failed to compile: {res.stdout}")
            return 1
        oob_run = subprocess.run([str(oob_exe)], cwd=work, capture_output=True, text=True, timeout=5)
        if oob_run.returncode == 0 or "list index out of bounds" not in oob_run.stdout:
            print(f"  FAIL  oob index did not trap cleanly: rc={oob_run.returncode} out={oob_run.stdout!r}")
            return 1
        print("  PASS  out-of-bounds list indexing trapped cleanly at runtime")

        # 5. `dopant test --filter` match & zero-match failure
        res = run_qi(compiler, work, "test", "--filter", "alpha", "app.dp")
        if res.returncode != 0 or "1 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  dopant test --filter alpha failed: rc={res.returncode}\n{res.stdout}")
            return 1
        res = run_qi(compiler, work, "test", "--filter", "no-such-test", "app.dp")
        if res.returncode == 0:
            print(f"  FAIL  dopant test --filter zero-match falsely succeeded: {res.stdout}")
            return 1
        print("  PASS  dopant test --filter passed on match and failed on zero-match")

        # 6. Early exit(0) inside a test must NOT produce a false green pass
        (work / "early_exit.dp").write_text(EARLY_EXIT_TEST_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "early_exit.dp")
        if res.returncode == 0 or "exited early" not in res.stdout:
            print(f"  FAIL  early exit(0) in test was not caught: rc={res.returncode}\n{res.stdout}")
            return 1
        if list(work.glob(".dopant_test_*")):
            print("  FAIL  early_exit test left temp files behind")
            return 1
        print("  PASS  dopant test caught early exit(0) false-green escape")

        # 7. Failing assert exits non-zero and prints source location + message + comparison values
        (work / "fail_test.dp").write_text(FAILING_TEST_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "fail_test.dp")
        if res.returncode == 0 or "ASSERTION FAILED" not in res.stdout or "boom: math mismatch (4 == 5)" not in res.stdout:
            print(f"  FAIL  failing assert did not report cleanly: rc={res.returncode}\n{res.stdout}")
            return 1
        for case_name, case_src, expected in ASSERT_CMP_CASES:
            case_file = work / f"assert_{case_name}.dp"
            case_file.write_text(case_src, encoding="utf-8", newline="\n")
            res = run_qi(compiler, work, "test", case_file.name)
            if res.returncode == 0 or "ASSERTION FAILED" not in res.stdout or expected not in res.stdout:
                print(f"  FAIL  assert_{case_name} missing {expected!r}: rc={res.returncode}\n{res.stdout}")
                return 1
            if case_name == "eval_once" and "tick:5" in res.stdout:
                print(f"  FAIL  assert_eval_once evaluated comparison operands more than once:\n{res.stdout}")
                return 1
        print("  PASS  failing assert reported file:line, message, and compared values (single evaluation)")

        # 8. Cross-target `dopant test` rejected without --emit-only, succeeds with --emit-only
        res = run_qi(compiler, work, "test", "--target", cross_target, "app.dp")
        if res.returncode == 0:
            print("  FAIL  cross-target dopant test without --emit-only should fail")
            return 1
        cross_test_bin = work / "cross_test_bin"
        res = run_qi(compiler, work, "test", "--target", cross_target, "--emit-only", "-o", str(cross_test_bin), "app.dp")
        if res.returncode != 0 or not cross_test_bin.read_bytes().startswith(cross_magic):
            print(f"  FAIL  cross-target dopant test --emit-only failed: rc={res.returncode}\n{res.stdout}")
            return 1
        print(f"  PASS  cross-target dopant test guarded execution and emitted valid {cross_target} binary with --emit-only")

        # 9. `type error`, `void == void`, extern arg type, str() arg type, and direct `main()` call
        (work / "type_safety.dp").write_text(TYPE_SAFETY_REGRESS_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "type_safety.dp")
        if res.returncode == 0:
            print("  FAIL  type_safety.dp unexpectedly passed check")
            return 1
        ts_codes = [d["code"] for d in json.loads(res.stdout)]
        if ts_codes != ["E0305", "E0313", "E0311", "E0304", "E0311"]:
            print(f"  FAIL  type_safety expected [E0305, E0313, E0311, E0304, E0311], got {ts_codes}\n{res.stdout}")
            return 1
        print("  PASS  user 'type error', void==void, extern/str types, and main() calls all caught")

        # 10. Multi-file check inspects main() regardless of input order
        (work / "entry_bad.dp").write_text("fun main(): void {\n    let z = ghost_var\n}\n", encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "lib.dp", "entry_bad.dp")
        if res.returncode == 0 or [d["code"] for d in json.loads(res.stdout)] != ["E0306"]:
            print(f"  FAIL  check lib.dp entry_bad.dp missed main error: rc={res.returncode}\n{res.stdout}")
            return 1
        print("  PASS  dopant check inspects secondary-file main() independent of argument order")

        # 11. Output write failure must fail (no false green on missing parent dir)
        res = run_qi(compiler, work, "build", "-o", "no_such_dir/out.exe", "app.dp")
        if res.returncode == 0:
            print("  FAIL  dopant build -o nonexistent dir falsely returned 0")
            return 1
        good_exe = work / ("good" if is_linux else "good.exe")
        res = run_qi(compiler, work, "build", "--asm", "no_such_dir/out.asm", "-o", str(good_exe), "app.dp")
        if res.returncode == 0:
            print("  FAIL  dopant build --asm nonexistent dir falsely returned 0")
            return 1
        print("  PASS  failed executable / --asm writes exit non-zero")

        # 12. Parser recovery (missing '}' does not swallow next function) & incomplete `let x =`
        (work / "recovery.dp").write_text(RECOVERY_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "recovery.dp")
        rec_diags = json.loads(res.stdout)
        rec_msgs = " ".join(d["message"] for d in rec_diags)
        if "missing_in_b" not in rec_msgs or "missing_in_c" not in rec_msgs:
            print(f"  FAIL  parser recovery swallowed next function errors: {res.stdout}")
            return 1

        (work / "incomplete_let.dp").write_text(INCOMPLETE_LET_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "incomplete_let.dp")
        inc_codes = [d["code"] for d in json.loads(res.stdout)]
        if "E0301" in inc_codes:
            print(f"  FAIL  incomplete 'let x =' caused spurious E0301 on 'if x': {res.stdout}")
            return 1
        print("  PASS  parser recovery preserves following functions and avoids spurious let errors")

        # 13. Char literal newline line-number fidelity + NUL lossless JSON + non-ASCII filename UTF-8 JSON
        (work / "char_nl.dp").write_text(CHAR_NEWLINE_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "char_nl.dp")
        cnl_diags = json.loads(res.stdout)
        undef_diag = next((d for d in cnl_diags if d["code"] == "E0306"), None)
        if undef_diag is None or undef_diag["line"] != 3:
            print(f"  FAIL  char literal newline corrupted line tracking: {res.stdout}")
            return 1

        (work / "nul_dup.dp").write_text(NUL_DUP_TEST_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "nul_dup.dp")
        nul_diags = json.loads(res.stdout)
        if len(nul_diags) != 1 or "a\x00b" not in nul_diags[0]["message"]:
            print(f"  FAIL  NUL byte was not losslessly preserved in JSON diagnostic: {res.stdout}")
            return 1

        non_ascii = work / "utf中.dp"
        non_ascii.write_text("fun f(): void {\n    let x = bad_sym\n}\n", encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "utf中.dp")
        na_diags = json.loads(res.stdout)
        if [d["code"] for d in na_diags] != ["E0306"]:
            print(f"  FAIL  non-ASCII path broke strict UTF-8 JSON diagnostics: {res.stdout}")
            return 1
        # Astral-plane code points use a UTF-16 surrogate pair on Windows;
        # neither the argv parser nor file-opening boundary may corrupt them.
        astral_path = "utf\U0001f680.dp"
        (work / astral_path).write_text("fun f(): void {\n    let x = bad_sym\n}\n", encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", astral_path)
        astral_diags = json.loads(res.stdout)
        if [d["code"] for d in astral_diags] != ["E0306"]:
            print(f"  FAIL  non-BMP UTF-8 path was not preserved: {res.stdout}")
            return 1
        print("  PASS  JSON diagnostics preserve NUL, Unicode paths (BMP/non-BMP), and exact lines")

        # 14. `dopant build` strips test blocks and compiles native app + cross target
        exe_out = work / ("app" if is_linux else "app.exe")
        res = run_qi(compiler, work, "build", "-o", str(exe_out), "app.dp")
        if res.returncode != 0 or not exe_out.is_file():
            print(f"  FAIL  dopant build failed: rc={res.returncode}\n{res.stdout}")
            return 1
        run_app = subprocess.run([str(exe_out)], cwd=work, capture_output=True, text=True, timeout=5)
        if run_app.returncode != 0 or run_app.stdout.strip() != "42":
            print(f"  FAIL  built app output unexpected: rc={run_app.returncode} out={run_app.stdout!r}")
            return 1
        cross_out = work / "app_cross"
        res = run_qi(compiler, work, "build", "--target", cross_target, "-o", str(cross_out), "app.dp")
        if res.returncode != 0 or not cross_out.read_bytes().startswith(cross_magic):
            print(f"  FAIL  dopant build --target {cross_target} failed: rc={res.returncode}\n{res.stdout}")
            return 1
        print(f"  PASS  dopant build stripped tests, ran native app (42), and cross-compiled {cross_target}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
