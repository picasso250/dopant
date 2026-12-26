#!/usr/bin/env python3
"""Check assembler relocations and compact immediate encodings."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
COMPILER = Path(os.environ["DOPANT_TEST_COMPILER"])
SOURCE = ROOT / "tests" / "assembler" / "reloc.dp"


def main() -> int:
    suffix = "" if sys.platform.startswith("linux") else ".exe"
    executable = ROOT / "build" / "tests" / "bin" / f"tests_assembler_reloc.dp{suffix}"
    executable.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            str(COMPILER),
            "-o",
            str(executable),
            str(SOURCE.relative_to(ROOT)),
            "src/asm.dp",
            "src/common.dp",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        print(f"  FAIL  compile:\n{(result.stdout + result.stderr)[-1000:]}")
        return 1
    run = subprocess.run([str(executable)], cwd=ROOT, timeout=5)
    if run.returncode != 0:
        print(f"  FAIL  relocation addends, exit {run.returncode}")
        return 1
    print("  PASS  RIP-relative addends, compact MOV, 16-bit exact encodings (legacy and structured)")
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
        folder = Path(directory)
        host = "linux" if sys.platform.startswith("linux") else "windows"
        for target in ("windows", "linux"):
            path = folder / ("word.exe" if target == "windows" else "word-linux")
            built = subprocess.run([str(COMPILER), "build", "--target", target, "-o", str(path),
                                    str(SOURCE.with_name("word_runtime.dp"))],
                                   cwd=ROOT, capture_output=True, timeout=30)
            assert built.returncode == 0, (built.stdout, built.stderr)
            if target == host:
                ran = subprocess.run([str(path)], cwd=ROOT, capture_output=True, timeout=5)
                assert ran.returncode == 0 and ran.stdout.strip() == b"WORD_RUNTIME_OK", ran
        cases = [
            ("movzx eax, [rcx]", "movzx requires"),
            ("movzx eax, dword [rcx]", "movzx requires"),
            ("movzx ax, dx", "movzx requires"),
            ("movzx eax, word dl", "size qualifier requires"),
            ("mov word [rcx], edx", "mov operand width mismatch"),
            ("mov eax, word [rcx]", "mov operand width mismatch"),
            ("cmp word [rcx], edx", "16-bit ALU operand width mismatch"),
            ("inc word [rcx]", "unsupported 16-bit operands"),
            ("mov word [cx], dx", "memory address requires a 64-bit register"),
        ]
        bad = folder / "bad.dp"
        bad.write_text('asm "./bad.asm" fun bad(a: i64, b: i64): i64\nfun main(): void { println(str(bad(1, 2))) }\n', encoding="utf8")
        for inst, message in cases:
            (folder / "bad.asm").write_text("bad:\n    " + inst + "\n    ret\n", encoding="utf8")
            proc = subprocess.run([str(COMPILER), "build", "--target", host, "-o",
                                   str(folder / ("bad.exe" if host == "windows" else "bad")), str(bad)],
                                  cwd=ROOT, capture_output=True, text=True, timeout=30)
            combined = proc.stdout + proc.stderr
            assert proc.returncode != 0 and message in combined, (inst, proc)
            assert "bad.asm:2:" in combined and inst in combined, (inst, combined)

        # Verify nop and test r/m, imm encodings
        (folder / "test_imm.asm").write_text(
            "check_low3:\n    nop\n    test rcx, 7\n    jnz .hit\n    mov rax, 10\n    ret\n.hit:\n    mov rax, 20\n    ret\n",
            encoding="utf8",
        )
        test_imm_dp = folder / "test_imm.dp"
        test_imm_dp.write_text(
            'asm "./test_imm.asm" fun check_low3(x: i64): i64\n'
            'fun main(): void {\n'
            '    assert(check_low3(0) == 10)\n'
            '    assert(check_low3(16) == 10)\n'
            '    assert(check_low3(17) == 20)\n'
            '    println("TEST_IMM_OK")\n'
            '}\n',
            encoding="utf8",
        )
        test_imm_exe = folder / ("test_imm.exe" if host == "windows" else "test_imm")
        b_imm = subprocess.run([str(COMPILER), "build", "--target", host, "-o", str(test_imm_exe), str(test_imm_dp)],
                               cwd=ROOT, capture_output=True, text=True, timeout=30)
        assert b_imm.returncode == 0, (b_imm.stdout, b_imm.stderr)
        r_imm = subprocess.run([str(test_imm_exe)], cwd=ROOT, capture_output=True, text=True, timeout=5)
        assert r_imm.returncode == 0 and r_imm.stdout.strip() == "TEST_IMM_OK", r_imm
    print("  PASS  native word memory canaries, compare, arithmetic; PE/ELF; 9 file:line diagnostics; nop + test r/m, imm")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
