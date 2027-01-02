# `neon_run` — 109 KB Zero-Dependency Native LLM Inference & Chat CLI in Dopant

A `llama2.c`-inspired, self-contained native inference engine & interactive multi-turn chat CLI built from scratch in **Dopant** to run our **193M Top-1 Sparse MoE** language model (`neon-lm` / MiniMind architecture) with **zero Python, zero PyTorch, zero C compiler, zero LLVM, and zero libc**.

- **Windows PE32+ executable:** **109.0 KB** (`111,616` bytes)
- **Static zero-libc Linux ELF64** (cross-compiled from Windows): **95.0 KB** (`97,322` bytes)
- **Self-contained `.nbin` weight format:** embeds config, full 16,384-vocab BPE tokenizer + merges, and 64-byte-aligned F32 (704 MiB) or Q8_0 (198 MiB) weights mapped zero-copy via `MapViewOfFile` / Linux `mmap`.

---

## Measured Results (AMD Ryzen 5 6600H, `e02b_grpo_v21_160.pth` 193M Top-1 MoE)

Prompt: `"写一个Python函数计算斐波那契数列"` (15 prompt tokens, greedy decoding; interactive multi-turn chat reaches **101–123.6 tok/s**):

| Engine / Mode | Binary / Runtime | Load Time | Decode Speed | Speedup vs Pure | Speedup vs PyTorch CPU | Greedy Match vs PyTorch |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| **`neon_run.exe` Q8_0 + AVX2/FMA (4 threads)** | **109 KB** PE32+ | **7–22 ms** | **117–123.6 tok/s** | **57–60×** | **5.0–5.3×** | **48 / 48 exact** |
| **`neon_run.exe` F32 + AVX2/FMA (4 threads)** | **109 KB** PE32+ | **7.6 ms** | **82.6 tok/s** | **40.1×** | **3.53×** | **48 / 48 exact** |
| **`neon_run.exe` Q8_0 + AVX2/FMA (1 thread)** | **109 KB** PE32+ | **5.5 ms** | **68.6 tok/s** | **33.3×** | **2.93×** | **48 / 48 exact** |
| **PyTorch CPU (FP32, OpenMP multi-thread)** | ~3 GB venv | 2,270 ms | 23.4 tok/s | 11.4× | 1.00× | Reference |
| **`neon_run.exe` `--pure` (portable Dopant)** | **109 KB** PE32+ | **5.7 ms** | **2.06 tok/s** | 1.0× | 0.09× | Exact |

*All greedy outputs verified token-for-token identical across PyTorch FP32, `neon_run` F32, `neon_run` Q8_0 (1/4/6 threads), and `--pure` portable fallback:*

> `斐波那契数列是一个非常著名的数列，它由0和1开始，后面的每一项都是前两项的和。数列的前几项是：0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 5`

---

## Architecture Highlights

1. **Companion AVX2+FMA `.asm` kernels (`kernels_fma.asm`, `requires("fma")`)** assembled directly by Dopant's built-in x86-64 assembler (zero NASM/C):
   - **4-row unrolled `matvec_q8_fma` & `matvec_f32_fma`:** loads 32 input floats into `ymm0..ymm3` once and reuses them across 4 weight rows using `vpmovsxbd`, `vcvtdq2ps`, `vbroadcastss`, and `vfmadd231ps`.
   - **Unrolled 64-dim GQA attention kernels (`dot_f32_64_fma`, `axpy_f32_64_fma`):** zero stack prologue, caller-saved `ymm0..ymm5` only, cutting attention time from `625 ms` to `46 ms` (~13.5×).
   - **Automatic portable fallback:** older CPUs without FMA+AVX2 (or `--pure`) seamlessly fall back to pure Dopant implementations under the same binary.
2. **Lock-free Win32 worker pool (`io_windows.dp`)**:
   - Persistent `CreateThread` workers backed by 128-byte cache-line-separated scalar job slots (`mem_load_i64` / `mem_store_i64` under x86-64 TSO). Workers touch zero GC-managed heap objects.
3. **Pure-Dopant BPE tokenizer & elementary math (`tokenizer.dp`, `math_extra.dp`)**:
   - Exact HuggingFace `tokenizer.json` compatibility (special tokens, CJK/ASCII regex pre-tokenizer, byte-fallback `<0xHH>`, BPE merges) with zero external libraries; 15/15 prompt token IDs match `AutoTokenizer` exactly.
   - Pure-Dopant `exp_f64` (6th-order Horner), `sin_f64`, `cos_f64`, `ln_f64`, `pow_f64` with zero `libm`.

---

## Compiler Improvements Driven by `neon_run`

Building this engine directly motivated minimal, high-leverage upgrades in Dopant's built-in x86-64 assembler and runtime:
- Added `r12`–`r15` general-purpose register support in `src/asm.dp`.
- Added AVX2 + FMA3 floating-point & dequantization encodings (`vmovups`, `vbroadcastss`, `vpmovsxbd`, `vcvtdq2ps`, `vxorps`, `vaddps`, `vmulps`, `vhaddps`, `vfmadd231ps`, `vextractf128`).
- Added `requires("fma")` CPUID feature gate (`CPUID.01H:ECX.FMA[bit 12]` + AVX2 + OSXSAVE/XCR0) in `runtime/cpu_features.asm`, `src/parser.dp`, and `src/codegen.dp`.

---

## Build & Run

```powershell
# 1. Export a Neon-LM checkpoint (.pth) to self-contained Q8_0 / F32 .nbin + PyTorch reference
python experiments/neon_run/export_neon.py

# 2. Build Windows PE32+ (109 KB) and static Linux ELF64 (95 KB)
.\build\dopant.exe build -o build/neon_run/neon_run.exe experiments/neon_run
.\build\dopant.exe build --target linux -o build/neon_run/neon_run-linux experiments/neon_run

# 3. Interactive multi-turn chat CLI (auto-discovers neon-e02b-q8.nbin, 4 threads, top-p sampling)
.\build\neon_run\neon_run.exe

# 4. One-shot greedy generation (exact PyTorch FP32 token match)
.\build\neon_run\neon_run.exe build/neon_run/neon-e02b-q8.nbin "写一个Python函数计算斐波那契数列" --max-tokens 64

# 5. Compare single-thread or portable pure-Dopant fallback
.\build\neon_run\neon_run.exe build/neon_run/neon-e02b-q8.nbin "写一个Python函数计算斐波那契数列" --threads 1
.\build\neon_run\neon_run.exe build/neon_run/neon-e02b-q8.nbin "写一个Python函数计算斐波那契数列" --pure --max-tokens 8
```

## Honest Scope & Limitations

- Targets the MiniMind / LLaMA-style Decoder-only Dense & Top-1 MoE architecture (`RMSNorm`, `q_norm`/`k_norm`, NeoX `RoPE`, `GQA`, `SwiGLU`, tied embeddings); not a general GGUF loader yet.
- Multi-threaded worker pool is implemented on Windows (`io_windows.dp`); Linux builds run single-threaded (`io_linux.dp`, ~68 tok/s).
- Interactive chat uses incremental KV-cache across turns (`/clear`, `/temp`, `/max`, `/help`, `/quit`) with Top-K/Top-P + repetition penalty sampling; Windows interactive consoles use `ReadConsoleW` for native UTF-8 CJK input.
