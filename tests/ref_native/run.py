"""Unsafe address-to-scalar-struct identity; test native storage and diagnostics."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")))

def run(*args):
    return subprocess.run([str(QI), *map(str,args)], cwd=ROOT, capture_output=True, timeout=60)

def main():
    host = "windows" if os.name == "nt" else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as d:
        d = Path(d)
        for target in ("windows", "linux"):
            exe = d / ("ref.exe" if target == "windows" else "ref-linux")
            p = run("build", "--target", target, "-o", exe, HERE / "main.dp")
            assert p.returncode == 0, (p.stdout,p.stderr)
            if target == host:
                p = subprocess.run([str(exe)], capture_output=True, timeout=20)
                assert p.returncode == 0 and p.stdout.strip() == b"QI_REF_OK", (p.returncode,p.stdout,p.stderr)
        if host == "windows":
            exe = d / "monitor.exe"
            p = run("build", "-o", exe, HERE / "windows.dp")
            assert p.returncode == 0, (p.stdout,p.stderr)
            p = subprocess.run([str(exe)], capture_output=True, timeout=20)
            assert p.returncode == 0 and p.stdout.strip() == b"QI_WIN32_REF_OK", (p.returncode,p.stdout,p.stderr)
        bad = d / "bad.dp"
        prefix = "type S { n: i64 }\ntype M { s: str }\ntype N { s: S }\ntype L { v: list[i64] }\ntype E {}\nenum Tag { A B }\n"
        for expr in ("ref(0)", "ref[S]()", "ref[S](0,0)", "ref[S,S](0)",
                     "ref[i64](0)", "ref[list[i64]](0)", "ref[Unknown](0)", "ref[E](0)",
                     "ref[M](0)", "ref[N](0)", "ref[L](0)", "ref[Tag](0)",
                     'ref[S]("address")', "ref[S](i32(0))", "ref[S](false)"):
            bad.write_text(prefix + "fun main(): void { let x = " + expr + " }\n", encoding="utf8")
            p = run("check", "--error-format=json", bad)
            assert p.returncode == 1 and b"E0312" in p.stdout, (expr,p.returncode,p.stdout,p.stderr)
        private = d / "private.dp"
        private.write_text("type Secret { n: i64 }\n",encoding="utf8")
        bad.write_text('import "./private"\nfun main(): void { let x = ref[private.Secret](0) }\n',encoding="utf8")
        p = run("check", "--error-format=json", bad)
        assert p.returncode == 1 and b"E0504" in p.stdout, (p.stdout,p.stderr)
    print("PASS ref: identity, generic specialization, signed fields, foreign stack canary, GC, PE/ELF, diagnostics and native Windows callback")

if __name__ == "__main__":
    main()
