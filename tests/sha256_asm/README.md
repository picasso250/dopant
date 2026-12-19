# Native Dopant SHA-NI / Go performance experiment

Dopant's own assembler now parses and encodes the **actual, readable x86-64
instructions** in `std/crypto/sha256/sha256_shani.asm`: `sha256rnds2`,
`sha256msg1/2`, `pshufb`, `pshufd`, `pblendw`, `palignr`,
`movdqu`, `movdqa`, `paddd`, and high XMM registers. The SHA-256 assembly
source uses no opaque `db` opcode blobs. **The Dopant build needs no GCC, Go,
NASM, LLVM, or external linker.**

The SHA-NI instruction sequence was **adapted from Go**
(`crypto/internal/fips140/sha256/sha256block_amd64.s`) under its
BSD-style license; see `GO_LICENSE.txt`. It is not an independent, superior
SHA-256 algorithm. The small wrapper packs 32-bit state, compresses full
message blocks without copying, builds the padded tail, and returns the digest.

The `requires("sha")` guard checks SHA/SSSE3/SSE4.1, which together cover the
instructions **used here**, and uses pure Dopant SHA-256 when unavailable.
CPU feature detection is cached at startup. The assembly function itself
is unsafe native code and does not automatically pin GC objects. Keep it
experimental until its API, lifetimes, and error conditions are audited.

## Build and correctness

Run from the Dopant repository root:

    python build.py
    python tests/sha256_asm/run.py
    python verify.py

`run.py` verifies machine-code bytes emitted by Dopant (including high XMM
registers), randomized and boundary SHA-256 digests against Python
`hashlib`, million-'a', feature-based fallback, malformed instruction
diagnostics, and Linux ELF cross-compilation. It needs Python and Dopant, not
a separate assembler.

On Windows, one can additionally execute the Linux ELF in QEMU:

    python tests/linux_vm/run.py --program tests/sha256_asm/linux_smoke.dp

## Benchmark against Go

For a reproducible same-machine comparison (requires a local Go toolchain
only to build the **Go competitor**):

    python tests/sha256_asm/bench_qpc.py

The scripts use `go_reference.go` as the Go standard-library reference,
measure hashing only (both programs have already read their inputs),
alternate execution order, check every digest, and report medians. The
Dopant CLI uses Windows QueryPerformanceCounter; Go uses `time.Now()`.
A result within ~1% is **not** a reliable claim that Dopant outperforms Go.

## Reference and regeneration

`shani_core.S` is the intermediate GNU Intel-assembly reference, derived
from the Go implementation. Running

    python tests/sha256_asm/convert_shani.py .

regenerates the readable Dopant assembler **without GCC**. The historical
`generate_shani.py` uses GNU binutils only to produce
`tests/sha256_asm/reference_db.asm` for an optional comparison against the
old opaque-byte prototype; it never overwrites the real Dopant assembly source.
