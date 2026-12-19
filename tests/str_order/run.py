from pathlib import Path
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]


def guest_program():
    rng = random.Random(20261207)
    pairs = [(b"",b""),(b"",b"a"),(b"a",b""),(b"a",b"ab"),(b"ab",b"a"),
             (b"Z",b"a"),(b"\x00",b""),(b"a\x00b",b"a\x00c"),
             (b"\x7f",b"\x80"),(b"\xff",b"\x00"),
             ("中".encode(),"文".encode()),("é".encode(),"é".encode())]
    for _ in range(256):
        prefix=rng.randbytes(rng.randrange(65))
        a=prefix+rng.randbytes(rng.randrange(12))
        b=prefix+rng.randbytes(rng.randrange(12))
        pairs.append((a,b))
        pairs.append((b,a))
        if _ % 16 == 0: pairs.append((a,a))
    def literal(b):
        if not b:
            return "str(view(list[u8]{}))"
        return "str(view(list[u8]{ "+", ".join(map(str,b))+" }))"
    lines=['import "std/strings"',
           'fun check(a: str,b: str,want: i64): void {',
           '    let lt = a < b',
           '    let le = a <= b',
           '    let gt = a > b',
           '    let ge = a >= b',
           '    assert(lt == (want < 0) && le == (want <= 0))',
           '    assert(gt == (want > 0) && ge == (want >= 0))',
           '    assert((a == b) == (want == 0) && (a != b) == (want != 0))',
           '    if a < b { assert(want < 0) } else { assert(want >= 0) }',
           '    if a <= b { assert(want <= 0) } else { assert(want > 0) }',
           '    if a > b { assert(want > 0) } else { assert(want <= 0) }',
           '    if a >= b { assert(want >= 0) } else { assert(want < 0) }',
           '    assert(strings.compare(a,b) == want)',
           '}',
           'fun once(s: str,counts: list[i64],i: i64): str { counts[i] += 1',
           '    ret s',
           '}',
           'fun main(): void {',
           '    let counts = list[i64]{ 0, 0 }',
           '    let yes = once("a",counts,0) < once("b",counts,1)',
           '    assert(yes && counts[0] == 1 && counts[1] == 1)',
           '    if once("a",counts,0) <= once("a",counts,1) { assert(counts[0] == 2 && counts[1] == 2) } else { panic("branch") }',
           '    let long = str(view(list_fill(4096,u8(97))))',
           '    check(long+"b",long+"c",-1)',
           '    check(long,long,0)',
           '    check(long,long+"b",-1)']
    for a,b in pairs:
        lines.append(f'    check({literal(a)},{literal(b)},{(a>b)-(a<b)})')
    lines+=['    println("QI_STR_ORDER_OK")','}']
    return chr(10).join(lines)+chr(10)


def main():
    compiler=compiler_path()
    host="windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build",ignore_cleanup_errors=True) as folder:
        folder=Path(folder)
        src=folder/"oracle.dp"
        src.write_text(guest_program(),encoding="utf8")
        for target in ("windows","linux"):
            exe=folder/("oracle.exe" if target=="windows" else "oracle")
            r=subprocess.run([str(compiler),"build","--target",target,"-o",str(exe),str(src)],cwd=ROOT,capture_output=True,timeout=60)
            assert r.returncode==0,(r.stdout,r.stderr)
            if target==host:
                r=subprocess.run([str(exe)],capture_output=True,timeout=30)
                assert r.returncode==0 and r.stdout.strip()==b"QI_STR_ORDER_OK",(r.returncode,r.stdout,r.stderr)
        for expr in ('"a" < 1','1 >= "a"','true < false','list[i64]{ 1 } > list[i64]{ 2 }','"a" <= true','"a" > 1.5'):
            src.write_text('fun main(): void { let x = '+expr+' }',encoding="utf8")
            r=subprocess.run([str(compiler),"check",str(src)],cwd=ROOT,capture_output=True,timeout=30)
            assert r.returncode!=0 and b"E0313" in r.stdout+r.stderr,(expr,r.stdout,r.stderr)
    print("PASS string order: 543 Python byte-order pairs, all six operators, branch and value codegen, once-only operands, long prefixes, mixed-type diagnostics")


if __name__=="__main__":
    main()
