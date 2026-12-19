#!/usr/bin/env python3
"""asm "file" fun: static symbols, ABI, source paths, diagnostics and targets."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")))

def cmd(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(QI), *map(str, args)], cwd=ROOT,
                          text=True, capture_output=True, timeout=40)

def success(*args: object) -> str:
    p = cmd(*args)
    assert p.returncode == 0, (p.args, p.stdout, p.stderr)
    return p.stdout

def failed(needle: str, *args: object) -> None:
    p = cmd(*args)
    assert p.returncode != 0 and needle in p.stdout + p.stderr, (p.args, p.stdout, p.stderr)

def main() -> None:
    src = HERE / "main.dp"
    header = HERE / "math" / "math.dp"
    assert success("check", src).strip() == "OK"
    assert 'pub asm "./arithmetic.asm" fun asm_add(a: i64, b: i64): i64' in success("doc", HERE / "math")
    success("fmt", "--check", header)
    with tempfile.TemporaryDirectory(prefix="qi-asm-functions-") as tmp:
        tmp = Path(tmp)
        win = tmp / "asm-app.exe"
        linux = tmp / "asm-app"
        success("build", "--target", "windows", "-o", win, src)
        assert win.is_file()
        if os.name == "nt":
            out = subprocess.run([str(win)], capture_output=True, timeout=10)
            assert out.returncode == 0 and b"ASM_OK" in out.stdout, out
        success("build", "--target", "linux", "--emit-only", "-o", linux, src)
        assert linux.read_bytes()[:4] == b"\x7fELF"
        # Ordinary source-level assembler output must retain linked ASM.
        asm = tmp / "output.asm"
        success("build", "--asm", asm, "-o", tmp / "with-asm.exe", src)
        asm_text = asm.read_text(encoding="utf-8")
        assert "asm_add:" in asm_text and "asm_twice:" in asm_text

        missing_file = tmp / "missing_file.dp"
        missing_file.write_text('asm "./absent.asm" fun absent(x: i64): i64\n', encoding="utf-8")
        failed("assembly source not found", "check", missing_file)

        missing_symbol = tmp / "missing_symbol.dp"
        (tmp / "wrong.asm").write_text("different:\n    ret\n", encoding="utf-8")
        missing_symbol.write_text('asm "./wrong.asm" fun absent(x: i64): i64\n', encoding="utf-8")
        failed("assembly function symbol 'absent' not defined", "check", missing_symbol)

        unsupported = tmp / "unsupported.dp"
        (tmp / "unsupported.asm").write_text("bad:\n    sha512rnds2 xmm0, xmm1\n    ret\n", encoding="utf-8")
        unsupported.write_text('asm "./unsupported.asm" fun bad(x: i64): i64\n', encoding="utf-8")
        failed("invalid scalar SSE2 instruction", "check", unsupported)

        invalid_abi = tmp / "bad_abi.dp"
        (tmp / "x.asm").write_text("bad:\n    ret\n", encoding="utf-8")
        invalid_abi.write_text('asm "./x.asm" fun bad(x: str): i64\n', encoding="utf-8")
        failed("parameters must be i64", "check", invalid_abi)

        duplicate = tmp / "duplicate.dp"
        (tmp / "dup.asm").write_text("math:\n    ret\n", encoding="utf-8")
        duplicate.write_text('asm "./dup.asm" fun math(x: i64): i64\nasm "./dup.asm" fun math(x: i64): i64\n', encoding="utf-8")
        failed("duplicate extern function", "check", duplicate)
        clash = tmp / "clash"
        for pkg in ("a", "b"):
            directory = clash / pkg
            directory.mkdir(parents=True)
            (directory / "ops.asm").write_text("collide:\n    ret\n", encoding="utf-8")
            (directory / "decl.dp").write_text('pub asm "./ops.asm" fun collide(x: i64): i64\n', encoding="utf-8")
        (clash / "main.dp").write_text('import "./a"\nimport "./b"\nfun main(): void { println(str(a.collide(1))) }\n', encoding="utf-8")
        failed("conflicting extern ABI", "check", clash / "main.dp")
    print("PASS asm fun: imported package, Windows run, Linux ELF, doc/fmt, missing file/symbol, bad instruction/ABI, duplicate", flush=True)

if __name__ == "__main__":
    main()
