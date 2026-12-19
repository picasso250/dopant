#!/usr/bin/env python3
"""Ordinary Qi symbols must never capture machine labels or foreign symbols."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HOST = "windows" if os.name == "nt" else "linux"
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if HOST == "windows" else "dopant")))

def put(p, source):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(source, encoding="utf8", newline="\n")
    return p

def run(*args, error=None):
    p = subprocess.run([str(QI), *map(str,args)], cwd=ROOT, capture_output=True, timeout=40)
    if error:
        assert p.returncode != 0 and error.encode() in p.stdout + p.stderr, p
    else:
        assert p.returncode == 0, p
    return p

def main():
    with tempfile.TemporaryDirectory(prefix="qi-symbols-",ignore_cleanup_errors=True) as td:
        root=Path(td)
        main_src=put(root/"main.dp",'''import "native"
import "other"
fun _rt_print(): i64 { ret 1 }
fun _rt_alloc(): i64 { ret 2 }
fun _start(): i64 { ret 3 }
fun L0(): i64 { ret 4 }
fun rax(): i64 { ret 5 }
fun _str_0(): i64 { ret 6 }
fun same(): i64 { ret 7 }
fun identity[T](x: T): T { ret x }
type A__B { n: i64 }
type A { n: i64 }
fun (a: A__B) C(): i64 { ret a.n }
fun (a: A) B__C(): i64 { ret a.n + 1 }
fun main(): void {
    assert(_rt_print() + _rt_alloc() + _start() + L0() + rax() + _str_0() == 21)
    assert(same() == 7 && native.same() == 42 && other.same() == 9)
    let f = rax
    assert(f() == 5 && ptr(rax) != 0)
    assert(identity[i64](same()) == 7)
    assert(f"{same()}:{other.same()}:{native.same()}:{identity[i64](rax())}" == "7:9:42:5")
    let a = A__B { n: 10 }
    let b = A { n: 20 }
    assert(a.C() == 10 && b.B__C() == 21)
    assert(f"{a.C()}:{b.B__C()}" == "10:21")
    println("SYMBOLS_OK")
}
''')
        put(root/"native.dp",'pub asm "./native.asm" fun same(): i64\n')
        put(root/"native.asm","same:\n    mov eax, 42\n    ret\n")
        put(root/"other.dp","pub fun same(): i64 { ret 9 }\n")
        for target in ("windows","linux"):
            exe=root/("symbols.exe" if target=="windows" else "symbols")
            asm=root/"symbols.asm"
            run("build","--target",target,"-o",exe,main_src)
            code=exe.read_bytes()
            run("build","--target",target,"--asm",asm,"-o",exe,main_src)
            assert code==exe.read_bytes(),target
            text=asm.read_text(encoding="utf8")
            assert "$dp$rax:" in text and "$dp$_start:" in text and "$dp$_rt_print:" in text
            assert "same:" in text and "$dp$same:" in text
            assert "$m$A__B$C:" in text and "$m$A$B__C:" in text
            if target==HOST:
                p=subprocess.run([str(exe)],capture_output=True,timeout=10)
                assert (p.returncode,p.stdout)==(0,b"SYMBOLS_OK\n"),p
        # Same DLL export and Dopant function names, in distinct source modules.
        foreign=put(root/"foreign.dp",'pub extern "kernel32.dll" fun GetCurrentProcessId(): i64\n')
        win=put(root/"win.dp",'''import "foreign"
fun GetCurrentProcessId(): i64 { ret 42 }
fun main(): void {
    assert(GetCurrentProcessId() == 42)
    assert(foreign.GetCurrentProcessId() > 0)
    println("DLL_OK")
}
''')
        exe=root/"dll.exe"
        run("build","--target","windows","-o",exe,win)
        if HOST=="windows":
            p=subprocess.run([str(exe)],capture_output=True,timeout=10)
            assert (p.returncode,p.stdout)==(0,b"DLL_OK\n"),p
        # An unsafe assembly label that collides with an external must fail,
        # regardless of which directive the assembler encounters first.
        bad=put(root/"bad.dp",'asm "./bad.asm" fun probe(): i64\nfun main(): void { println(str(probe())) }\n')
        for asm in ("extern clash\nclash:\n    ret\n", "clash:\n    ret\nextern clash\n"):
            put(root/"bad.asm",asm+"probe:\n    ret\n")
            run("check",bad,error="symbol is both external and defined: clash")
        print("PASS symbol isolation: runtime labels, register names, root/imported/native calls, method delimiters, generic/function values, DLL export; PE/ELF structured parity and fail-closed assembler")
if __name__=="__main__":
    main()
