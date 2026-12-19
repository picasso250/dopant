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
pub let pub_bytes: view[u8] = view[u8]{ 72, 105 }
let priv_view: view[i64] = view[i64]{ 9, 8 }
""",encoding="utf8")
        api=run("doc",lib).decode()
        assert "pub let exported: i64" in api and "pub let label: str" in api and "secret" not in api,api
        assert "pub let pub_bytes: view[u8]" in api and "priv_view" not in api,api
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
let bytes_tab: view[u8] = view[u8]{ 0, 127, 128, 255 }
let u16_tab: view[u16] = view[u16]{ 0, 32767, 32768, 65535 }
let u32_tab: view[u32] = view[u32]{ 0, 2147483647, 2147483648, 4294967295 }
let i32_tab: view[i32] = view[i32]{ -2147483648, -4, 0, 2147483647 }
let i64_tab: view[i64] = view[i64]{ -9223372036854775808, -1, 0, cap, size, 9223372036854775807 }
let f32_tab: view[f32] = view[f32]{ -1.5, -0.0, 0.0, 2.25 }
let f64_tab: view[f64] = view[f64]{ -1.5, -0.0, 0.0, 3.5 }
let bool_tab: view[bool] = view[bool]{ false, true, false }
let empty_i64: view[i64] = view[i64]{}
let empty_u8: view[u8] = view[u8]{}
let unused_tab: view[i64] = view[i64]{ 101, 202, 303 }
let dead_fn_tab: view[i64] = view[i64]{ 404, 505, 606 }
type Packet {
    x: u8
    y: i64
}
fun get(): i64 { ret cap }
fun get_i64_view(): view[i64] { ret i64_tab }
fun dead_reader(): i64 { ret dead_fn_tab[0] }
fun sum_view(v: view[i64]): i64 {
    let total = 0
    for x in v { total += x }
    ret total
}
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
    assert(bytes_tab.len == 4 && i64(bytes_tab[0]) == 0 && i64(bytes_tab[1]) == 127 && i64(bytes_tab[2]) == 128 && i64(bytes_tab[3]) == 255)
    assert(u16_tab.len == 4 && i64(u16_tab[0]) == 0 && i64(u16_tab[1]) == 32767 && i64(u16_tab[2]) == 32768 && i64(u16_tab[3]) == 65535)
    assert(u32_tab.len == 4 && i64(u32_tab[0]) == 0 && i64(u32_tab[1]) == 2147483647 && i64(u32_tab[2]) == 2147483648 && i64(u32_tab[3]) == 4294967295)
    assert(i32_tab.len == 4 && i64(i32_tab[0]) == -2147483648 && i64(i32_tab[1]) == -4 && i64(i32_tab[2]) == 0 && i64(i32_tab[3]) == 2147483647)
    assert(i64_tab.len == 6 && i64_tab[0] == -9223372036854775808 && i64_tab[1] == -1 && i64_tab[2] == 0 && i64_tab[3] == 512 && i64_tab[4] == 16 && i64_tab[5] == 9223372036854775807)
    assert(f32_tab.len == 4 && f32_tab[0] == -1.5 && f32_tab[1] == 0.0 && f32_tab[2] == 0.0 && f32_tab[3] == 2.25)
    assert(f64_tab.len == 4 && f64_tab[0] == -1.5 && f64_tab[1] == 0.0 && f64_tab[2] == 0.0 && f64_tab[3] == 3.5)
    assert(bool_tab.len == 3 && !bool_tab[0] && bool_tab[1] && !bool_tab[2])
    assert(empty_i64.len == 0 && empty_u8.len == 0)
    assert(pkg.pub_bytes.len == 2 && str(pkg.pub_bytes) == "Hi")
    let sub = i64_tab[1..5]
    assert(sub.len == 4 && sum_view(sub) == 527)
    assert(sum_view(get_i64_view()[2..5]) == 528)
    assert(ptr(bytes_tab.data) != 0 && ptr(u16_tab.data) != 0 && ptr(i64_tab.data) != 0)
    let fv = fun(): i64 { ret i64_tab[3] + i64(pkg.pub_bytes[0]) }
    assert(fv() == 584)
    println("QI_GLOBAL_LET_OK")
}
test "constant in test" {
    assert(cap == 512)
    assert(u16_tab[3] == 65535 && i64_tab[3] == 512 && str(pkg.pub_bytes) == "Hi")
    assert(empty_i64.len == 0)
}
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
        asm_path=d/"probe.asm"
        legacy_exe=d/("legacy.exe" if host=="windows" else "legacy")
        run("build","--target",host,"--legacy-asm","--asm",asm_path,"-o",legacy_exe,src)
        asm_text=asm_path.read_text(encoding="utf8")
        assert "101, 202, 303" not in asm_text,"unused static view should not be emitted"
        assert "404, 505, 606" in asm_text,"dead function table expected in unpruned asm"
        p=subprocess.run([str(legacy_exe)],capture_output=True,timeout=10)
        assert p.returncode==0 and b"QI_GLOBAL_LET_OK" in p.stdout,(p.returncode,p.stdout,p.stderr)
        run("test",src)
        negative = [
            ("let n = list[i64]{ 1 }","E0320"),
            ("let n = map[str, i64]{}","E0320"),
            ("let n = [1]","E0118"),
            ("let n = {}","E0118"),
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
            ("let n: list[i64] = list[i64]{ 1 }","E0320"),
            ("let n: view[str] = view[str]{ \"a\" }","E0320"),
            ("let n: view[i64] = view[i64]{ helper() }\nfun helper(): i64 { ret 1 }","E0320"),
            ("let n: view[u8] = view[u8]{ 256 }","E0320"),
            ("let n: view[u16] = view[u16]{ 65536 }","E0320"),
            ("let n: view[u32] = view[u32]{ 4294967296 }","E0320"),
            ("let n: view[i32] = view[i32]{ 2147483648 }","E0320"),
            ("let n: view[i64] = view[i64]{ 1.5 }","E0320"),
            ("let n: view[f32] = view[f32]{ 1 }","E0320"),
            ("let n: view[bool] = view[bool]{ 1 }","E0320"),
            ("let n: view[i64] = 1","E0320"),
            ("let n: view[i64]","E0320"),
            ("let n: view[i64] = view[i64]{ 1 }\nlet m: view[i64] = n","E0320"),
            ("let n: view[i64] = view[i64]{ n }","E0320"),
            ("let n: view[i64] = view[i64]{ 1 }\nfun bad(): void { n[0] = 2 }","E0317"),
            ("let n: view[i64] = view[i64]{ 1 }\nfun bad(): void { n.len = 0 }","E0317"),
            ("let n: view[i64] = view[i64]{ 1 }\nfun bad(): void { n = view[i64]{} }","E0318"),
            ("let n: view[i64] = pkg.priv_view","E0320"),
            ("let n = pkg.priv_view","E0504"),
            ("var n: view[i64] = view[i64]{ 1 }","E0108"),
        ]
        for code, expected in negative:
            src.write_text('import "./pkg"\n'+code+'\nfun main(): void {}\n',encoding="utf8")
            result=run("check","--error-format=json",src,ok=1)
            codes=[x["code"] for x in json.loads(result)]
            assert expected in codes,(code,expected,result)
        print(f"PASS global let: PE/ELF, legacy asm, native execution, fmt, tests, package scope, static view[T], {len(negative)} negative cases")

if __name__=="__main__":
    main()
