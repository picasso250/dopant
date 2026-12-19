#!/usr/bin/env python3
"""Qi-native SHA-NI instruction encoder and guarded SHA-256 correctness tests.
No Go compiler, GNU assembler, objdump, or external crypto package required.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")))

def command(*args: object) -> str:
    p = subprocess.run([str(QI), *map(str, args)], cwd=ROOT,
                       text=True, capture_output=True, timeout=60)
    assert p.returncode == 0, (p.args, p.stdout, p.stderr)
    return p.stdout

def check_result(exe: Path, file: Path) -> str:
    cp = subprocess.run([str(exe), str(file), "1"], cwd=ROOT,
                        text=True, capture_output=True, timeout=30)
    assert cp.returncode == 0, (cp.stdout, cp.stderr)
    return dict(line.split("=", 1) for line in cp.stdout.splitlines())["sha256"]

def main() -> None:
    core = ROOT / "std/crypto/sha256/sha256_shani.asm"
    source = core.read_text(encoding="utf-8")
    assert "sha256rnds2 " in source and "sha256msg1 " in source
    assert "sha256msg2 " in source and "pshufd " in source
    assert all(not line.lstrip().startswith("db ") for line in source.splitlines()), "No opaque opcode bytes"
    command("check", ROOT / "std/crypto/sha256")
    with tempfile.TemporaryDirectory(prefix="qi-shani-native-test-") as td:
        d = Path(td)
        testexe = d / ("encoding" + (".exe" if os.name == "nt" else ""))
        command("build", "-o", testexe, HERE / "encoding.dp")
        data = testexe.read_bytes()
        opcodes = bytes.fromhex(
            "f3 45 0f 6f 5b 20 "
            "f3 44 0f 7f 5c 24 50 "
            "66 45 0f 6f ca "
            "66 41 0f fe c3 "
            "66 41 0f 38 00 c0 "
            "0f 38 cb d1 "
            "0f 38 cc dc "
            "0f 38 cd de "
            "66 0f 70 c0 0e "
            "66 0f 3a 0f ca 08 "
            "66 0f 3a 0e d7 f0 c3"
        )
        assert data.count(opcodes) == 1, "Encoder did not emit the expected x86-64 machine bytes"
        print("PASS SHA-NI native mnemonic -> reference opcode bytes (XMM8-11, SSSE3, SSE4.1, SHA)", flush=True)

        app = d / ("sha256" + (".exe" if os.name == "nt" else ""))
        command("build", "--std-root", ROOT / "std", "-o", app, HERE / "shani_cli.dp")
        file = d / "data.bin"
        rng = random.Random(20261206)
        sizes = [0, 1, 3, 7, 55, 56, 57, 63, 64, 65, 119, 120, 127, 128,
                 129, 255, 511, 512, 1024, 4095, 4096, 65535, 65536, 262144]
        sizes += [rng.randrange(0, 30000) for _ in range(40)]
        for size in sizes:
            payload = rng.randbytes(size)
            file.write_bytes(payload)
            got = check_result(app, file)
            expected = hashlib.sha256(payload).hexdigest()
            assert got == expected, (size, got, expected)
        file.write_bytes(b"a" * 1_000_000)
        assert check_result(app, file) == "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
        print(f"PASS SHA-256 {len(sizes)} randomized/boundary vectors + million-'a' vector", flush=True)

        dispatch = d / ("dispatch" + (".exe" if os.name == "nt" else ""))
        command("build", "-o", dispatch, HERE / "dispatch_smoke.dp")
        p = subprocess.run([str(dispatch)], capture_output=True, text=True, timeout=30)
        assert p.returncode == 0 and "SHA_DISPATCH_PASS" in p.stdout, (p.stdout, p.stderr)
        print("PASS feature-selected SHA-NI with forced pure-Qi fallback", flush=True)

        elf = d / "sha256-linux"
        command("build", "--target", "linux", "--emit-only", "--std-root",
                ROOT / "std", "-o", elf, HERE / "shani_cli.dp")
        assert elf.read_bytes().startswith(b"\x7fELF")
        print("PASS Linux ELF output", flush=True)

        def fails(name: str, asm_text: str, diagnostic: str) -> None:
            asmfile = d / (name + ".asm")
            decl = d / (name + ".dp")
            asmfile.write_text(asm_text, encoding="utf-8")
            decl.write_text(f'asm "./{name}.asm" fun bad(): i64\n', encoding="utf-8")
            p = subprocess.run([str(QI), "check", str(decl)], cwd=ROOT, capture_output=True, text=True, timeout=15)
            assert p.returncode != 0 and diagnostic in p.stdout + p.stderr, (name, p.stdout, p.stderr)

        fails("bad_sha", "bad:\n    sha256rnds2 xmm0, 4\n    ret\n", "invalid SIMD operands")
        fails("bad_imm", "bad:\n    pshufd xmm0, xmm1, 256\n    ret\n", "invalid SIMD immediate operands")
        fails("bad_register", "bad:\n    movdqu xmm16, xmm0\n    ret\n", "invalid SIMD operands")
        print("PASS SHA-NI invalid operand, immediate, register diagnostics", flush=True)
    print("SHA-NI NATIVE TESTS PASSED", flush=True)

if __name__ == "__main__":
    main()
