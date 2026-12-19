#!/usr/bin/env python3
"""Regression: process arguments belong in std/os, not a magic argv variable."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
EXE=ROOT/"build"/("dopant" if sys.platform.startswith("linux") else "dopant.exe")

def check(*args):
    return subprocess.run([str(EXE),*map(str,args)],cwd=ROOT,
                          capture_output=True,text=True,timeout=30)

def main():
    with tempfile.TemporaryDirectory(prefix="qi-argv-scope-") as d:
        out=Path(d)/("scope.exe" if os.name=="nt" else "scope")
        result=check("build","--target","windows","-o",out,HERE/"main.dp")
        assert result.returncode==0,(result.stdout,result.stderr)
        if os.name=="nt":
            program=subprocess.run([str(out),"hello","second"],
                                   cwd=ROOT,capture_output=True,timeout=10)
            assert program.returncode==0 and b"ARGV_SCOPE_OK" in program.stdout,(program.stdout,program.stderr)
        linux=Path(d)/"scope-linux"
        result=check("build","--target","linux","-o",linux,HERE/"main.dp")
        assert result.returncode==0,(result.stdout,result.stderr)
        for source,code in (
            ("undefined.dp","E0306"),
            ("bad_argcount.dp","E0311"),
        ):
            for target in ("windows","linux"):
                bad=check("check","--target",target,HERE/source)
                assert bad.returncode!=0 and f"error[{code}]" in bad.stdout,(source,target,bad.stdout,bad.stderr)
    print("PASS no magic argv, lexical shadowing, independent os.args snapshots, Windows PE + Linux ELF",flush=True)

if __name__=="__main__":
    main()
