# Dopant

> **A 22k-LOC self-hosting x86-64 language and compiler where AI writes both high-level code and native assembly — with zero external toolchain.** *(Formerly Qi.)*

Write Dopant for program structure. Drop companion `.asm` files beside `.dp` modules when you want direct control over x86-64 instructions and CPUID dispatch. Build, type-check, test, and ship both as one native executable.

**No LLVM. No GCC. No NASM. No MSVC. No libc.**

Dopant includes its own lexer, parser, type checker, monomorphizer, IR, code generator, x86-64 assembler (with AVX2, SHA-NI, AES-NI, PCLMUL), Windows PE32+ writer, static zero-libc Linux ELF64 writer, formatter, linter, test runner, and doc extractor — in **21,901 lines of Dopant** (`src/`).

> **Scope & status:** Experimental pre-1.0 compiler targeting **x86-64 Linux** (static zero-libc ELF64) and **x86-64 Windows** (PE32+). No macOS or ARM64 backend yet. Self-hosting is continuously verified to a byte-identical fixed point (`Gen 2 == Gen 3`). Cryptography modules are not audited for production.

**Website & docs:** [dopant.pages.dev](https://dopant.pages.dev/) · [Agent Skill (`SKILL.md`)](https://dopant.pages.dev/SKILL.md) · [Standard Library](https://dopant.pages.dev/stdlib.html) · [Releases](https://github.com/picasso250/dopant/releases)

---

## By the numbers

Every metric below is measured on commodity hardware (AMD Ryzen 5 6600H, Go 1.25.6) and reproducible from this repository:

| Metric | Measured result | How to reproduce |
| --- | --- | --- |
| Core compiler (`src/`) | **21,901 LOC** (23 `.dp` files) + 5,305 LOC `runtime/` | `src/` + `runtime/` |
| Standalone compiler binary | **1.0 MB** (`1,060,352` bytes), zero external deps | `python verify.py` |
| Self-hosting compile speed | **~0.55 s** per gen (**~1.7 s** warm 3-gen / **~10.1 s** cold seed → Gen 3 fixed point) | `python verify.py` |
| Hello World binary size | **12.5 KB** static zero-libc Linux ELF64 · **14.5 KB** Windows PE32+ | `dopant build examples/00_hello_world.dp` |
| **`dgrep` vs `ripgrep 16.0.0 -F`** | **21.5 ms** vs **38.4 ms** (**1.78×**) on 50 MiB log (**25.5 KB** binary; **1.06×** steady-state on 200 MiB after subtracting startup) | `python experiments/dgrep/bench.py` |
| SHA-256: pure vs built-in `.asm` | **16.6 MiB/s** pure Dopant → **2,119 MiB/s** (**127×**, matching Go 1.25.6 stdlib) | `python tests/sha256_asm/bench_qpc.py` |
| **`dbrowse` native browser** | **463 KB** Windows GUI `.exe` (`--subsystem gui`, **~0.26 s** build) with pure-Dopant PNG, external CSS & L1 JS engine | `python experiments/dbrowse/smoke.py` |

*(Honest disclosures: `dgrep` is fixed-string single-file literal search only—not a general regex engine—using 100% original AVX2 assembly in `experiments/dgrep/scan_avx2.asm`; ~15 ms of the 50 MiB win is lower startup on a 25.5 KB binary, while 200 MiB net steady-state scan is 63.5 ms vs 67.5 ms. The SHA-NI instruction sequence in `std/crypto/sha256/sha256_shani.asm` is adapted from Go's BSD-licensed core—see [GO_LICENSE.txt](tests/sha256_asm/GO_LICENSE.txt).)*

---

## Quick Start

### Install (Linux x86-64)

~~~sh
curl -fsSL https://dopant.pages.dev/install.sh | sh
export PATH="$HOME/.dopant:$PATH"
dopant doc std
~~~

### Install (Windows x86-64 PowerShell)

~~~powershell
irm https://dopant.pages.dev/install.ps1 | iex
~~~

Or download standalone archives (`dopant-linux-amd64.tar.gz` / `dopant-windows-amd64.zip` + `SHA256SUMS`) from [GitHub Releases](https://github.com/picasso250/dopant/releases). Keep the bundled `std/` directory next to `dopant` / `dopant.exe`.

### Or hand it to a coding agent

~~~text
Set up Dopant from https://github.com/picasso250/dopant and read its SKILL.md.
~~~

### Build and cross-compile

~~~sh
# Type-check with source-pinned diagnostics
dopant check examples/00_hello_world.dp

# Run directly
dopant run examples/00_hello_world.dp

# Build native executable or cross-compile static zero-libc Linux ELF64 from Windows
dopant build -o hello examples/00_hello_world.dp
dopant build --target linux -o hello-linux examples/00_hello_world.dp

# Run unit tests and inspect stdlib docs
dopant test std/crypto/sha256
dopant doc std/net
~~~

---

## Why Dopant: AI can write the assembly, too

Most languages either hide the machine behind an opaque backend or force you out into C/NASM/build scripts the moment you need specific instructions.

In Dopant, native assembly sits directly beside `.dp` modules behind a typed declaration. An agent can write portable Dopant first, lock behavior down with `dopant test`, and then add CPU-specific `.asm` variants without leaving the language or toolchain.

Place a typed boundary in `math/math.dp`:

~~~dopant
pub asm "./arithmetic.asm"
fun asm_add(a: i64, b: i64): i64
~~~

Implement it in `math/arithmetic.asm`:

~~~asm
asm_add:
    mov rax, rcx
    add rax, rdx
    ret
~~~

Call it like any other typed function:

~~~dopant
import "./math"

fun main() {
    assert(math.asm_add(19, 23) == 42)
}
~~~

### Runtime CPUID dispatch with a portable fallback

A single function can declare multiple native implementations gated by CPU capabilities, falling back to ordinary Dopant when unsupported:

~~~dopant
asm "./compress_shani.asm" requires("sha")
    "./compress_avx2.asm" requires("avx2")
fun compress(state: i64, data: i64, count: i64): void {
    compress_pure(state, data, count)
}
~~~

Recognized feature guards: `sha` (SHA + SSSE3 + SSE4.1), `avx2` (AVX2 + OSXSAVE/XCR0), `aes` (AES-NI), `pclmul` (PCLMULQDQ), `aesgcm` (AES-NI + PCLMULQDQ + SSSE3).

### Explicit unsafe boundary

Native `.asm` functions currently support `i64`/`i32` parameters and `i64`/`i32`/`void` return values using Dopant's internal Win64-style x86-64 calling convention on both Windows and Linux. The built-in assembler implements a documented x86-64 subset (not full NASM), and native code is explicitly unsafe: register preservation, pointer validity, and GC pinning remain the caller's responsibility. See [docs/UNSAFE_FFI.md](docs/UNSAFE_FFI.md).

---

## Executable proofs (what has actually been built)

### 1. `dgrep` — 100% original AVX2 fixed-string search (`1.78×` vs `ripgrep 16.0.0 -F` on 50 MiB, 25.5 KB binary)

[experiments/dgrep](experiments/dgrep/README.md) pairs a portable pure-Dopant fixed-string searcher (`117.3 ms` on a 50 MiB server log) with an original 64-byte/iteration AVX2 first+last-byte filter ([scan_avx2.asm](experiments/dgrep/scan_avx2.asm)) gated by `requires("avx2")`, using zero-copy `MapViewOfFile` / Linux `mmap` syscalls. Compiled to a **25.5 KB** Windows PE32+ (or **21.7 KB** static zero-libc Linux ELF64) with zero LLVM/GCC/NASM/libc, it reaches **21.5 ms** (`5.4×` over pure Dopant; `1.78×` vs `ripgrep 16.0.0 -F --mmap` at `38.4 ms`), and **63.5 ms vs 67.5 ms (`1.06×`, 3.15 GiB/s)** on a 200 MiB log after subtracting startup overhead — verified byte-for-byte identical to `rg -F` on 24 edge cases and every benchmark run. *(Scope: fixed-string literal search only, not a regex engine.)*

### 2. Native SHA-NI acceleration — 127× faster than pure fallback, matching Go stdlib

[std/crypto/sha256](std/crypto/sha256/sha256.dp) pairs a portable pure-Dopant SHA-256 implementation (`16.6 MiB/s`) with readable x86-64 SHA-NI assembly (`sha256rnds2`, `sha256msg1/2`, `pshufb`, `XMM8–11`) in [sha256_shani.asm](std/crypto/sha256/sha256_shani.asm), guarded by `requires("sha")`. Both paths are tested against identical vectors and reach **2,119 MiB/s** on an AMD Ryzen 5 6600H (Go 1.25.6 stdlib: **2,080 MiB/s**). See [tests/sha256_asm/README.md](tests/sha256_asm/README.md).

### 3. Pure-Dopant NVIDIA SM89 GPU SASS assembler — no NVCC, no PTX, no LLVM

[experiments/gpu_sm89](experiments/gpu_sm89/README.md) is a pure-Dopant program that parses SASS-like GPU kernel text ([vector_add.sass](experiments/gpu_sm89/vector_add.sass)), encodes 128-bit NVIDIA SM89 machine instructions, builds an ELF64 CUBIN in memory, and executes parallel vector addition directly on an RTX 4050 through `nvcuda.dll` — verified byte-for-byte against reference machine code across 10 scalar and 8 parallel vector lengths (`n=1` to `65537` with guard sentinels).

### 4. `dbrowse` — 463 KB native Windows HTML + CSS + image + L1 JS browser (zero WebView / C / libc)

[experiments/dbrowse](experiments/dbrowse/README.md) is a ~7.0k-LOC, 8-package native Windows browser built from scratch in Dopant (`dopant build --subsystem gui`, ~0.26 s build, **474,112-byte** PE32+ executable): tolerant HTML5-subset parser, O(1) bucket-indexed CSS engine (`<link rel="stylesheet">`, `<style>`, `style=""`, `:root` vars), unified **Flex + Inline** 2-primitive Box-tree layout, pure-Dopant PNG decoder (`std/compress/flate`) + `gdiplus.dll` JPEG/GIF/BMP fallback (with a 6-line `.asm` COM `Release`), a self-contained **pure-Dopant L1 JavaScript interpreter** (~2.6k LOC with closures, arrays/objects, `Math`, `JSON`, `fetch`, DOM mutation, `classList`/`style`, click event bubbling, and step-budget protection), native `winhttp.dll` HTTPS + gzip fetcher, and double-buffered UTF-16 Win32 ClearType GDI + `HALFTONE` `StretchDIBits` rendering — verified on `about:home` (live JS sandbox), `dopant.pages.dev` (decoding its own PNG screenshots), `news.ycombinator.com` (loading external `news.css`), `info.cern.ch`, and `example.com`, alongside an honest [language ergonomics report](experiments/dbrowse/FRICTION.md) that directly drove `strings.find_from`/`rfind`, enum parser hints, and `--subsystem gui`. *(Scope: HTML5-subset + basic/external CSS + raster images + L1 JS subset; no ES modules / `async`/`await` / full Web APIs yet.)*

### 5. More experiments (including honest partial & negative records)

Every experiment—including ones that fell short—is preserved under [experiments/README.md](experiments/README.md):

| Experiment | Summary |
| --- | --- |
| [Win32 callbacks + GDI](experiments/dopant_win32_callback/README.md) | Windows calls a Dopant `WndProc` via `ptr(...)`; GDI draws an ellipse and `GetPixel` verifies it without C/C#. |
| [Native ETW consumer](experiments/lazyguard_etw/README.md) | Consumes Windows process lifecycle events through `OpenTraceW`/`ProcessTrace` using Dopant function pointers. |
| [AES-128-GCM](experiments/aes_gcm/README.md) | Implemented from NIST spec; reached 882 MiB/s on 1 MiB buffers (~24% of Go stdlib). |
| [Agent A/B vs Go](experiments/agent-harness/README.md) | Both passed 11/11 preregistered tasks; Dopant took 2.0× wall time / 1.6× credits, but passed 4/4 null/missing-field edge cases where Go failed 3/4. |
| [GUI smoke](experiments/ai_quota_gui/README.md) | Windows PE built and synthetic close passed; real click acceptance failed (recorded as **PARTIAL**). |

---

## A verification loop built for agents

~~~sh
dopant check path/to/module                       # parse + type-check + diagnostics
dopant test path/to/tests                         # native test runner
dopant fmt --check path/to/source.dp              # lossless canonical formatting
dopant doc std/net                                # extract API docs from live source
dopant lint path/to/module                        # advisory duplicate-structure detector
~~~

The workflow is **write → check → test → inspect concrete failures → revise**. Agents read [SKILL.md](SKILL.md) (or the compact [AI Quick Spec](docs/AI_SPEC.md)) first and query APIs with `dopant doc` instead of scanning the whole repo.

---

## Language at a glance

- **No semicolons, no `null`**; newline-terminated statements.
- **Explicit types & containers:** `bool`, `i32`, `i64`, `u8`, `u16`, `u32`, `f32`, `f64`, `str`, `list[T]`, `view[T]`, `map[K, V]`, `option[T]`.
- **Exhaustive pattern matching** (`enum` + `match`), **explicit generics**, and value-capture closures.
- **Fallible functions (`!T`)** with explicit `?` propagation and selective recovery (wildcards disallowed so unknown errors aren't silently swallowed).
- **Runtime contracts** (`pre` / `post`) and scoped cleanup (`defer`).
- **Low-level escape hatches:** `asm`, `extern`, Linux `syscall`, `ptr`, and `std/ffi`.

~~~dopant
enum FileError {
    NotFound(str)
    PermissionDenied
}

fun load_config(path: str): !str {
    let text = read_text(path)? {
        FileError.NotFound(_) => "{}"
    }
    ret text
}
~~~

---

## Build from source

Cold bootstrap requires **Python 3.10+** (standard library only; no C compiler or LLVM):

~~~sh
python build.py
python verify.py        # proves Gen 2 == Gen 3 byte-identical fixed point
python test.py          # full regression suite
python test.py --linux-vm
~~~

The live bootstrap pipeline is:

~~~text
bootstrap/seed.py (Python stdlib only) -> Native Gen 1 -> Native Gen 2 == Gen 3
~~~

The seed bootstrap was also optimized from 31.4 s to 9.4 s (3.36×) with byte-identical output ([SEED_OPT_REPORT.md](SEED_OPT_REPORT.md)).

---

## Standard library & repository map

The bundled `std/` tree is resolved automatically:

- **System:** `fs`, `path`, `os`, `process`, `time`, `io`
- **Networking:** `net` (blocking IPv4 TCP), `net/url`
- **Data:** `bytes`, `strings`, `flag`, `encoding/json`, `csv`, `base64`, `hex`, `utf8`, `binary`
- **Compression & archives:** `compress/flate`, `compress/gzip`, `archive/zip`, `archive/tar`
- **Crypto & hashing:** `crypto/rand`, `crypto/hmac`, `crypto/sha256`, `hash/crc32`
- **Runtime:** `gc`, `math`, `sort`, `ffi`

Companion experimental packages (`http`, `httpclient`, `coophttp`, `netpoll`, `kv`, `win32`, `gdi`) live in [lib/README.md](lib/README.md).

## Documentation

- [Agent Skill (`SKILL.md`)](SKILL.md) · [AI Quick Spec](docs/AI_SPEC.md) · [Native Interfaces & Unsafe FFI](docs/UNSAFE_FFI.md) · [Standard Library Reference](docs/stdlib.html) · [Design](DESIGN.md) · [Structured ASM](docs/STRUCTURED_ASM.md) · [Stage 2](docs/STAGE2.md)

## License

MIT — see [LICENSE](LICENSE).
