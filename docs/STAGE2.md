# Experimental direct source bootstrap

The only native compiler implementation is `src/*.dp` + `runtime/*`.
`bootstrap/seed.py` translates the compiler subset into temporary Python
code and executes the same parser, typechecker, code generator, assembler
and linker. It is not an alternative public Dopant compiler. Imported JSON
and Git fetch code is compiled into native Dopant normally but is not executed
by the Python seed; the bootstrap source tree must have no dependency
manifest. The translator must evolve when the compiler itself starts using
new syntax. The seed supports unit-only enum declarations, qualified unit variants, and matching them (including unit-variant alternatives); payload enums remain outside its supported subset. The seed implements only the subset used by live compiler sources.

- Cold: Python translates and runs current compiler -> Gen 1 native.
- Gen 1 compiles current sources -> Gen 2, must equal Gen 1 byte for byte.
- Verify: Gen 2 compiles current sources -> Gen 3, must equal Gen 2.
- Warm: reuse the last locally built, hash-checked native compiler even
  after source edits. Compile Gen 1 and Gen 2; require byte equality. On
  failure or mismatch, retry cold. Never publish a mismatched generation.

```
python build.py
python verify.py --cold
python test.py --linux-vm
python tests/metrics/test_source_bootstrap.py
python tests/metrics/test_bootstrap.py
```

The isolated test copies only current sources and scripts, clears PATH,
and proves cold native self-hosting without Git, Stage 0, Stage 1 or a bridge.
The normal regression suite exercises the real native compiler, not the
Python seed. No downloaded binaries, compiler or Python packages are needed
for bootstrap. Git history retains the original source snapshots.

Cold Python execution is slower than the original native bridge (roughly
37 seconds in the initial Windows experiment). A warm build uses the last local compiler and two native compilations,
even after editing source. Cold verification and releases bypass it. The native
binary produced in the first experiment was identical to the old chain for
Windows and for the Linux cross-target. Cold native Linux CI is still needed.

Build metrics retain the stage2_gen1/gen2/gen3 labels for tooling. No
frozen stages exist in the new path. The report distinguishes a cold seed
from a native bootstrap. A warm fixed point is not independent source-only
verification; use --cold for that proof.
