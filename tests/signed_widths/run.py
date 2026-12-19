"""Signed narrow integers: end-to-end storage, arithmetic, native ABI and diagnostics."""
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")))
HERE = Path(__file__).resolve().parent
HOST = "windows" if os.name == "nt" else "linux"

def run(*args):
    return subprocess.run([str(QI), *map(str, args)], cwd=ROOT, capture_output=True, timeout=60)

def signed32(x):
    return ((x + 2**31) % 2**32) - 2**31

def oracle():
    rng = random.Random(32)
    lines = ["fun main(): void {", "    let x: i32 = 0"]
    for _ in range(100):
        a, b = (rng.randrange(-2**31, 2**31) for _ in range(2))
        divisor = b or 1
        q = abs(a) // abs(divisor) * (-1 if (a < 0) != (divisor < 0) else 1)
        for op, rhs, expected in (
            ("+",b,a+b), ("-",b,a-b), ("*",b,a*b), ("&",b,a&b),
            ("|",b,a|b), ("^",b,a^b), ("<<",b%64,a<<(b%64)),
            (">>",b%64,a>>(b%64)), ("/",divisor,q), ("%",divisor,a-q*divisor)):
            lines += [f"    x = {a}", f"    x {op}= {rhs}", f"    assert(x == {signed32(expected)})"]
    return "\n".join(lines + ['    println("QI_I32_ORACLE_OK")', "}"]) + "\n"

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as tmp:
        tmp = Path(tmp)
        src = tmp/"oracle.dp"
        src.write_text(oracle(),encoding="utf8")
        for source, marker, targets in (
            (HERE/"main.dp", b"QI_I32_OK", ("windows","linux")),
            (src, b"QI_I32_ORACLE_OK", ("windows","linux")),
            (HERE/"native_windows.dp", b"QI_I32_WIN32_OK", ("windows",)),
        ):
            for target in targets:
                exe = tmp/("test.exe" if target == "windows" else "test")
                p=run("build","--target",target,"-o",exe,source)
                assert p.returncode==0,(source,p.stdout,p.stderr)
                if target==HOST:
                    p=subprocess.run([str(exe)],cwd=ROOT,capture_output=True,timeout=30)
                    assert p.returncode==0 and p.stdout.strip()==marker,(source,p.returncode,p.stdout,p.stderr)
        bad=tmp/"bad.dp"
        for body in (
            "let x: i32 = 2147483648",
            "let x: i32 = -2147483649",
            "let x: i32 = 0xffffffff",
            "let x: i64 = 1\n    let y: i32 = x",
            "let x: u32 = 1\n    let y: i32 = x",
            "let x: i32 = -1\n    let y: u32 = x",
            "let x: i32 = -1\n    let y: u16 = x",
            "let x = i32(1.0)",
            "let x: i32 = 1\n    x += 1.0",
            "let x: list[i32] = list[i32]{ -2147483649 }",
            "let x: list[i32] = list[i32]{ 1 }\n    let y: list[u32] = x",
        ):
            bad.write_text("fun main(): void {\n    "+body+"\n}\n",encoding="utf8")
            p=run("check",bad)
            assert p.returncode==1,(body,p.stdout,p.stderr)
        for op in ("x /= 0","x %= 0","x <<= 64","x >>= -1"):
            bad.write_text("fun main(): void {\n    let x: i32 = -1\n    "+op+"\n}\n",encoding="utf8")
            exe=tmp/("trap.exe" if HOST=="windows" else "trap")
            p=run("build","--target",HOST,"-o",exe,bad)
            assert p.returncode==0,(p.stdout,p.stderr)
            p=subprocess.run([str(exe)],capture_output=True,timeout=5)
            assert p.returncode==1,(op,p)
    print("PASS i32: 1000 arithmetic oracle checks, packed storage, native callbacks/returns, 11 rejected types, 4 runtime traps, PE/ELF")

if __name__ == "__main__":
    main()
