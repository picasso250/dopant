# Dopant

> **An AI-first native programming language where AI can write both high-level code and machine-level code.** *(Formerly Dopant.)*

Write Dopant for the structure of a program. Write x86-64 assembly when you need direct control over the machine. Build, check, test, and ship both as one native program.

Dopant is a self-hosting x86-64 language and compiler for **Windows (PE32+)** and **Linux (static zero-libc ELF64)**. It includes its own assembler, linker, runtime, formatter, test runner, and documentation extractor.

**No GCC. No LLVM. No NASM. No MSVC. No libc.**

The point is not to hide the machine from AI. It is to give AI a practical way to work at both levels, with explicit interfaces and a repeatable verification loop.

**Website & docs:** [dopant.pages.dev](https://dopant.pages.dev/) · [AI Quick Spec](https://dopant.pages.dev/AI_SPEC.md) · [Standard Library](https://dopant.pages.dev/stdlib.html)

---

## AI can write the assembly, too

In Dopant, native assembly is not a separate project or an external build step. An AI agent can create a .dp file, create a companion .asm file, declare the typed boundary, and let the Dopant compiler assemble and link them together.

For example, place the declaration in math/math.dp and the assembly file beside it:

~~~dopant
pub asm "./arithmetic.asm"
fun asm_add(a: i64, b: i64): i64
~~~

Then implement that function directly in x86-64 assembly:

~~~asm
asm_add:
    mov rax, rcx
    add rax, rdx
    ret
~~~

From a separate Dopant module, import the declaration and call it like any other typed function:

~~~dopant
import "./math"

fun main() {
    assert(math.asm_add(19, 23) == 42)
}
~~~

The .asm file is assembled by Dopant's built-in assembler and linked into the same native executable. There is no NASM invocation, generated C shim, or separate DLL required.

This is a deliberately direct boundary: the Dopant declaration gives the compiler the function signature; the assembly body gives the programmer—or the AI agent—control over the instructions.

### CPU-specific implementations, with a fallback

The same function can have multiple native implementations selected according to CPU capabilities:

~~~dopant
asm "./compress_shani.asm" requires("sha")
    "./compress_avx2.asm" requires("avx2")
fun compress(state: i64, data: i64, count: i64): void {
    compress_pure(state, data, count)
}
~~~

Dopant probes CPU capabilities at startup and selects the first supported variant in declaration order. If none matches, it uses the ordinary Dopant implementation.

Currently recognized feature requirements include:

- **sha** — SHA extensions, SSSE3, and SSE4.1
- **avx2** — AVX2 with OSXSAVE/XCR0 state support
- **aes** — AES-NI
- **pclmul** — PCLMULQDQ
- **aesgcm** — AES-NI, PCLMULQDQ, and SSSE3

This lets an agent write a portable baseline first, then add specialized assembly without abandoning the same API or test suite.

### The boundary is explicit

Dopant's native assembly interface currently supports i64/i32 parameters and i64/i32/void results. Both Windows and Linux targets use Dopant's internal Win64-style x86-64 calling convention.

The built-in assembler implements a supported x86-64 instruction subset; it is **not a drop-in replacement for the full NASM language**. Native code is unsafe: register preservation, ABI correctness, pointer validity, memory lifetime, and CPU feature requirements remain the caller's responsibility. Dopant does not automatically pin GC-managed objects for native code.

See [Native Interfaces](docs/UNSAFE_FFI.md) for the exact ABI, instruction coverage, FFI rules, and working examples.

---

## A verification loop designed for AI agents

AI-generated code is useful only when it can be checked. Dopant puts the main feedback tools in the compiler toolchain:

~~~powershell
dopant check --error-format=json path\to\module
dopant build -o app.exe path\to\main.dp
dopant test path\to\tests
dopant fmt --check path\to\source.dp
dopant doc std/net
~~~

- **dopant check** — self-contained parsing, type checking, and structured diagnostics, including JSON output.
- **dopant test** — native tests for focused behavior and cross-module end-to-end workflows.
- **dopant fmt** — lossless canonical formatting.
- **dopant doc** — extracts built-in and package API references from the actual source.
- **dopant run** — build and execute a program, forward arguments, and return the child's exit status.
- **dopant lint** — advisory detection of exact and near-duplicate function structures.

The intended workflow is simple: **write → check → run tests → inspect concrete failures → revise**. Agents can consult the compact [AI Quick Spec](docs/AI_SPEC.md) first and query API details with dopant doc, rather than reading the entire codebase before starting.

---

## What has been built with Dopant

These experiments are executable evidence, not feature promises. Each project records its inputs, measurements, acceptance results, and limitations under [experiments/](experiments/README.md).

| Experiment | What it demonstrates |
| --- | --- |
| [SM89 GPU assembler](experiments/gpu_sm89/README.md) | A pure-Dopant program parses NVIDIA SM89 SASS text, encodes machine code, assembles an ELF64 CUBIN in memory, and runs it through the driver—without PTX, NVCC, LLVM, or an external assembler. |
| [Win32 callbacks + GDI](experiments/dopant_win32_callback/README.md) | Windows calls a Dopant WndProc through ptr(...); GDI draws an ellipse and GetPixel verifies it. No C DLL, C# helper, or GUI framework. |
| [Native ETW consumer](experiments/lazyguard_etw/README.md) | Reads process lifecycle events through OpenTraceW/ProcessTrace using Dopant function pointers. |
| [AES-128-GCM](experiments/aes_gcm/README.md) | Implemented from the NIST specification. An allocation fix improved measured 1 MiB throughput from 234 to 882 MiB/s; still about 24% of Go stdlib in that benchmark. |
| [Agent A/B against Go](experiments/agent-harness/README.md) | Same task and model: both passed 11/11 preregistered cases. Dopant cost 2.0× wall time and 1.6× credits, but passed 4/4 supplemental null/missing-field cases where Go failed 3/4. |
| [GUI in Dopant](experiments/ai_quota_gui/README.md) | A Windows PE was built and synthetic close passed; real click acceptance failed. Recorded honestly as **PARTIAL**. |

The Python seed bootstrap was also optimized from 31.4 s to 9.4 s (3.36×), with byte-identical output: [report](SEED_OPT_REPORT.md).

---

## Quick Start

Download the standalone **Windows x86-64 ZIP** or **Linux x86-64 tar.gz** from [GitHub Releases](https://github.com/picasso250/dopant/releases).

Extract it and keep the bundled std/ directory next to dopant.exe / dopant. The prebuilt compiler needs no Python installation or external compiler toolchain.

### Build and run

~~~powershell
# Check a program and emit machine-readable diagnostics
.\dopant.exe check --error-format=json examples\00_hello_world.dp

# Run a program (builds a temporary executable)
.\dopant.exe run examples\00_hello_world.dp

# Build for Windows
.\dopant.exe build -o hello.exe examples\00_hello_world.dp

# Cross-compile a static Linux ELF64 executable
.\dopant.exe build --target linux -o hello-linux examples\00_hello_world.dp

# Run tests and inspect APIs
.\dopant.exe test std\crypto\sha256
.\dopant.exe doc std/net
~~~

On Linux, use ./dopant with the equivalent commands.

dopant run uses a temporary executable in the current working directory (which must be writable), forwards arguments after --, and returns the child's exit status. It does not use a shell or build cache. Normal completion removes the executable; abrupt termination may leave it behind. Use dopant build for persistent or cross-target output.

### Build Dopant from source

Cold bootstrap requires **Python 3.10+** (standard library only):

~~~powershell
python build.py
python verify.py
python test.py
python test.py --linux-vm
~~~

Daily builds reuse the last hash-checked native compiler when possible. The verification command proves the self-hosted compiler fixed point; the optional Linux VM suite executes Linux binaries in QEMU.

For maintainers, python release.py builds verified archives and SHA-256 checksums in build/release/ from a clean Git checkout.

---

## Language at a glance

Dopant is deliberately explicit and compact:

- **No semicolons and no null**; statements are newline-terminated.
- **Explicit types and containers:** bool, i32, i64, u8, u16, u32, f32, f64, str, list[T], view[T], map[K, V], option[T].
- **Exhaustive pattern matching** with enum and match.
- **Explicit generics** and first-class function values with value-capture closures.
- **Fallible functions** through !T, with explicit propagation and selective recovery.
- **Runtime contracts** with pre / post, plus scoped cleanup with defer.
- **Native escape hatches:** asm, extern, Linux syscall, ptr, and std/ffi.

Example:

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

Unmatched error variants propagate automatically; wildcards are disallowed in this recovery form so unknown errors are not silently swallowed.

For complete syntax and constraints, see [AI Quick Spec](docs/AI_SPEC.md).

---

## Standard library

The std/ tree ships alongside the compiler and is resolved automatically. It includes:

| Area | Packages and capabilities |
| --- | --- |
| System | fs, path, os, process, time, io |
| Networking | net (blocking IPv4 TCP), net/url |
| Data | bytes, strings, flag, encoding/json, csv, base64, hex, utf8, binary |
| Compression & archives | compress/flate, compress/gzip, archive/zip, archive/tar |
| Crypto & hashing | crypto/rand, crypto/hmac, crypto/sha256, hash/crc32 |
| Runtime | gc, math, sort, ffi |

Non-std companion packages under lib/ include experimental HTTP, networking, key-value, Win32, GDI, and dependency-fetching code. See [lib/README.md](lib/README.md).

Use dopant doc std for the package catalog and dopant doc std/<package> for package APIs. The [offline standard-library reference](docs/stdlib.html) is verified against source by the documentation tests.

---

## Architecture

Dopant is self-hosting. Its experimental source bootstrap is:

~~~text
Python live-source translator (bootstrap/seed.py)
                    |
                    v
             Native Dopant Gen 1
                    |
                    v
             Native Dopant Gen 2
~~~

The released compiler is built from the live Dopant compiler source; there are no frozen source copies or external compiler toolchains in the native compilation path. verify.py checks the Gen 2 == Gen 3 fixed point.

| Directory | Contents |
| --- | --- |
| src/ | Self-hosted compiler: lexer, parser, type checker, generics, IR, code generation, assembler, PE/ELF writers, formatter, diagnostics |
| runtime/ | Windows and Linux assembly runtime, OS shims, conservative GC, maps, strings, floats, and CPUID |
| bootstrap/ | Small Python source-only seed |
| std/ / lib/ | Standard library and companion packages |
| tests/ | Language, compiler, stdlib, Linux QEMU, metrics, and benchmarks |
| experiments/ | Reproducible research prototypes and acceptance records |

---

## Documentation

- **[AI Quick Spec](docs/AI_SPEC.md)** — compact coding-agent guide: start writing, then verify with dopant check.
- **[Native Interfaces](docs/UNSAFE_FFI.md)** — native asm, CPU dispatch, Linux syscall, Windows extern, std/ffi, raw pointers, callbacks, layouts, and safety contracts.
- **[Standard Library Reference](docs/stdlib.html)** — offline API documentation.
- **[Showcase](docs/showcase.html)** — visual project showcase and verified runnable demos.
- **[Design](DESIGN.md)** — language charter, design philosophy, and milestone history.
- **[Structured ASM](docs/STRUCTURED_ASM.md)** — typed assembler backend, parity tests, and measurements.
- **[Standard Library README](std/README.md)** — package layout, target-specific source selection, and dopant doc.
- **[Stage 2](docs/STAGE2.md) · [Stdlib Benchmarks](docs/STD_BENCH.md)** — bootstrap and performance records.

## License

MIT — see [LICENSE](LICENSE).
