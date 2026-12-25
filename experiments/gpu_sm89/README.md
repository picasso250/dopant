# Dopant-native SM89 GPU text assembler (experiment)

Pure Dopant reads `vector_add.sass`, encodes native NVIDIA SM89 SASS instructions, builds
an ELF64 CUBIN in memory, then runs the code through the Windows NVIDIA driver.
No PTX, NVCC, LLVM, Python, or external assembler is needed to build/run the Dopant
program. Only an NVIDIA driver and an SM89 GPU (e.g. RTX 4050) are required.

From the repository root:

```sh
./build/dopant.exe check experiments/gpu_sm89
./build/dopant.exe build -o build/gpu_sm89.exe experiments/gpu_sm89
./build/gpu_sm89.exe
```

The executable first checks 10 scalar additions, then assembles `vector_add.sass`
with the pure-Dopant `gpu_asm.dp` parser and checks **every machine-code byte**
against the earlier hand-encoded reference in `vector.dp`. Finally, the GPU
executes vector addition with lengths 1, 31, 32, 127, 128, 129, 1025 and 65537,
verifying every word plus 128 untouched trailing sentinels. Thread blocks have
128 threads. The ELF metadata (including EXIT and CTAID offsets) is inferred
from the encoded instructions rather than hardcoded to particular PCs.

For optional positive and negative regression tests on a Windows SM89 machine:

```sh
python experiments/gpu_sm89/verify.py
```

The text format is an intentionally narrow **SASS-like** subset, not a general
NVIDIA assembler. The source uses `MOV`, `S2R`, `IMAD`, `IMAD.WIDE.U32`,
`ISETP.GE.U32.AND`, `@P0 EXIT`, `ULDC.64`, `LDG.E`, `IADD3`, `STG.E`, and
`EXIT`; addresses have explicit `c[0][0x...]`/`[R*.64]` forms. `S2R` and `LDG.E`
require `@sched(dst_wr_sb=0|1)` annotations. Several instruction encoders are
restricted to the exact operands/modes used by this kernel. Source must declare
SM89, `write_value`, four parameters of fixed names/sizes and 16 registers.
Unsupported opcodes, missing scheduling, wrong ABI declarations and malformed
input terminate with an error. No labels, branches, general register allocator,
automatic scheduling, arbitrary kernel names or other GPU architectures.

Implementation: `gpu_asm.dp` parses source; `vector.dp` and `cubin.dp` emit
native instructions and ELF64; `vector_windows.dp` runs the vectors;
`main_windows.dp` contains the CUDA Driver FFI. Tested on RTX 4050 Laptop with
NVIDIA driver 591.74. Error paths abort instead of managing driver resources.
This is not a production API and is intentionally excluded from the default
GPU-independent test suite.

SM89 instruction encoding and CUDA ELF ABI research referenced
[nvdisasm-re](https://github.com/edmcman/nvdisasm-re) revision
`8caf50c6c57616d6a4f068e2420944af524db149`, with no runtime dependency
on that project. The compiled executable still depends on `nvcuda.dll`.
