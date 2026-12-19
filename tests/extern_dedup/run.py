#!/usr/bin/env python3
"""Cross-package extern declarations: identical ABI may coexist; conflicts fail."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
COMPILER=Path(os.environ.get("DOPANT_TEST_COMPILER",ROOT/"build"/("dopant.exe" if os.name=="nt" else "dopant")))

def run(*args):
    return subprocess.run([str(COMPILER),*map(str,args)],cwd=ROOT,capture_output=True,text=True,timeout=35)

def main():
    with tempfile.TemporaryDirectory(prefix="qi-extern-dedup-") as folder:
        output=Path(folder)/"ok.exe"
        positive=run("build","--target","windows","-o",output,HERE/"ok.dp")
        assert positive.returncode==0 and output.is_file(),positive.stdout+positive.stderr
        if os.name=="nt":
            native=subprocess.run([str(output)],cwd=ROOT,capture_output=True,timeout=10)
            assert native.returncode==0 and b"EXTERN_DEDUP_OK" in native.stdout,(native.stdout,native.stderr)
        for name,needle in (
            ("conflict_sig","conflicting extern ABI"),
            ("conflict_dll","conflicting extern ABI"),
            ("duplicate_in_package","duplicate extern function"),
        ):
            bad=run("check","--target","windows",HERE/name)
            assert bad.returncode!=0 and needle in bad.stdout+bad.stderr,(name,bad.stdout,bad.stderr)
    print("PASS extern dedup: cross-package same signature; DLL/signature/in-package negatives",flush=True)

if __name__=="__main__":
    main()
