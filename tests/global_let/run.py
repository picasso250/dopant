"""Package-scope immutable compile-time values; no runtime globals."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import json

ROOT = Path(__file__).resolve().parents[2]
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", str(ROOT/"build"/("dopant.exe" if os.name=="nt" else "dopant"))))

def run(*args, ok=0):
    p = subprocess.run([str(QI), *map(str,args)],cwd=ROOT,capture_output=True,timeout=40)
    assert p.returncode == ok, (args,p.returncode,p.stdout,p.stderr)
    return p.stdout

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as tmp:
        d=Path(tmp)
        lib=d/"pkg"
        lib.mkdir()
        (lib/"lib.dp").write_text("""pub let exported = secret + 3
let secret = 7
pub let label = "hi" + "!"
""",encoding="utf8")
        api=run("doc",lib).decode()
        assert "pub let exported: i64" in api and "pub let label: str" in api and "secret" not in api,api
        src=d/"main.dp"
        src.write_text("""import "./pkg"
let cap = 1 << 9
let later = base + pkg.exported
let base = 2
let maximum = 9223372036854775807 + 1
let size = sizeof(Packet)
let offset = offsetof(Packet, y)
let byte: u8 = 255
let wide: i64 = byte
let word = -9 / 2
let rem = -9 % 2
let bits = (~0 ^ 7) & 255
let signed_shift = -8 >> 1
let text = pkg.label + " world"
let yes = true || (1 / 0 == 0)
let no = false && (1 / 0 == 0)
let cmp = "a" < "b"
let ratio: f32 = -1.5
let ratio2 = ratio
let z = -0.0
type Packet {
    x: u8
    y: i64
}
fun get(): i64 { ret cap }
fun shadow(): i64 {
    let cap = 3
    cap += 5
    ret cap
}
fun main(): void {
    assert(get() == 512 && later == 12 && base == 2)
    assert(maximum == -9223372036854775808)
    assert(size == 16 && offset == 8)
    assert(byte == 255 && wide == 255 && word == -4 && rem == -1)
    assert(bits == 248 && signed_shift == -4)
    assert(text == "hi! world" && yes && !no && cmp)
    assert(ratio == ratio2 && ratio == -1.5 && z == 0.0)
    assert(shadow() == 8)
    let var = 1
    var += 2
    assert(var == 3)
    let f = fun(): i64 { ret cap }
    assert(f() == 512)
    println("QI_GLOBAL_LET_OK")
}
test "constant in test" { assert(cap == 512) }
""",encoding="utf8")
        run("fmt",src)
        run("fmt","--check",src)
        run("check",src)
        host="windows" if os.name=="nt" else "linux"
        for target in ("windows","linux"):
            exe=d/("probe.exe" if target=="windows" else "probe")
            run("build","--target",target,"-o",exe,src)
            if target==host:
                p=subprocess.run([str(exe)],capture_output=True,timeout=10)
                assert p.returncode==0 and b"QI_GLOBAL_LET_OK" in p.stdout,(p.returncode,p.stdout,p.stderr)
        run("test",src)
        negative = [
            ("let n = [1]","E0320"),
            ("let n = {}","E0320"),
            ("let n: i64","E0320"),
            ("var n = 1","E0108"),
            ("let n = helper()\nfun helper(): i64 { ret 1 }","E0320"),
            ("let n = 1 / 0","E0320"),
            ("let n = -9223372036854775808 / -1","E0320"),
            ("let n = 1 << 64","E0320"),
            ("let n = 1 << -1","E0320"),
            ("let n = m\nlet m = n","E0320"),
            ("let n = 1\nlet n = 2","E0201"),
            ("let n: u8 = 256","E0320"),
            ("let n = 2.0 + 3.0","E0320"),
            ("let n = 1\nfun n(): i64 { ret 1 }","E0201"),
            ("let n = pkg.secret","E0504"),
            ("let n = 1\nfun bad(): void { n = 2 }","E0318"),
        ]
        for code, expected in negative:
            src.write_text('import "./pkg"\n'+code+'\nfun main(): void {}\n',encoding="utf8")
            result=run("check","--error-format=json",src,ok=1)
            codes=[x["code"] for x in json.loads(result)]
            assert expected in codes,(code,expected,result)
        print(f"PASS global let: PE/ELF, native execution, fmt, tests, package scope, {len(negative)} negative cases")

if __name__=="__main__":
    main()
