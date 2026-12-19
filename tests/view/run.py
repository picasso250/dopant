from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def main():
    compiler=compiler_path()
    host="windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build", ignore_cleanup_errors=True) as folder:
        folder=Path(folder)
        def qi(*args, success=True):
            result=subprocess.run([str(compiler),*map(str,args)],cwd=ROOT,capture_output=True,timeout=60)
            assert (result.returncode==0)==success,(args,result.stdout,result.stderr)
            return result
        for target in ["windows","linux"]:
            image=folder/("owner.exe" if target=="windows" else "owner")
            qi("build","--target",target,"-o",image,HERE/"owner.dp")
            if target==host:
                run=subprocess.run([str(image)],capture_output=True,timeout=30)
                assert run.returncode==0 and run.stdout.strip()==b"QI_OWNER_VIEW_OK",(run.returncode,run.stdout,run.stderr)
        for expr, message in [
            ("print(str(v[1]))", b"view index out of bounds"),
            ("let x = v[0..2]", b"view range out of bounds"),
            ("let x = ptr(v.data)", b"view range out of bounds"),
            ("for x in v { print(str(x)) }", b"view index out of bounds"),
        ]:
            src=folder/"trap.dp"
            src.write_text('fun main(): void { let xs = list[i64]{ 1, 2, 3 }'+chr(10)+'let v = view(xs)'+chr(10)+'xs.len = 1'+chr(10)+expr+chr(10)+'}',encoding="utf8")
            image=folder/("trap.exe" if host=="windows" else "trap")
            qi("build","-o",image,src)
            run=subprocess.run([str(image)],capture_output=True,timeout=10)
            assert run.returncode==1 and message in run.stdout,(expr,run.returncode,run.stdout,run.stderr)
        for expr in ["v[0] = 1","v.len = 1","v.data = xs.data","v.data[0] = 1",
                     "push(v, 1)","let bad = view(42)","let bad = view()",
                     "let old: slice[i64] = v"]:
            src=folder/"bad.dp"
            src.write_text('fun main(): void { let xs = list[i64]{ 1, 2, 3 }'+chr(10)+'let v = view(xs)'+chr(10)+expr+chr(10)+'}',encoding="utf8")
            qi("check",src,success=False)
        local=folder/"local_view.dp"
        local.write_text('''fun captured(): i64 {
    let t = view[i64]{ 4, 5, 6 }
    let f = fun(): i64 { ret t[1] }
    ret f()
}
fun returned(): view[u8] {
    ret view[u8]{ 72, 105 }
}
fun main(): void {
    let empty = view[i64]{}
    let ints = view[i64]{ 1, 2, 3 }
    let words = view[u16]{ 7, 8 }
    let flags = view[bool]{ true, false }
    let floats = view[f64]{ 1.5, 2.5 }
    assert(empty.len == 0)
    assert(ints.len == 3 && ints[2] == 3)
    assert(words[1] == 8)
    assert(flags[0] && !flags[1])
    assert(floats[0] == 1.5)
    assert(ints[1..3][0] == 2)
    assert(str(returned()) == "Hi")
    assert(captured() == 5)
    let arr = list[i64]{ 9, 8, 7 }
    if arr[0] == 9 {
        assert(true)
    }
    for x in arr[0..2] {
        assert(x == 9 || x == 8)
    }
    let match_flags = list[bool]{ true, false }
    match match_flags[0] {
        true => assert(true)
        false => panic("match head")
    }
    for x in list[i64]{ 1, 2 } {
        assert(x > 0)
    }
    println("QI_LOCAL_VIEW_OK")
}
''',encoding="utf8")
        for target in ["windows","linux"]:
            image=folder/("local_view.exe" if target=="windows" else "local_view")
            qi("build","--target",target,"-o",image,local)
            if target==host:
                run=subprocess.run([str(image)],capture_output=True,timeout=30)
                assert run.returncode==0 and run.stdout.strip()==b"QI_LOCAL_VIEW_OK",(run.returncode,run.stdout,run.stderr)
        for source, code, hint in [
            ("fun main(): void { let n = 1\n let v = view[i64]{ n } }\n", "E0320", "compile-time"),
            ("fun main(): void { let v = view[str]{ \"a\" } }\n", "E0320", "scalar"),
            ("fun main(): void { let x = [] }\n", "E0118", "list[i64]{ 1, 2 }"),
            ("fun main(): void { let x = [1, 2] }\n", "E0118", "list[T]{ ... }"),
            ("fun main(): void { let x = {} }\n", "E0118", "map[str, i64]{ \"a\": 1 }"),
            ("fun main(): void { let x = {\"a\": 1} }\n", "E0118", "map[K, V]{ ... }"),
        ]:
            src=folder/"neg.dp"
            src.write_text(source,encoding="utf8")
            result=qi("check",src,success=False)
            text=(result.stdout+result.stderr).decode("utf8","replace")
            assert code in text and hint in text,(source,code,hint,text)
    print("PASS view: owner growth/shrink/regrowth, reslice, iteration, generic, str, raw FFI offsets, GC, traps, local view[T]{...}, condition heads and old-syntax diagnostics")


if __name__=="__main__":
    main()
