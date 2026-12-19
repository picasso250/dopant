"""Alternating high-resolution Windows benchmark, QueryPerformanceCounter vs Go time.Now."""
import pathlib,subprocess,statistics,hashlib,os,random
assert os.name=="nt", "QueryPerformanceCounter benchmark is Windows-only"
root=pathlib.Path(__file__).resolve().parents[2]
here=pathlib.Path(__file__).resolve().parent
base=root/"build"/"shani-bench"
base.mkdir(parents=True,exist_ok=True)
qi=base/"qi_sha256_perf.exe"
go=base/"go_sha256.exe"
subprocess.run(["go","build","-o",str(go),str(here/"go_reference.go")],check=True)
subprocess.run([str(root/"build"/"dopant.exe"),"build","--std-root",str(root/"std"),"-o",
                str(qi),str(here/"shani_cli_perf.dp")],check=True,cwd=root,capture_output=True,text=True)

for mb,reps in [(4,128),(16,64)]:
 f=base/f"test_{mb}MiB.bin"
 if not f.is_file(): f.write_bytes(random.Random(20261206+mb).randbytes(mb*1024*1024))
 expected=hashlib.sha256(f.read_bytes()).hexdigest()
 timings={"Qi":[],"Go":[]}
 for i in range(11):
  order=[("Qi",qi),("Go",go)] if i%2 else [("Go",go),("Qi",qi)]
  for name,exe in order:
   p=subprocess.run([str(exe),str(f),str(reps)],check=True,capture_output=True,text=True,timeout=90)
   fields=dict(line.split("=",1) for line in p.stdout.strip().splitlines())
   assert fields["sha256"]==expected,(mb,name,fields["sha256"],expected)
   timings[name].append(int(fields["elapsed_ns"])/1e9)
 a=statistics.median(timings["Qi"]);b=statistics.median(timings["Go"])
 print(f"{mb}MiB x{reps}: Qi guarded SHA-NI {a:.6f}s ({mb*reps/a:.1f} MiB/s); Go stdlib {b:.6f}s ({mb*reps/b:.1f} MiB/s); Qi relative throughput {b/a:.4f}x",flush=True)
 print("Qi times",timings["Qi"],flush=True);print("Go times",timings["Go"],flush=True)
