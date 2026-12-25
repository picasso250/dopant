#!/usr/bin/env python3
"""Regression tests for runtime allocation arithmetic overflow checks."""

from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path

ROOT = Path(__file__).resolve().parents[2]


LIST_FILL_CANARY_PROOF = """\
fun main(): void {
    let xs = list_fill(2305843009213693953, 0)
    let canary = list_fill(1, 1234567890123456789)
    println("LEN=" + str(xs.len))
    let i = 1
    for i < 16 {
        if xs[i] == 1234567890123456789 {
            xs[i] = 987654321098765432
            println("CANARY_AFTER_OOB_WRITE=" + str(canary[0]))
            ret
        }
        i = i + 1
    }
}
"""

LIST_FILL_OK = """\
fun main(): void {
    let a = list_fill(0, 0)
    assert(a.len == 0)
    let b = list_fill(1, 0)
    assert(b.len == 1 && b[0] == 0)
    let c = list_fill(4, 42)
    assert(c.len == 4 && c[0] == 42 && c[3] == 42)
    let d: list[i32] = list_fill(0, i32(0))
    assert(d.len == 0)
    let e: list[i32] = list_fill(3, i32(0))
    assert(e.len == 3 && e[0] == i32(0) && e[2] == i32(0))
    let f: list[i32] = list_fill(5, i32(7))
    assert(f.len == 5 && f[0] == i32(7) && f[4] == i32(7))
    println("ALLOC_OVERFLOW_SANITY_OK")
}
"""

RUNTIME_OVERFLOW_ASM = """\
trigger_overflow:
    push rbp
    mov rbp, rsp
    sub rsp, 96
    cmp rcx, 0
    je case_reserve_neg
    cmp rcx, 1
    je case_reserve_mul_ovf
    cmp rcx, 2
    je case_extend_ovf
    cmp rcx, 3
    je case_str_cat_add_ovf
    cmp rcx, 4
    je case_str_cat_inc_ovf
    cmp rcx, 5
    je case_str_alloc_inc_ovf
    cmp rcx, 6
    je case_str_alloc_neg
    xor eax, eax
    mov rsp, rbp
    pop rbp
    ret

case_reserve_neg:
    ; arr header at [rbp-24]: data=0, len=0, cap=4
    mov qword [rbp-24], 0
    mov qword [rbp-16], 0
    mov qword [rbp-8], 4
    lea rcx, [rbp-24]
    mov rdx, -1
    mov r8, 8
    call _arr_reserve
    jmp fail_returned

case_reserve_mul_ovf:
    ; arr header at [rbp-24]: data=0, len=0, cap=1<<60; needed=(1<<61)+1, elem_size=8
    mov qword [rbp-24], 0
    mov qword [rbp-16], 0
    mov rax, 1152921504606846976
    mov [rbp-8], rax
    lea rcx, [rbp-24]
    mov rdx, 2305843009213693953
    mov r8, 8
    call _arr_reserve
    jmp fail_returned

case_extend_ovf:
    ; dst at [rbp-24]: len=0x7fffffffffffffff, cap=0x7fffffffffffffff
    ; src at [rbp-48]: len=1
    mov rax, 9223372036854775807
    mov qword [rbp-24], 0
    mov [rbp-16], rax
    mov [rbp-8], rax
    mov qword [rbp-48], 0
    mov qword [rbp-40], 1
    mov qword [rbp-32], 1
    lea rcx, [rbp-24]
    lea rdx, [rbp-48]
    mov r8, 8
    xor r9d, r9d
    call _extend_list
    jmp fail_returned

case_str_cat_add_ovf:
    ; left at [rbp-16]: len=0x7fffffffffffffff; right at [rbp-32]: len=1
    mov rax, 9223372036854775807
    mov qword [rbp-16], 0
    mov [rbp-8], rax
    mov qword [rbp-32], 0
    mov qword [rbp-24], 1
    lea rcx, [rbp-16]
    lea rdx, [rbp-32]
    call _str_cat
    jmp fail_returned

case_str_cat_inc_ovf:
    ; left at [rbp-16]: len=0x7ffffffffffffffe; right at [rbp-32]: len=1 -> sum=0x7fffffffffffffff, +1 overflows
    mov rax, 9223372036854775806
    mov qword [rbp-16], 0
    mov [rbp-8], rax
    mov qword [rbp-32], 0
    mov qword [rbp-24], 1
    lea rcx, [rbp-16]
    lea rdx, [rbp-32]
    call _str_cat
    jmp fail_returned

case_str_alloc_inc_ovf:
    xor ecx, ecx
    mov rdx, 9223372036854775807
    call _str_alloc
    jmp fail_returned

case_str_alloc_neg:
    xor ecx, ecx
    mov rdx, -1
    call _str_alloc
    jmp fail_returned

fail_returned:
    mov eax, 99
    mov rsp, rbp
    pop rbp
    ret
"""


def main() -> int:
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    exe_ext = ".exe" if host == "windows" else ""

    with tempfile.TemporaryDirectory(dir=ROOT / "build", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)

        def build(src: Path, name: str, target: str = host) -> Path:
            ext = ".exe" if target == "windows" else ""
            out = folder / f"{name}{ext}"
            r = subprocess.run(
                [str(compiler), "build", "--target", target, "-o", str(out), str(src)],
                cwd=ROOT,
                capture_output=True,
                timeout=60,
            )
            assert r.returncode == 0, (name, target, r.stdout, r.stderr)
            return out

        # 1. Sanity check normal list_fill + cross-target build for both Windows and Linux.
        ok_src = folder / "ok.dp"
        ok_src.write_text(LIST_FILL_OK, encoding="utf8")
        for target in ("windows", "linux"):
            exe = build(ok_src, f"ok_{target}", target=target)
            if target == host:
                run = subprocess.run([str(exe)], capture_output=True, timeout=10)
                assert run.returncode == 0 and run.stdout.strip() == b"ALLOC_OVERFLOW_SANITY_OK", (
                    run.returncode,
                    run.stdout,
                    run.stderr,
                )

        # 2. Exact canary proof script for i64 zero-fill overflow.
        proof_src = folder / "proof_zero.dp"
        proof_src.write_text(LIST_FILL_CANARY_PROOF, encoding="utf8")
        proof_exe = build(proof_src, "proof_zero")
        run = subprocess.run([str(proof_exe)], capture_output=True, timeout=10)
        assert run.returncode == 1, ("proof_zero", run.returncode, run.stdout, run.stderr)
        assert b"LEN=" not in run.stdout and b"CANARY_AFTER_OOB_WRITE=" not in run.stdout, (
            run.stdout,
            run.stderr,
        )

        # 3. Overflowing list_fill cases for 8-byte (i64) and 4-byte (i32) with zero and non-zero values.
        fill_cases = [
            # (name, type_annotation, count, value_expr)
            ("i64_wrap8_zero", "list[i64]", "2305843009213693953", "0"),
            ("i64_wrap8_one", "list[i64]", "2305843009213693953", "1"),
            ("i64_wrap0_zero", "list[i64]", "2305843009213693952", "0"),
            ("i64_wrap0_one", "list[i64]", "2305843009213693952", "1"),
            ("i64_signbit_zero", "list[i64]", "1152921504606846976", "0"),
            ("i64_signbit_one", "list[i64]", "1152921504606846976", "1"),
            ("i64_neg", "list[i64]", "-1", "0"),
            ("i32_wrap4_zero", "list[i32]", "4611686018427387905", "i32(0)"),
            ("i32_wrap4_one", "list[i32]", "4611686018427387905", "i32(1)"),
            ("i32_wrap0_zero", "list[i32]", "4611686018427387904", "i32(0)"),
            ("i32_wrap0_one", "list[i32]", "4611686018427387904", "i32(1)"),
            ("i32_signbit_zero", "list[i32]", "2305843009213693952", "i32(0)"),
            ("i32_signbit_one", "list[i32]", "2305843009213693952", "i32(1)"),
            ("i32_neg", "list[i32]", "-1", "i32(0)"),
        ]
        for name, ty, count, val in fill_cases:
            src = folder / f"{name}.dp"
            src.write_text(
                f'fun main(): void {{\n    let xs: {ty} = list_fill({count}, {val})\n    println("UNEXPECTED=" + str(xs.len))\n}}\n',
                encoding="utf8",
            )
            exe = build(src, name)
            run = subprocess.run([str(exe)], capture_output=True, timeout=10)
            assert run.returncode == 1 and run.stdout == b"", (
                name,
                run.returncode,
                run.stdout,
                run.stderr,
            )

        # 4. Direct runtime helper overflow traps (_arr_reserve, _extend_list, _str_cat, _str_alloc).
        asm_path = folder / "rt_overflow.asm"
        asm_path.write_text(RUNTIME_OVERFLOW_ASM, encoding="utf8")
        for case_id, label in [
            (0, "_arr_reserve negative needed"),
            (1, "_arr_reserve cap doubling + imul overflow"),
            (2, "_extend_list dst.len + src.len overflow"),
            (3, "_str_cat left.len + right.len overflow"),
            (4, "_str_cat (len + 1) overflow"),
            (5, "_str_alloc (len + 1) overflow"),
            (6, "_str_alloc negative len"),
        ]:
            dp_src = folder / f"rt_case_{case_id}.dp"
            dp_src.write_text(
                'asm "./rt_overflow.asm"\n'
                "fun trigger_overflow(mode: i64): i64\n"
                "fun main(): void {\n"
                '    let _keep_extend = list[i64] { 1, 2 }\n'
                '    extend(_keep_extend, list[i64] { 3 })\n'
                '    let _keep_str = "a" + "b"\n'
                "    let rc = trigger_overflow(" + str(case_id) + ")\n"
                '    println("UNEXPECTED=" + str(rc) + _keep_str)\n'
                "}\n",
                encoding="utf8",
            )
            exe = build(dp_src, f"rt_case_{case_id}")
            run = subprocess.run([str(exe)], capture_output=True, timeout=10)
            assert run.returncode == 1 and run.stdout == b"", (
                label,
                run.returncode,
                run.stdout,
                run.stderr,
            )

    print("PASS alloc_overflow: list_fill (i64/i32 zero & non-zero), _arr_reserve, _extend_list, _str_cat, _str_alloc")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
