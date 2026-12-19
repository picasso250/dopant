"""Natural managed struct layouts, with independent ctypes C ABI oracle."""
from pathlib import Path
import ctypes
import os
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
COMPILER = Path(os.environ["DOPANT_TEST_COMPILER"])
HERE = Path(__file__).resolve().parent

def run(*args):
    return subprocess.run([str(COMPILER), *map(str,args)], cwd=ROOT,
                          capture_output=True, timeout=60)

def oracle():
    rng = random.Random(818)
    types = {"u8": ctypes.c_uint8, "u16": ctypes.c_uint16, "u32": ctypes.c_uint32, "bool": ctypes.c_bool,
             "f32": ctypes.c_float, "f64": ctypes.c_double, "i64": ctypes.c_int64}
    rows = []
    checks = []
    samples = [[t] for t in types]
    samples += [[rng.choice(list(types)) for _ in range(rng.randint(2, 20))] for _ in range(80)]
    samples += [["u16", "u8", "u8", "u8", "u8", "u16", "i64"]]
    for i, ts in enumerate(samples):
        name = f"Layout{i}"
        fields = [(f"f{j}", types[t]) for j,t in enumerate(ts)]
        cls = type(name, (ctypes.Structure,), {"_fields_": fields})
        rows += [f"type {name} {{", *[f"    f{j}: {t}" for j,t in enumerate(ts)], "}"]
        checks.append(f"    assert(sizeof({name}) == {ctypes.sizeof(cls)} && alignof({name}) == {ctypes.alignment(cls)})")
        for field,_ in fields:
            checks.append(f"    assert(offsetof({name}, {field}) == {getattr(cls,field).offset})")
    rows += ["fun main(): void {", *checks, '    println("QI_LAYOUT_ORACLE_OK")', "}"]
    return "\n".join(rows) + "\n"

def main():
    host = "windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as folder:
        folder = Path(folder)
        generated = folder/"oracle.dp"
        generated.write_text(oracle(),encoding="utf8")
        for source, marker in [(HERE/"main.dp",b"QI_NATURAL_LAYOUT_OK"), (generated,b"QI_LAYOUT_ORACLE_OK")]:
            for target in ("windows","linux"):
                output = folder/(source.stem+(".exe" if target=="windows" else "-linux"))
                p = run("build","--target",target,"-o",output,source)
                assert p.returncode == 0, (p.stdout,p.stderr)
                if target == host:
                    p = subprocess.run([str(output)],cwd=ROOT,capture_output=True,timeout=30)
                    assert p.returncode == 0 and p.stdout.strip()==marker, (p.returncode,p.stdout,p.stderr)
        bad = folder/"bad.dp"
        for query in ["sizeof(Unknown)", "sizeof(list[i64])", "offsetof(i64, x)", "offsetof(S, missing)", "ptr(123)"]:
            bad.write_text("type S { a: u8 }\nfun main(): void { let x = "+query+" }\n",encoding="utf8")
            p = run("check",bad)
            assert p.returncode == 1, (query,p.stdout,p.stderr)
    print("PASS natural struct layout: 88 ctypes ABI shapes, size/align/offset, raw memory, aliases, equality, GC, generics, diagnostics; PE/ELF")

if __name__ == "__main__":
    main()