from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent

def main():
    compiler=compiler_path()
    host="windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build",ignore_cleanup_errors=True) as folder:
        folder=Path(folder)
        def qi(*args,success=True):
            r=subprocess.run([str(compiler),*map(str,args)],cwd=ROOT,capture_output=True,timeout=60)
            assert (r.returncode==0)==success,(args,r.stdout,r.stderr)
            return r
        for target in ("windows","linux"):
            exe=folder/("features.exe" if target=="windows" else "features")
            qi("build","--target",target,"-o",exe,HERE/"features.dp")
            if target==host:
                r=subprocess.run([str(exe)],capture_output=True,timeout=30,cwd=folder)
                assert r.returncode==0 and r.stdout.strip()==b"QI_CORE_CLOSURE_OK",(r.returncode,r.stdout,r.stderr)
        src=folder/"bad.dp"
        prefix='fun main(): void {\n let xs = list[i64]{ 1, 2, 3 }\n let bs = bytes("abc")\n let v = view(bs)\n'
        for expr in ['let x = str(xs)','let x = str(bs)','let x = str(view(xs))','let x = str()','let x = pop(v)','let x = pop()','truncate(v,0)','truncate(xs,true)','truncate(xs)']:
            src.write_text(prefix+expr+"\n}\n",encoding="utf8")
            r=qi("check",src,success=False)
            code = b"E0304" if expr in ("let x = str(xs)", "let x = str(bs)", "let x = str(view(xs))") else b"E0312"
            assert code in r.stdout+r.stderr,(expr,r.stdout,r.stderr)
        for expr,msg in [('truncate(bs,1)\n let x = str(v)',b"view range out of bounds"),
                         ('pop(bs)\n let x = str(v)',b"view range out of bounds"),
                         ('truncate(xs,-1)',b"invalid list truncation"),
                         ('truncate(xs,4)',b"invalid list truncation"),
                         ('xs.len = -1',b"list length outside capacity"),
                         ('xs.len = 99999999',b"list length outside capacity"),
                         ('xs.len -= 4',b"list length outside capacity"),
                         ('xs.len += 99999999',b"list length outside capacity")]:
            src.write_text(prefix+expr+"\n}\n",encoding="utf8")
            exe=folder/("trap.exe" if host=="windows" else "trap")
            qi("build","-o",exe,src)
            r=subprocess.run([str(exe)],capture_output=True,timeout=10)
            assert r.returncode==1 and msg in r.stdout,(expr,r.returncode,r.stdout,r.stderr)
    print("PASS core closure: byte strings, pop/truncate generic/GC, checked len assignment, lazy enum error messages, traps and diagnostics")

if __name__=="__main__":
    main()
