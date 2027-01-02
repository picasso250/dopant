# `neon_run` — 120 KB Zero-Dependency Native LLM Inference & Chat CLI in Dopant

A `llama2.c`-inspired, self-contained native inference engine & interactive multi-turn chat CLI built from scratch in **Dopant** to run **Qwen3-0.6B** and **Neon-LM (193M Top-1 Sparse MoE)** with **zero Python, zero PyTorch, zero C/C++ compiler, zero LLVM, and zero libc**.

- **Windows PE32+ executable:** **119.5 KB** (`122,368` bytes)
- **Static zero-libc Linux ELF64** (cross-compiled from Windows): **104.7 KB** (`107,173` bytes)
- **Self-contained `.nbin` format:** embeds model config, full BPE tokenizer (supports both 151,936-vocab GPT-2 ByteLevel BPE for Qwen3 and 16,384-vocab ByteFallback BPE for MiniMind), and 64-byte-aligned Q8_0 / F32 weights mapped zero-copy via `MapViewOfFile` / Linux `mmap`.

---

## Benchmark 1: Official `Qwen3-0.6B` (Q8_0) — `neon_run` vs `llama.cpp` CPU

Apples-to-apples comparison on the **exact same `Qwen3-0.6B-Q8_0.gguf` quantized weights** (`export_gguf.py` losslessly expands each 2-byte `f16` block scale to 4-byte `f32`, keeping every `i8` weight byte identical). Measured on AMD Ryzen 5 6600H (6C/12T), prompt `"用Python写一个快速排序函数，并附简短注释。"` (23 tokens, 64 generated tokens, greedy):

| Engine | Binary / Runtime | Model Load | 1-Thread Decode | 4-Thread Decode | 6-Thread Decode | 64-tok Wall Time (4T) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **`neon_run.exe` (Dopant `Q8_0 × Q8_0` AVX2+FMA)** | **119.5 KB** (single exe) | **105.9 ms** | **16.85 tok/s** | **29.96 tok/s** | **30.55 tok/s** | **~2.79 s** |
| **`llama.cpp` b12318 (`ggml-cpu-haswell.dll`, `-ngl 0`)** | ~50+ MB (exe + DLLs) | 872.6 ms | 26.22 tok/s | 56.15 tok/s | 52.35 tok/s | ~3.16 s |
| **Ratio (`neon_run` / `llama.cpp`)** | **400× smaller** | **8.2× faster load** | **64.3%** | **53.4%** | **58.4%** | **1.13× faster wall** |

*Honest breakdown:* `neon_run` hits **53%–64% of `llama.cpp`'s steady-state CPU decode throughput** using a 119 KB standalone binary compiled by a 0.9 MB zero-LLVM compiler, while cold-loading **8.2× faster** (making short 64-token runs finish faster wall-clock). `llama.cpp` remains ~1.8× faster in long steady-state generation and ~6× faster on prompt prefill thanks to batched GEMM prefill and fully vectorized attention/SiLU kernels.

---

## Benchmark 2: `neon-lm` 193M Top-1 Sparse MoE (`e02b_grpo_v21_160.pth`)

Prompt: `"写一个Python函数计算斐波那契数列"` (15 prompt tokens, greedy):

| Engine / Mode | Binary / Runtime | Load Time | Decode Speed | Speedup vs Pure | Speedup vs PyTorch CPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| **`neon_run.exe` `Q8_0 × Q8_0` AVX2+FMA (4 threads)** | **119.5 KB** PE32+ | **5.4 ms** | **189.8 tok/s** | **92.1×** | **8.11×** |
| **`neon_run.exe` `F32 × Q8_0` AVX2+FMA (4 threads)** | 81.0 KB PE32+ | 9.8 ms | 117.2 tok/s | 56.9× | 5.01× |
| **`neon_run.exe` `F32 × F32` AVX2+FMA (4 threads)** | 81.0 KB PE32+ | 7.6 ms | 82.6 tok/s | 40.1× | 3.53× |
| **PyTorch CPU (FP32, OpenMP multi-thread)** | ~3 GB venv | 2,270 ms | 23.4 tok/s | 11.4× | 1.00× |
| **`neon_run.exe` `--pure` (portable Dopant)** | **119.5 KB** PE32+ | **5.7 ms** | **2.06 tok/s** | 1.0× | 0.09× |

*(F32 and `F32 × Q8_0` outputs verified 48/48 tokens identical to PyTorch FP32; `Q8_0 × Q8_0` matches `llama.cpp` activation quantization and produces equivalent high-quality output at 189.8 tok/s.)*

---

## Architecture Highlights

1. **Hand-written AVX2 + FMA3 `.asm` kernels (`kernels_fma.asm`, `requires("fma")`)** assembled directly by Dopant's built-in x86-64 assembler (zero NASM/C):
   - **`matvec_q8_q8_fma`**: `llama.cpp`-style `Q8_0 × Q8_0` 4-row unrolled integer dot product using `vpabsb`, `vpsignb`, `vpmaddubsw`, `vpmaddwd`, `vcvtdq2ps`, and `vfmadd231ps` (clamped activation `[-127, 127]` guarantees zero `i16` overflow even if weights contain `-128`).
   - **`quantize_x_q8_fma`**: vectorized AVX2 dynamic activation quantizer (`vpand`, `vmaxps`, `vextractf128`, `pshufd`, `vcvtps2dq`).
   - **`dot_f32_64_fma` & `axpy_f32_64_fma`**: zero-prologue 64-float unrolled GQA attention kernels (strided to support `head_dim=64`, `128`, etc.).
   - **Automatic portable fallback**: older CPUs without FMA+AVX2 (or `--pure`) fall back seamlessly to pure Dopant implementations in the same binary.
2. **Lock-free Win32 worker pool (`io_windows.dp`)**: persistent `CreateThread` workers with 128-byte cache-line-separated scalar job slots under x86-64 TSO; workers never allocate or touch GC heap objects.
3. **Interactive multi-turn CLI (`main.dp`, `tokenizer.dp`, `io_windows.dp`)**:
   - Incremental KV-cache across turns (`/clear`, `/temp`, `/max`, `/help`, `/quit`), Top-K/Top-P + repetition-penalty sampling, native Windows `ReadConsoleW` UTF-8 CJK input, and UTF-8-aligned streaming output.

---

## Compiler Improvements Driven by `neon_run`

- Added `r12`–`r15` general-purpose register support in `src/asm.dp`.
- Added 16 AVX2/FMA3 vector encodings (`vmovups`, `vbroadcastss`, `vpmovsxbd`, `vpabsb`, `vcvtdq2ps`, `vcvtps2dq`, `vxorps`, `vaddps`, `vmulps`, `vmaxps`, `vhaddps`, `vfmadd231ps`, `vpsignb`, `vpmaddubsw`, `vpmaddwd`, `vextractf128`).
- Added `requires("fma")` CPUID feature gate (`CPUID.01H:ECX.FMA[bit 12]` + AVX2 + OSXSAVE/XCR0) in `runtime/cpu_features.asm`, `src/parser.dp`, and `src/codegen.dp`.

---

## Build & Run

```powershell
# 1a. Convert an official Qwen3-0.6B-Q8_0.gguf losslessly to .nbin
python experiments/neon_run/export_gguf.py build/neon_run/Qwen3-0.6B-Q8_0.gguf build/neon_run/qwen3-0.6b-q8.nbin

# 1b. Or export a local Neon-LM checkpoint (.pth)
python experiments/neon_run/export_neon.py

# 2. Build Windows PE32+ (120 KB) and static zero-libc Linux ELF64 (105 KB)
.\build\dopant.exe build -o build/neon_run/neon_run.exe experiments/neon_run
.\build\dopant.exe build --target linux -o build/neon_run/neon_run-linux experiments/neon_run

# 3. Interactive multi-turn chat CLI (auto-discovers qwen3-0.6b-q8.nbin, falls back to neon-e02b-q8.nbin)
.\build\neon_run\neon_run.exe

# 4. One-shot greedy run on either model
.\build\neon_run\neon_run.exe build/neon_run/qwen3-0.6b-q8.nbin "用Python写一个快速排序函数，并附简短注释。" --max-tokens 128
.\build\neon_run\neon_run.exe build/neon_run/neon-e02b-q8.nbin "写一个Python函数计算斐波那契数列" --max-tokens 64
```
