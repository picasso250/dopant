# Dopant Unsafe Native Interfaces (`asm`, `extern`, `syscall`, `ffi`, `ptr`)

Use these low-level boundaries only when ordinary Dopant packages (`std/fs`, `std/os`, `std/net`, `std/process`, etc.) cannot express the required OS or ISA operation. **All mechanisms below are unsafe native code**: ABI matching, pointer/GC lifetimes, and ISA feature claims remain the caller's responsibility.

---

## 1. Typed Local Assembly Functions & CPU Feature Dispatch

Statically link a local x86-64 `.asm` file relative to the declaring `.dp` source (linked once per shared file; works for both Windows PE32+ and static Linux ELF64):

```dopant
pub asm "./arithmetic.asm"
    fun asm_add(a: i64, b: i64): i64
```

### Feature-selected dispatch with pure-Dopant fallback

```dopant
asm "./compress_shani.asm" requires("sha")
    "./compress_avx2.asm" requires("avx2")
fun compress(state: i64, data: i64, count: i64): void {
    compress_pure(state, data, count)
}
```

- `requires` is contextual; currently recognized features: `"sha"` (CPUID SHA + SSSE3 + SSE4.1), `"avx2"` (AVX2 + OSXSAVE/XCR0), `"aes"` (CPUID AES-NI), `"pclmul"` (CPUID PCLMULQDQ), and `"aesgcm"` (AES-NI + PCLMULQDQ + SSSE3).
- The CPU capability mask is probed once at startup via `CPUID` and checked in source declaration order. If no variant matches, the pure-Dopant body runs.
- Each `.asm` file defines the declared function's symbol name (`compress:`); Dopant renames internal symbols per variant so multiple files never collide.
- **ABI**: Only `i64`/`i32` parameters and `i64`/`i32`/`void` results are supported. Both targets use the internal Win64-style calling convention (`rcx`, `rdx`, `r8`, `r9`, then stack; return in `rax`; 32-byte shadow space; 16-byte call-site alignment; preserve nonvolatile registers).
- **Assembler subset**: Restricted x86-64 subset including `ror reg, cl`, 32/64-bit immediate shifts, `bswap r32`, SHA-NI (`sha256rnds2`, `sha256msg1`, `sha256msg2`), scalar SSE2 square root (`sqrtsd`, `sqrtss`), SIMD (`movdqu`, `movdqa`, `paddd`, `pxor`, `pand`, `por`, `psrlw`, `psllw`, `psrldq`, `pslldq`, `aesenc`, `aesenclast`, `pclmulqdq`, `pshufb`, `pshufd`, `palignr`, `pblendw`), and `xmm0..xmm15` (shuffle immediates take a third operand; packed shift immediates are second operands). No automatic GC pinning.
- **16-bit operands**: existing GPRs have word aliases (ax..di, r8w..r11w); `word [address]` selects 16-bit memory. MOV, MOVZX (explicit byte/word source), ADD/SUB/AND/OR/XOR/CMP support word operands. Other word operations are rejected until implemented; addresses require 64-bit registers.
- See `tests/asm_functions/`, `tests/asm_dispatch/`, and `std/crypto/sha256/` for working examples.
- Ordinary Dopant functions have compiler-private machine symbols, even in the root module. A raw ASM label or DLL export does not bind to an ordinary Dopant function merely because its source name matches. Pass a typed function address via `ptr(fun)` when calling Dopant from native code. Compiler-generated labels (including the current root prefix `$dp$`) are not a stable external ABI. A symbol cannot be both an external declaration and a local ASM definition.

---

## 2. System Escape Hatches

- **Linux `syscall(nr [, a1..a6]): i64`**: 1–7 arguments (`nr` integer, remaining args integer or raw `.data` pointer; omitted registers zeroed). Directly emits x86-64 `syscall` on Linux static ELF64; traps at runtime on Windows so `if os.platform() == "linux" { syscall(...) }` compiles on both targets.
- **Windows `extern "kernel32.dll" fun Name(...): i64`**: Generates PE IAT imports with zero headers/linker. Supports `i64` (including raw pointer arguments) / `i32` parameters and `i64` / `i32` / `void` returns (no float ABI). Rejected when targeting Linux.

---

## 3. C-String Boundary (`std/ffi`) & Raw Win64 Callbacks (`ptr`)

- **`std/ffi`**: `let buf = ffi.cstr(s)?` (or `?? panic(...)`) returns a fresh NUL-terminated `list[u8]` (rejecting embedded NUL). Pass `buf.data` to synchronous C/Win32 calls and keep `buf` live until the call returns (GC-managed, not pinned for async retention).
- **Raw addresses (`ptr`)**:
  - `ptr(top_level_fun): i64` returns the raw native code entry of a top-level function (no closures, methods, or `main`). Parameters may be integers or nonempty ordinary structs containing only scalar fields (integers, bool, f32, f64). Struct parameters mean a pointer to an existing payload, never a C aggregate passed by value. Return values remain integer/void; floating-point parameters are not supported.
  - A native callback may declare `fun record(event: EventRecord): void` and read `event.id` directly when the native caller passes a valid pointer to a matching scalar-only C struct. No allocation, conversion, GC registration, or copying takes place. Managed reference fields, including nested structs, strings and containers, are rejected. The caller must guarantee non-null, correct layout, bounds, canonical scalar representations, writability for any mutation, and lifetime for all uses; a borrowed foreign reference must not escape the valid lifetime. GC does not own or trace foreign memory. These are unsafe contracts, not borrow checking.
  - `ptr(value.data): i64` converts a live raw data pointer to `i64` for native struct fields.
  - `ptr(obj): i64` exposes the payload base of an ordinary managed struct; keep the object alive and do not let foreign code retain it beyond the valid lifetime.
  - Owner-thread invocation, ABI matching, and GC safety are the caller's responsibility.
- **`ref[T](address: i64): T`** is the unsafe inverse of `ptr(obj)` for nonempty ordinary scalar-only structs (including concrete generic structs). It reinterprets the address as the existing Dopant struct reference; no allocation, copy, lookup, registration, or pointer validation occurs. The address operand is evaluated once. All fields must be integers, bool, f32 or f64; nested structs, enums, strings, containers and other managed fields are rejected. It does not introduce a pointer type or ownership transfer. The caller must ensure non-null, correct layout/alignment, canonical scalar values, readable/writable bounds as appropriate and lifetime; keep any backing allocation alive, never retain a borrowed reference beyond its lifetime, and do not use it to modify read-only memory. Conservative GC recognizes only exact owned allocation bases, not arbitrary addresses or interior pointers.

```dopant
type Point { x: i32
    y: i32 }
let a = Point {x:10,y:20}
let b = ref[Point](ptr(a))
b.x = 100
assert(a.x == 100)
```

For C/Win32 scalar `out` parameters (such as `&width` or `&bytes_read`), prefer a single-field scalar struct (`type OutU32 { v: u32 }`) passed via `ptr(out)` over a raw byte list, so Dopant performs exact-width sign/zero extension when reading `out.v`. For synchronous OS callbacks like Win32 `WndProc` that cannot hold managed references directly, store a scalar-only mailbox struct on `GWLP_USERDATA` via `ptr(shared)` / `ref[Shared](...)` and keep rich managed state in `main()`'s message loop (see `experiments/dbrowse/win32/win32.dp`).


### Raw view data

`v.data` is a read-only raw pointer to the first element of a view. Access
validates the entire fixed window against the owner's current length and
applies the element offset. Like `str.data`, this is an unsafe FFI escape
hatch, not a checked indexed view. Keep the view/owner alive and do not
resize or replace its buffer while using the pointer. Do not retain it
across calls, mutate through it, or use it asynchronously.

For safe byte-to-string copying, use `str(view(buf))` or `str(buf[a..b])`; use `ffi.read_str(address, len)` (from `std/ffi`) when copying raw bytes from a foreign memory address. Direct list length assignment is a low-level capacity-bounded operation that does not initialize/clear slots. Prefer `pop` and `truncate` for deletion.

### Native scalar memory access

`ffi.load_u8/u16/u32/i64(address: i64)` returns an i64. The unsigned
loads zero-extend; the 64-bit load preserves the entire bit pattern.
`ffi.store_u8/u16/u32/i64(address: i64, value: i64)` writes exactly
the specified width, truncating narrower stores to the low bits.
These x86-64 native-endian accesses support unaligned ordinary memory.
They are unsafe, not atomic or synchronization primitives: callers must
guarantee a valid readable/writable range, stable lifetime and proper
synchronization. Never use them to mutate read-only storage or a view.
Use std/encoding/binary for checked byte-buffer access.

`ffi.wstr(text)` returns a fresh NUL-terminated UTF-16LE byte list,
rejecting embedded NUL and malformed UTF-8. As with cstr, this is a
synchronous FFI buffer, not a pin or ownership transfer.

### Signed 32-bit native values

`i32` is a four-byte signed scalar, widened with sign extension. Native
`extern` and `asm` declarations may use `i32` parameters and returns in
addition to their existing `i64` ABI (or `void` return). An `i32` argument
requires a compatible integer value or explicit cast, never a raw pointer.
A native return is sign-extended from its low 32 bits; callbacks normalize
`i32` parameters before reading them. This does not imply other native
aggregate or floating-point ABI support.

### Windows image ASLR

PE32+ images have DYNAMIC_BASE, HIGH_ENTROPY_VA, and NX_COMPAT enabled.
The preferred image base remains 0x140000000; the loader can relocate the
image. The linker writes a read-only discardable .reloc section containing
DIR64 entries for absolute symbolic addresses in text and data. RIP-relative
references are unchanged. Raw numeric addresses in handwritten assembly
are not symbolic relocations and are not automatically adjusted. Build
output remains deterministic; ELF output is unaffected.

### Ordinary struct payload layout

Fields are in declaration order with natural alignment, u8/bool 1, u16 2, i32/u32/f32 4,
i64/f64 and managed references 8. Tail padding rounds up to the largest
alignment. sizeof(T), alignof(T), offsetof(T, field) are compile-time i64
queries; sizeof(struct) measures the payload, not a reference or a GC
allocation class. Generic concrete structs follow the same rule.
Only matching scalar-only C structs with default target alignment can be
passed by address. Nested Dopant structs are references, not embedded C
structs. Do not overwrite managed reference fields or write invalid scalar
representations (e.g. noncanonical bool values). No packing, unions,
inline arrays, by-value C aggregate ABI or asynchronous pinning is implied.

Compiler-managed enum representation: an enum whose variants are all unit variants uses one 64-bit tag (declaration order, starting at zero); mixed/payload enums retain a managed tagged-object reference. This is not a C ABI promise: enums are still not supported as native callback scalar parameters or scalar-only borrowed struct fields. Do not interpret compiler-managed enum storage as a foreign ABI.

The internal Dopant-to-Dopant fallible return convention is not a foreign ABI: for `!T`, `rax` carries the success value and `rdx` is zero on success or a managed `error` pointer on failure (with `rax` zero). The compiler preserves both words across cleanups and contracts. `option[T]` retains its managed tagged representation. Native declarations and callbacks still accept only their documented scalar return types.
