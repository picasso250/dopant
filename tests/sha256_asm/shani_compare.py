#!/usr/bin/env python3
"""Repeatable same-machine SHA-256 race: Go crypto/sha256 vs Qi SHA-NI and Qi scalar."""
from pathlib import Path
import hashlib,os,random,statistics,subprocess,tempfile,time,sys
root=Path(__file__).resolve().parents[2]
here=Path(__file__).resolve().parent
bindir=root/"build"/"shani-bench"
bindir.mkdir(parents=True,exist_ok=True)
ext=".exe" if os.name=="nt" else ""
go=Path(os.environ.get("QI_GO_SHA256_BINARY", str(bindir/("go_sha256"+ext))))
shani=Path(os.environ.get("QI_SHANI_BINARY", str(bindir/("qi_sha256"+ext))))
subprocess.run(["go","build","-o",str(go),str(here/"go_reference.go")],check=True)
subprocess.run([str(root/"build"/("dopant.exe" if os.name=="nt" else "dopant")), "build",
                "--std-root",str(root/"std"),"-o",str(shani),str(here/"shani_cli.dp")],
               check=True,cwd=root,capture_output=True,text=True)
assert go.is_file() and shani.is_file(), (go,shani)
rng=random.Random(20261206)
inputs=[0,1,3,55,56,57,63,64,65,119,120,127,128,129,255,511,512,1024,4095,4096,65535,65536,262143,262144,1048576]
inputs += [rng.randrange(0,30000) for _ in range(40)]
def invoke(name,exe,f,reps):
    start=time.perf_counter_ns()
    cp=subprocess.run([str(exe),str(f),str(reps)],capture_output=True,text=True,timeout=90)
    if cp.returncode!=0: raise RuntimeError((name,cp.returncode,cp.stdout,cp.stderr))
    result=dict(line.split("=",1) for line in cp.stdout.strip().splitlines())
    ms=int(result["elapsed_ms"]) if "elapsed_ms" in result else int(result["elapsed_ns"])/1e6
    return result["sha256"],ms, (time.perf_counter_ns()-start)/1e6
with tempfile.TemporaryDirectory(prefix="qi-shani-oracle-") as tmp:
    path=Path(tmp)/"data.bin"
    for i,n in enumerate(inputs):
        data=rng.randbytes(n)
        path.write_bytes(data)
        sha,_,_=invoke("shani",shani,path,1)
        expect=hashlib.sha256(data).hexdigest()
        if sha!=expect:
            raise AssertionError(f"SHA-NI mismatch on case {i} length {n}: {sha} != {expect}")
    path.write_bytes(b"a"*1_000_000)
    assert invoke("shani",shani,path,1)[0]=="cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
    print(f"ORACLE PASS: SHA-NI Qi {len(inputs)} randomized/boundary vectors, million-a",flush=True)
    sizes={4:10,16:4}
    base=Path(os.environ.get("TEMP","/tmp"))/"qi-go-sha256-compare"
    for mb,n in sizes.items():
        f=base/f"test_{mb}MiB.bin"
        if not f.is_file():
            f=path
            f.write_bytes(rng.randbytes(mb*1024*1024))
        expectation=hashlib.sha256(f.read_bytes()).hexdigest()
        values={"qi-shani":[],"go":[]}
        for trial in range(7):
            order=list(values)
            if trial%2:order.reverse()
            for name in order:
                exe=shani if name=="qi-shani" else go
                digest,ms,wall=invoke(name,exe,f,n)
                assert digest==expectation,(name,mb)
                values[name].append(ms/1000)
        a=statistics.median(values["qi-shani"])
        b=statistics.median(values["go"])
        print(f"BENCH {mb} MiB x{n}: Qi SHA-NI={a:.6f}s ({mb*n/a:.0f}MiB/s); Go crypto/sha256={b:.6f}s ({mb*n/b:.0f}MiB/s); Qi/Go speed={b/a:.3f}x",flush=True)
        print("  sample Qi:",values["qi-shani"],"Go:",values["go"],flush=True)
