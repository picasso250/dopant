from pathlib import Path
import subprocess
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent

def main():
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build",ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        def qi(*args, success=True):
            r = subprocess.run([str(compiler), *map(str,args)],cwd=ROOT,capture_output=True,timeout=60)
            assert (r.returncode==0)==success,(args,r.stdout,r.stderr)
            return r
        for target in ("windows","linux"):
            image = folder/("bulk.exe" if target=="windows" else "bulk")
            qi("build","--target",target,"-o",image,HERE/"bulk.dp")
            if target==host:
                r=subprocess.run([str(image)],capture_output=True,timeout=30)
                assert r.returncode==0 and r.stdout.strip()==b"QI_EXTEND_OK",(r.returncode,r.stdout,r.stderr)
        source=folder/"bad.dp"
        for expr in ["extend(view(xs),view(xs))","extend(xs,view(bs))","extend(bs,view(xs))","extend(xs,bs)","extend(xs,42)","extend(xs)",'extend(xs,"x")']:
            source.write_text('fun main(): void {\n let xs = list[i64]{ 1, 2 }\n let bs = bytes("a")\n '+expr+"\n}\n",encoding="utf8")
            r=qi("check",source,success=False)
            assert b"E0312" in r.stdout+r.stderr,(expr,r.stdout,r.stderr)
        source.write_text("fun main(): void {\n let xs = list[i64]{ 1, 2 }\n let v = view(xs)\n xs.len = 1\n extend(xs,v)\n}\n",encoding="utf8")
        image=folder/("trap.exe" if host=="windows" else "trap")
        qi("build","-o",image,source)
        r=subprocess.run([str(image)],capture_output=True,timeout=10)
        assert r.returncode==1 and b"view range out of bounds" in r.stdout,(r.returncode,r.stdout,r.stderr)
    print("PASS extend: bytes/words, offsets, self-alias, growth, generic, GC, once-only evaluation, mismatches and stale views")

if __name__=="__main__":
    main()
