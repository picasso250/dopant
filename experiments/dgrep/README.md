# `dgrep` — Original AVX2 Fixed-String Log Search in Dopant

A minimal, zero-dependency fixed-string line searcher (`dgrep [-c] [--pure] <pattern> <file>`) written in Dopant with an **original 64-byte/iteration AVX2 companion assembly kernel** ([scan_avx2.asm](scan_avx2.asm)) gated by `requires("avx2")` and a portable pure-Dopant fallback ([main.dp](main.dp)).

Compiles to a standalone **25.5 KB** Windows PE32+ executable or a **21.7 KB** static zero-libc Linux ELF64 executable — with **no LLVM, no GCC, no NASM, no MSVC, and no libc**.

## Honest scope (what this is and is not)

- **Is:** Single-file fixed-string literal search (`-c` count or print matching lines) over memory-mapped files (`MapViewOfFile` on Windows, `mmap` syscall on Linux), verified byte-for-byte against `ripgrep 16.0.0 -F` across 24 edge cases and every benchmark run.
- **Is NOT:** A general-purpose regex engine or a drop-in replacement for `ripgrep` (no regex, no `.gitignore` traversal, no Unicode case folding, no multi-file directory walker).

## Build and reproduce

From the repository root:

```sh
./build/dopant.exe build -o build/dgrep.exe experiments/dgrep
./build/dopant.exe build --target linux -o build/dgrep-linux experiments/dgrep
```

To verify 24 edge cases and run the alternating benchmark against `ripgrep` (expects `rg` on `PATH` or at `build/bench-tools/rg(.exe)`):

```sh
python experiments/dgrep/bench.py
```

## Measured results (AMD Ryzen 5 6600H, Windows x86-64, ripgrep 16.0.0 with runtime AVX2)

Both `dgrep` and `ripgrep -F` are alternated across runs; every run verifies identical exit status and stdout SHA-256 hash. Startup overhead is measured separately on a 35-byte file so steady-state scan speed is transparent:

| Workload | `dgrep --pure` | `dgrep` (AVX2 `.asm`) | `rg 16.0.0 -F --mmap` | `rg 16.0.0 -F` (default) |
| --- | ---: | ---: | ---: | ---: |
| Binary size | 25.5 KB | **25.5 KB** (Linux ELF: 21.7 KB) | 3.89 MB | 3.89 MB |
| Startup baseline (35 B, `-c`) | — | **5.1 ms** | 20.0 ms | 20.3 ms |
| 50 MiB log: print matching lines | 117.3 ms | **21.5 ms** (`5.4×` vs pure, `1.78×` vs `rg`) | 38.4 ms | 38.3 ms |
| 50 MiB log: count (`-c`) | 116.5 ms | **21.5 ms** (`5.4×` vs pure, `1.74×` vs `--mmap`) | 37.4 ms | 37.1 ms |
| 200 MiB log: count (`-c`) total | — | **68.5 ms** (`1.28×` vs `--mmap`) | 87.5 ms | 87.8 ms |
| 200 MiB steady-state (total − startup) | — | **63.5 ms** (`3,152 MiB/s`, `1.06×` vs `--mmap`) | 67.5 ms (`2,961 MiB/s`) | — |

On 50 MiB, ~15 ms of the wall-clock gap comes from lower process startup on a 25.5 KB zero-libc binary; on 200 MiB after subtracting startup, the hand-written 64-byte/iteration AVX2 first+last-byte filter still matches and slightly edges out `ripgrep 16.0.0 -F --mmap` at steady state — assembled directly by Dopant's ~22k-LOC compiler.
