"""Cross-check already-independent Qi implementation against Go's public AES-GCM API."""
import random
import subprocess
from pathlib import Path

root=Path(__file__).resolve().parents[2]
qi=root/'build/aes_gcm_oracle.exe'
go=root/'build/aes_gcm_go_oracle.exe'
# Only the public Go AEAD API is used as an oracle, never its source implementation.
subprocess.run([str(root/'build/dopant.exe'), 'build', '-o', str(qi), str(root/'experiments/aes_gcm/oracle')], cwd=root, check=True, capture_output=True, text=True)
subprocess.run(['go', 'build', '-o', str(go), str(root/'experiments/aes_gcm/go_oracle.go')], cwd=root, check=True, capture_output=True, text=True)
rng=random.Random(20261206)
cases=[(a,p) for a in [0,1,15,16,17,33,127] for p in [0,1,15,16,17,31,32,33,127]]
cases += [(rng.randint(0,400),rng.randint(0,2048)) for _ in range(37)]
# Exercise four-lane boundaries, remainder paths, and nontrivial GHASH AAD.
cases += [(a,n) for (a,n) in [
    (0,63),(0,64),(0,65),(0,127),(0,128),(0,129),
    (0,255),(0,256),(0,257),(0,511),(0,512),(0,513),(0,1023),(0,1024),(0,1025),
    (1,63),(15,64),(16,65),(17,127),(63,128),(64,129),(1,127),(1,128),(1,129),
    (65,255),(127,256),(128,257),(129,1025),
    (256,4096),(513,8192),(1025,8193),
]]
for i,(aad_len,pt_len) in enumerate(cases):
    arguments=[rng.randbytes(16).hex(),rng.randbytes(12).hex(),rng.randbytes(aad_len).hex(),rng.randbytes(pt_len).hex()]
    outputs=[]
    for exe,variant in [(qi,[]),(qi,['4']),(qi,['8']),(qi,['reg']),(go,[])]:
        p=subprocess.run([str(exe),*arguments,*variant],capture_output=True,text=True,timeout=30)
        assert p.returncode==0,(i,exe,variant,p.stdout,p.stderr)
        outputs.append(p.stdout.strip())
    assert outputs[0]==outputs[1]==outputs[2]==outputs[3]==outputs[4],(i,aad_len,pt_len,outputs)
    if i%20==0:print(f'cross-checked {i+1}/{len(cases)}',flush=True)
print('AES-128-GCM Qi four/eight/registered-counter/auto vs Go: PASS',len(cases),'independent randomized/boundary cases',flush=True)
