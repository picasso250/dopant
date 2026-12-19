#!/usr/bin/env python3
"""dopant run: argv/stdio/cwd/env/exit/cleanup on the native host."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[2]
HOST = "windows" if os.name == "nt" else "linux"
QI = ROOT/"build"/("dopant.exe" if HOST == "windows" else "dopant")

def put(path, src):
    path.write_text(src, encoding="utf8", newline="\n")
    return path

def call(cwd, *args, **kw):
    return subprocess.run([str(QI), *map(str,args)], cwd=cwd, capture_output=True,
                          timeout=40, **kw)

def main():
    with tempfile.TemporaryDirectory(prefix="dopant run ", ignore_cleanup_errors=True) as d:
        work = Path(d)
        src = put(work/"main file.dp", '''
import "std/os"
fun main(): void {
    let a = os.args()
    for i in 1..a.len {
        print(str(a[i].len) + ":")
        println(a[i])
    }
    let input = os.read_stdin_all() ?? panic("stdin")
    print("stdin:")
    println(str(view(input)))
    println(os.getenv("QI_RUN_TEST") ?? panic("env"))
    println(os.cwd() ?? panic("cwd"))
    eprintln("stderr-ok")
    exit(37)
}
''')
        env = dict(os.environ, QI_RUN_TEST="env-ok")
        args = ["hello world", "", "a\"b", "\\", "space trailing\\", 'two\\\\"q', "中文", "--target", "-o", "--", "x\ny", "x\ty", "x&y|z"]
        expected = b"".join(str(len(x.encode())).encode()+b":"+x.encode()+b"\n" for x in args)
        expected += b"stdin:pipe-input\nenv-ok\n"
        p = call(work, "run", src, "--", *args, input=b"pipe-input", env=env)
        assert p.returncode == 37, (p.returncode,p.stdout,p.stderr)
        assert p.stdout.startswith(expected), (p.stdout, expected)
        assert Path(p.stdout[len(expected):].decode("utf8").strip()) == work, p.stdout
        assert p.stderr == b"stderr-ok\n", p.stderr
        assert not list(work.glob(".dopant_run_*")), list(work.iterdir())
        print("PASS dopant run: exact argv (quotes/backslashes/Unicode/empty/flags), inherited stdin/stdout/stderr/cwd/env, exit 37, cleanup", flush=True)

        # Same argument parser is used by standalone Qi programs.
        exe=work/("direct.exe" if HOST=="windows" else "direct")
        build=call(work,"build","-o",exe,src)
        assert build.returncode == 0, build.stdout
        direct=subprocess.run([str(exe),*args],cwd=work,input=b"pipe-input",env=env,capture_output=True,timeout=10)
        assert (direct.returncode,direct.stdout,direct.stderr)==(p.returncode,p.stdout,p.stderr),direct
        exe.unlink()
        print("PASS direct native executable has identical argv behavior",flush=True)

        # A directory package still shares private definitions and excludes tests.
        src.unlink()
        put(work/"main.dp","fun main(): void { println(str(answer())) }\n")
        put(work/"helper.dp","fun answer(): i64 { ret 42 }\n")
        put(work/"bad_test.dp","not valid Qi\n")
        for inputs in [(".",),("main.dp","helper.dp")]:
            p=call(work,"run",*inputs)
            assert (p.returncode,p.stdout,p.stderr)==(0,b"42\n",b""),p
        # A single entry file can import a sibling file module.
        put(work/"main.dp",'import "helper"\nfun main(): void { println(str(helper.answer())) }\n')
        put(work/"helper.dp","pub fun answer(): i64 { ret 42 }\n")
        p=call(work,"run","main.dp")
        assert (p.returncode,p.stdout,p.stderr)==(0,b"42\n",b""),p
        with ThreadPoolExecutor(max_workers=4) as pool:
            outputs=list(pool.map(lambda _: call(work,"run","main.dp"),range(8)))
        assert all((p.returncode,p.stdout,p.stderr)==(0,b"42\n",b"") for p in outputs),outputs
        assert not list(work.glob(".dopant_run_*"))
        print("PASS directory, explicit source list, file module and concurrent independent runs",flush=True)

        put(work/"bad.dp","fun not_main(): void {}\n")
        p=call(work,"run","bad.dp")
        assert p.returncode!=0 and b"main" in p.stdout,p
        put(work/"bad.dp",'fun main(): void { panic("child panic") }\n')
        p=call(work,"run","bad.dp")
        assert p.returncode==1 and b"child panic" in p.stdout+p.stderr,p
        for args, needle in [
            (("run","--target","linux" if HOST=="windows" else "windows","main.dp"),b"foreign target"),
            (("run","-o","keep.exe","main.dp"),b"output or test options"),
            (("run","bad_test.dp"),b"test source"),
            (("run",),b"usage"),
        ]:
            p=call(work,*args)
            assert p.returncode!=0 and needle in p.stdout+p.stderr,p
        assert not list(work.glob(".dopant_run_*"))
        print("PASS compile errors, panic status, invalid options, foreign target rejection, cleanup",flush=True)

if __name__=="__main__":
    main()
