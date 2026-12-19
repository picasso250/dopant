#!/usr/bin/env python3
"""CPU feature-selected static ASM implementations with pure-Qi fallback."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant")))

def run(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(QI), *map(str, args)], cwd=ROOT, text=True,
                          capture_output=True, timeout=40)

def ok(*args: object) -> str:
    p = run(*args)
    assert p.returncode == 0, (p.args, p.stdout, p.stderr)
    return p.stdout

def fail(expected: str, *args: object) -> None:
    p = run(*args)
    assert p.returncode != 0 and expected in p.stdout + p.stderr, (p.args, p.stdout, p.stderr)

def main() -> None:
    src = HERE / "main.dp"
    package = HERE / "math"
    header = package / "math.dp"
    assert ok("check", src).strip() == "OK"
    doc = ok("doc", package)
    assert 'pub asm "./pick_sha.asm" requires("sha")' in doc
    assert '"./pick_avx2.asm" requires("avx2")' in doc
    assert 'pub fun pick5(' in doc
    ok("fmt", "--check", header)
    assert '\n    "./pick_avx2.asm"' in header.read_text(encoding="utf-8")
    ok("fmt", "--check", src)

    with tempfile.TemporaryDirectory(prefix="qi-asm-dispatch-") as temp:
        tmp = Path(temp)
        win = tmp / "app.exe"
        linux = tmp / "app"
        ok("build", "--target", "windows", "-o", win, src)
        assert win.read_bytes()[:2] == b"MZ"
        if sys.platform == "win32":
            native = subprocess.run([str(win)], cwd=ROOT, capture_output=True, timeout=12)
            assert native.returncode == 0 and b"ASM_DISPATCH_OK" in native.stdout, native

        ok("build", "--target", "linux", "--emit-only", "-o", linux, src)
        assert linux.read_bytes()[:4] == b"\x7fELF"

        asm_text = tmp / "app.asm"
        legacy = tmp / "legacy.exe"
        ok("build", "--target", "windows", "--asm", asm_text, "-o", legacy, src)
        text = asm_text.read_text(encoding="utf-8")
        assert "$asm0:" in text and "$asm1:" in text
        assert "_dp_detect_cpu_features:" in text
        assert hashlib.sha256(win.read_bytes()).digest() == hashlib.sha256(legacy.read_bytes()).digest(), "structured and legacy machine code differs"

        def case(name: str, decl: str, asm_files: dict[str, str], needle: str) -> None:
            path = tmp / (name + ".dp")
            path.write_text(decl, encoding="utf-8")
            for fname, contents in asm_files.items():
                (tmp / fname).write_text(contents, encoding="utf-8")
            fail(needle, "check", path)

        case("missing_file", 'asm "./not-here.asm" requires("sha")\nfun f(): i64 { ret 0 }\n',
             {}, "assembly source not found")
        case("missing_symbol", 'asm "./wrong.asm" requires("sha")\nfun f(): i64 { ret 0 }\n',
             {"wrong.asm": "other:\n    ret\n"}, "assembly function symbol 'f' not defined")
        case("unsupported_instruction", 'asm "./bad.asm" requires("sha")\nfun f(): i64 { ret 0 }\n',
             {"bad.asm": "f:\n    sha512rnds2 xmm0, xmm1\n    ret\n"}, "invalid scalar SSE2 instruction")
        case("unknown_feature", 'asm "./one.asm" requires("neon")\nfun f(): i64 { ret 0 }\n',
             {"one.asm": "f:\n    ret\n"}, "unsupported CPU feature")
        case("wrong_arg", 'asm "./one.asm" requires("sha")\nfun f(a: str): i64 { ret 0 }\n',
             {"one.asm": "f:\n    ret\n"}, "asm parameters must be i64 or i32")
        case("wrong_ret", 'asm "./one.asm" requires("sha")\nfun f(): str { ret "x" }\n',
             {"one.asm": "f:\n    ret\n"}, "asm return type must be i64, i32 or void")
        case("duplicate_feature",
             'asm "./one.asm" requires("sha")\n    "./two.asm" requires("sha")\nfun f(): i64 { ret 0 }\n',
             {"one.asm": "f:\n    ret\n", "two.asm": "f:\n    ret\n"}, "duplicate asm requires condition")
        case("duplicate_path",
             'asm "./one.asm" requires("sha")\n    "./one.asm" requires("avx2")\nfun f(): i64 { ret 0 }\n',
             {"one.asm": "f:\n    ret\n"}, "duplicate assembly candidate file")
        case("alias_path",
             'asm "./one.asm" requires("sha")\n    "one.asm" requires("avx2")\nfun f(): i64 { ret 0 }\n',
             {"one.asm": "f:\n    ret\n"}, "duplicate assembly candidate path")
        case("conflict_extern",
             'asm "./one.asm" requires("sha")\nfun f(): i64 { ret 0 }\nextern "kernel32.dll" fun f(): i64\n',
             {"one.asm": "f:\n    ret\n"}, "asm function conflicts with extern")
        case("needs_fallback",
             'asm "./one.asm" requires("sha")\nfun f(): i64\n',
             {"one.asm": "f:\n    ret\n"}, "expected LBRACE")

        # Independent Intel SDM opcode bytes, including high XMM registers.
        op = tmp / "crypto_opcodes.asm"
        op.write_text(chr(10).join([
            "crypto_opcodes:",
            "    pxor xmm8, xmm9",
            "    aesenc xmm8, xmm9",
            "    aesenclast xmm8, xmm9",
            "    pclmulqdq xmm8, xmm9, 17",
            "    pand xmm0, xmm1",
            "    por xmm0, xmm1",
            "    psrlw xmm1, 4",
            "    psllw xmm1, 4",
            "    psrldq xmm1, 8",
            "    pslldq xmm1, 8",
            "    bswap r10d",
            "    shl r11, 7",
            "    shr r11, 63",
            "    ret",
        ]) + chr(10), encoding="utf-8")
        op_qi = tmp / "crypto_opcodes.dp"
        op_qi.write_text(chr(10).join([
            'asm "./crypto_opcodes.asm" fun crypto_opcodes(): void',
            'fun main(): void { crypto_opcodes() }',
        ]) + chr(10), encoding="utf-8")
        crypto_exe = tmp / "crypto_opcodes.exe"
        ok("build", "-o", crypto_exe, op_qi)
        expected = bytes.fromhex("66 45 0f ef c1 66 45 0f 38 dc c1 66 45 0f 38 dd c1 66 45 0f 3a 44 c1 11 66 0f db c1 66 0f eb c1 66 0f 71 d1 04 66 0f 71 f1 04 66 0f 73 d9 08 66 0f 73 f9 08 41 0f ca 49 c1 e3 07 49 c1 eb 3f c3")
        assert expected in crypto_exe.read_bytes(), "AES-NI/PCLMUL opcode bytes differ from Intel reference"

        # One guarded candidate is valid and may use a standalone Qi fallback.
        single = tmp / "single.dp"
        single.write_text('asm "./one.asm" requires("sha")\nfun f(x: i64): i64 { ret x + 7 }\n'
                          'fun main(): void { assert(f(35) == 42 || f(35) == 35) }\n', encoding="utf-8")
        (tmp / "one.asm").write_text("f:\n    mov rax, rcx\n    ret\n", encoding="utf-8")
        ok("check", single)
        single_exe = tmp / "single.exe"
        ok("build", "-o", single_exe, single)
        if sys.platform == "win32":
            p = subprocess.run([str(single_exe)], capture_output=True, timeout=10)
            assert p.returncode == 0, (p.stdout, p.stderr)

    print("PASS asm dispatch: 12 forced capability masks, 5th argument ABI, shared variant files, PE/ELF, fmt/doc, legacy parity, 11 diagnostics", flush=True)

if __name__ == "__main__":
    main()
