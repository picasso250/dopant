#!/usr/bin/env python3
"""Omitted return annotations are exactly void for functions with bodies."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HOST = "windows" if os.name == "nt" else "linux"
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if HOST == "windows" else "dopant")))

def run(*args, error=None):
    p = subprocess.run([str(QI), *map(str, args)], cwd=ROOT, capture_output=True, timeout=40)
    if error:
        assert p.returncode != 0 and error.encode() in p.stdout + p.stderr, p
    else:
        assert p.returncode == 0, p
    return p.stdout.decode("utf8")

def main():
    with tempfile.TemporaryDirectory(prefix="qi-implicit-void-") as td:
        root = Path(td)
        src = root / "main.dp"
        source = """type Box {
    n: i64
}
pub fun tick(b: Box)
    pre b.n >= 0
    post b.n > 0
{
    b.n += 1
}
fun (b: Box) bump() { b.n += 2 }
fun append[T](xs: list[T], v: T) { push(xs, v) }
fun explicit(): void {}
fun fallible(): !void { ret }
fun noop() { ret }
fun main() {
    let b = Box { n: 0 }
    tick(b)
    b.bump()
    let xs: list[i64] = list[i64]{}
    append[i64](xs, 3)
    let f: fun(i64): void = fun(x: i64) { assert(x == 3) }
    f(b.n)
    let c = fun() { assert(xs[0] == 3) }
    c()
    explicit()
    noop()
    fallible() ?? panic("failed")
    println("IMPLICIT_VOID_OK")
}
test "implicit void test runner" {
    noop()
}
"""
        src.write_text(source, encoding="utf8")
        run("check", src)
        assert "pub fun tick(b: Box): void" in run("doc", src)
        run("fmt", src)
        formatted = src.read_text(encoding="utf8")
        assert "fun main() {" in formatted and "fun explicit(): void" in formatted
        run("fmt", "--check", src)
        for target in ("windows", "linux"):
            exe = root / ("main.exe" if target == "windows" else "main")
            run("build", "--target", target, "-o", exe, src)
            assert exe.read_bytes()[:2] == (b"MZ" if target == "windows" else b"\x7fE")
            if target == HOST:
                p = subprocess.run([str(exe)], capture_output=True, timeout=10)
                assert p.returncode == 0 and p.stdout.strip() == b"IMPLICIT_VOID_OK", p
        assert "1 passed, 0 failed" in run("test", src)
        bad = root / "bad.dp"
        for source, err in [
            ("fun f() { ret 1 }\nfun main() {}\n", "E0315"),
            ("fun main() { let f = fun() { ret 1 } }\n", "E0315"),
            ("fun f(): i64 {}\nfun main() {}\n", "E0205"),
            ("fun f(): {}\nfun main() {}\n", "expected type name"),
            ('extern "kernel32.dll" fun Sleep(ms: i64)\nfun main() {}\n', "expected COLON"),
            ("fun main() { let f: fun() = fun() {} }\n", "expected COLON"),
        ]:
            bad.write_text(source, encoding="utf8")
            run("check", bad, error=err)
    print("PASS implicit void: functions, methods, generics, closures, contracts, doc/fmt, native test and PE/ELF; explicit value/effect and ABI annotations remain checked")

if __name__ == "__main__":
    main()
