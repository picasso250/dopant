# Structured x86-64 assembly — Stage 2 experiment

The **normal** Dopant Stage 2 compiler now produces `AsmProgram.items: AsmItem[]`
with typed `AsmOperand`s and encodes the program directly. This removes the
mandatory, multi-megabyte NASM text round-trip from native compilation.
**Frozen Stage 1 and Python Stage 0 remain unchanged.**

## Paths and contracts

```
                 Dopant AST
                    |
               Codegen (Stage 2)
                    |
         +----------+------------+
         |                       |
         v                       v
    Default build           --legacy-asm / --asm
    typed AsmItem[]          historical text output
         |                       |
         v                       v
    asm_program_encode      assemble_text
         |                       |
         +-----------+-----------+
                     |
              ExeImage (symbols,
               relocs, text, data)
                     |
                PE / ELF
```

Each `AsmItem` represents a typed instruction (`name`, `AsmOperand a/b`) or a
legacy data/section/label directive. `AsmOperand` already existed in Dopant's
assembler; the new path avoids parsing every instruction **after** forming a
complete ASM file. High-frequency helpers for MOV, MOV immediate, stack
load/store, LEA references, CALL, JMP and labels now directly append typed
items without constructing delimited instruction lines. Some lower-frequency
Codegen paths still emit fragments that are parsed **once at line completion**
into typed items. Existing handwritten `runtime/*.asm` is likewise translated
into the same representation. No special instructions were added to the
language and no C, LLVM, GCC or NASM toolchain was introduced.

The new path handles stack-prologue size patching by modifying the recorded
`AsmOperand` immediate directly, rather than patching eight ASCII hex digits.
This preserves long-standing stack-frame layout behavior without any assembly
text buffer. The line assembler's scope rules (including local labels),
relocations, import symbols, data directives and numeric width semantics are
shared by both backends.

**`dopant build --legacy-asm ...`** is the independently working reference path.
**`dopant build --asm out.asm ...`** continues to emit readable ASM using the
legacy renderer. Both render the pre-link assembly (including DCE boundary
labels and unused functions); `--asm-only` does not run link-time DCE. Structured instruction rendering to a separate canonical text
format is a possible follow-up, **not implemented in this experiment**.

## Reproducible tests

```
python build.py --reuse-stage1
python tests/metrics/test_structured_asm.py
python tests/metrics/build_perf.py --runs 5
python verify.py --cold
python test.py --linux-vm
python tests/metrics/measure.py
```

`test_structured_asm.py` compiles five source cases (even sum, interpolated strings, selective errors,
floating point with a function named `xmm0`, the **entire Dopant compiler**)
for **both Windows PE
and Linux ELF**, with both backends. It compares the entire output binaries,
not only machine code sections; also checks the Stage 2 fixed point on the
local platform. The historical full verification runs Linux QEMU and the
language behavior oracle. This minimizes the chance that a speed win comes
from silently breaking functionality or changing code generation.

`build_perf.py` records matched, interleaved samples for `check`, old
`--asm-only`, `structured_native`, and `legacy_native`, including program
startup, source processing, final encoding and file writing. Structured vs
legacy are compared **on identical Stage 2 source**; both outputs are required
to match the currently executing self-hosted compiler byte for byte. The
existing Stage 0/1/2 `build.py` timing and all source token/LOC counters remain
independent.

## First Windows measurements, 2026-12-04

On the same machine, source and outputs, five timed rounds (medians):

| Measurement | Wall time |
|---|---:|
| `dopant check` (front end only) | 0.267 s |
| Legacy `--asm-only` (text generation; not part of structured pipeline) | 0.323 s |
| Normal **structured** native compile | **0.672 s** |
| Legacy text-assembly native compile | **0.786 s** |

**Structured compilation is ~14.5% faster** than legacy for the same source.
The binaries are byte-identical, not merely behavior-compatible.

| Whole compiler source/output metric | Before (commit `5ef0a45`) | Structured branch working tree |
|---|---:|---:|
| Stage 2 Dopant code LOC (nonempty, non-comment lines) | 16,320 | 16,536 |
| Stage 2 Dopant `cl100k_base` tokens | 154,292 | 156,465 |
| Windows compiler EXE | 877,056 B | 885,760 B |
| `AI_SPEC.md` tokens | 6,451 | 6,451 |

The source measurements above are counted from canonical LF-normalized Git
blobs at commits `5ef0a45` and `d96ee78`; after further changes, regenerate them with
`python tests/metrics/stage2.py --working-tree`. The compiler-size increase
is 8,704 B (~0.99%), and code LOC grows by 216 (~1.3%). Runtime assembly and
frozen Stage 1 are not altered. A measured **~15%** speedup is useful but is
**not** the 10× target, and the extra source complexity may still be questioned.

This is a pragmatic intermediate step toward a fully typed emitter, not a
promise that making every item a struct is automatically faster. On small
programs the structured list construction may cost more than it saves. The
benchmarks measure the real 16k-LOC self-host compiler, and old/new parity is
a prerequisite to accepting improvements. Backends can be compared and
reverted independently through Git.

## Compact code and link-time dead-code elimination

The shared assembler encodes 64-bit register MOV immediates using the
shortest flag-preserving zero-extended imm32 or sign-extended imm32 form
when representable; other values retain the full imm64 encoding.

After assembly and symbol validation, both PE and ELF paths prune unreachable
compiler-generated functions, closures and string records. Entry, runtime,
equality/hash helpers and native assembly are conservative roots. Relocations
from live blocks retain targets, including indirect function addresses and
native assembly data-table references; unrooted recursive cycles disappear.
Symbolic addends spanning blocks conservatively retain the full interval.
If a block partition or addend cannot be proven safe, the image is kept intact.
Relocations and symbols are remapped before the ordinary PE/ELF linker runs.
Raw machine-code addresses that cross block boundaries without a relocation
are not a supported native-assembly interface; use symbolic references.
This is link-time DCE only: unreachable source still undergoes semantic checks,
all source is initially emitted, and the native runtime itself is not pruned.

`tests/dce/run.py` verifies removed literals, recursion, closures, indirect
and raw addresses, native code and data references, diagnostics, and identical
PE/ELF output from the structured/legacy paths. The QEMU suite also executes
that fixture on Linux.
