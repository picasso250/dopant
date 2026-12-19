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
            src.write_text('fun main(): void { let xs = [1,2,3]'+chr(10)+'let v = view(xs)'+chr(10)+'xs.len = 1'+chr(10)+expr+chr(10)+'}',encoding="utf8")
            image=folder/("trap.exe" if host=="windows" else "trap")
            qi("build","-o",image,src)
            run=subprocess.run([str(image)],capture_output=True,timeout=10)
            assert run.returncode==1 and message in run.stdout,(expr,run.returncode,run.stdout,run.stderr)
        for expr in ["v[0] = 1","v.len = 1","v.data = xs.data","v.data[0] = 1",
                     "push(v, 1)","let bad = view(42)","let bad = view()",
                     "let old: slice[i64] = v"]:
            src=folder/"bad.dp"
            src.write_text('fun main(): void { let xs = [1,2,3]'+chr(10)+'let v = view(xs)'+chr(10)+expr+chr(10)+'}',encoding="utf8")
            qi("check",src,success=False)
    print("PASS view: owner growth/shrink/regrowth, reslice, iteration, generic, str, raw FFI offsets, GC, traps and no implicit writes")


if __name__=="__main__":
    main()
