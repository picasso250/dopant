#!/usr/bin/env python3
"""Same-machine alternating AES-128-GCM Seal benchmark; no Go algorithm source used."""
from pathlib import Path
import os
import json
import random
import statistics
import subprocess

assert os.name == 'nt', 'Windows QueryPerformanceCounter benchmark only'
root=Path(__file__).resolve().parents[2]
base=root/'build'/'aes-gcm-bench'
base.mkdir(exist_ok=True)
qi=root/'build'/'aes_gcm_bench.exe'
go=root/'build'/'aes_gcm_go_bench.exe'
subprocess.run([str(root/'build/dopant.exe'),'build','-o',str(qi),str(root/'experiments/aes_gcm/bench')],cwd=root,check=True,capture_output=True,text=True)
subprocess.run(['go','build','-o',str(go),str(root/'experiments/aes_gcm/go_bench.go')],cwd=root,check=True,capture_output=True,text=True)

def trial(exe, source, reps):
    cp=subprocess.run([str(exe),str(source),str(reps)],capture_output=True,text=True,timeout=90,check=True,cwd=root)
    data=dict(line.split('=',1) for line in cp.stdout.strip().splitlines())
    return int(data['elapsed_ns'])/1e9,data['tag']

def calibrate(exe,source):
    reps=1
    while True:
        elapsed,_=trial(exe,source,reps)
        if elapsed>=.04 or reps>=2_000_000: break
        reps=min(2_000_000,max(reps*2,int(reps*.10/max(elapsed,1e-6))))
    return min(2_000_000,max(1,int(reps*.20/max(elapsed,.00001))))

results={}
for n in [1024,16384,1048576]:
    source=base/f'input_{n}.bin'
    source.write_bytes(random.Random(20261206+n).randbytes(n))
    reps={name:calibrate(exe,source) for name,exe in [('Qi',qi),('Go',go)]}
    samples={'Qi':[],'Go':[]}
    for i in range(7):
        order=[('Qi',qi),('Go',go)] if i%2 else [('Go',go),('Qi',qi)]
        tags=[]
        for name,exe in order:
            seconds,tag=trial(exe,source,reps[name])
            tags.append(tag)
            samples[name].append(seconds)
        assert tags[0]==tags[1],(n,tags)
    medians={name:statistics.median(samples[name]) for name in samples}
    speeds={name:n*reps[name]/medians[name]/1048576 for name in samples}
    relative=speeds['Qi']/speeds['Go']
    print(f'{n:>8d} B: Qi {speeds["Qi"]:8.1f} MiB/s (x{reps["Qi"]}); Go {speeds["Go"]:8.1f} MiB/s (x{reps["Go"]}); Qi/Go {relative:.4f}x',flush=True)
    results[str(n)]={'repetitions':reps,'seconds':samples,'MiB_per_second':speeds,'Qi_to_Go':relative}
(base/'measurements.json').write_text(json.dumps(results,indent=2),encoding='utf8')
print('raw measurements:',base/'measurements.json')
