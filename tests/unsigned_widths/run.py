"""Width-independent integer semantics and packed narrow lists."""
import os
from pathlib import Path
import random
import subprocess
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[2]
QI = Path(os.environ["DOPANT_TEST_COMPILER"])
HERE = Path(__file__).resolve().parent
HOST = "linux" if sys.platform.startswith("linux") else "windows"

def run(*args):
    return subprocess.run([str(QI), *map(str,args)], cwd=ROOT, capture_output=True, timeout=60)

def oracle():
    rng = random.Random(1632)
    lines = ["fun main(): void {"]
    for width in (16,32):
        typ = f"u{width}"
        mask = (1<<width)-1
        lines += [f"    let x{width}: {typ} = 0"]
        for _ in range(100):
            a=rng.randrange(mask+1)
            b=rng.randrange(mask+1)
            for op, expected in [("+",a+b),("-",a-b),("*",a*b),("&",a&b),("|",a|b),("^",a^b),("<<",a<<(b%64)),(">>",a>>(b%64)),("/",a//(b or 1)),("%",a%(b or 1))]:
                rhs = b%64 if op in ("<<",">>") else (b or 1) if op in ("/","%") else b
                lines += [f"    x{width} = {typ}({a})",f"    x{width} {op}= {rhs}",f"    assert(x{width} == {expected&mask})"]
    lines += ['    println("QI_UINT_ORACLE_OK")',"}"]
    return "\n".join(lines)+"\n"

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as tmp:
        tmp=Path(tmp)
        source=tmp/"oracle.dp"
        source.write_text(oracle(),encoding="utf8")
        for src,marker in [(HERE/"main.dp",b"QI_UNSIGNED_OK"),(source,b"QI_UINT_ORACLE_OK")]:
            for target in ("windows","linux"):
                exe=tmp/(src.stem+(".exe" if target=="windows" else "-linux"))
                p=run("build","--target",target,"-o",exe,src)
                assert p.returncode==0,(p.stdout,p.stderr)
                if target==HOST:
                    p=subprocess.run([str(exe)],cwd=ROOT,capture_output=True,timeout=30)
                    assert p.returncode==0 and p.stdout.strip()==marker,(p.returncode,p.stdout,p.stderr)
        bad=tmp/"bad.dp"
        for source in [
            "let x: u16 = 65536",
            "let x: u32 = 4294967296",
            "let x: u16 = -1",
            "let x = 1\n    let y: u32 = x",
            "let x: u32 = 1\n    let y: u16 = x",
            "let x: u16 = 1\n    let y: u8 = x",
            "let x = u16(1.0)",
            "let x = u32(1.0)",
            "let x: u16 = 1\n    x += 1.0",
            "let x: list[u16] = list[u16]{ 65536 }",
            "let x: list[u32] = list[u32]{ 4294967296 }",
            "let x: list[u16] = list[u16]{ 1 }\n    let y: list[u32] = x",
            "let x: list[u16] = list[u16]{ 1 }\n    let y: list[u32] = list[u32]{ 2 }\n    extend(x,y)",
        ]:
            bad.write_text("fun main(): void {\n    "+source+"\n}\n",encoding="utf8")
            p=run("check",bad)
            assert p.returncode==1,(source,p.stdout,p.stderr)
        for expression in ("x /= 0","x %= 0","x <<= 64","x >>= -1"):
            for typ in ("u16","u32"):
                bad.write_text(f"fun main(): void {{\n    let x: {typ} = 1\n    {expression}\n}}\n",encoding="utf8")
                exe=tmp/("bad.exe" if HOST=="windows" else "bad")
                p=run("build","--target",HOST,"-o",exe,bad)
                assert p.returncode==0,(p.stdout,p.stderr)
                p=subprocess.run([str(exe)],capture_output=True,timeout=5)
                assert p.returncode==1,(expression,p)
    print("PASS u16/u32: 2000 Python modular compound oracle checks; structs, packed lists/views, map/enum, generics, callbacks, 13 negative types + 8 traps; PE/ELF")

if __name__=="__main__":
    main()