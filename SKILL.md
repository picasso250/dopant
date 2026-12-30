---
name: dopant
description: Write, build, test, and optimize native programs in Dopant (.dp) with optional companion x86-64 assembly (.asm) and runtime CPUID dispatch (avx2, sha, aes, pclmul). Use when setting up Dopant, writing Dopant code, or accelerating hot paths with inline/companion assembly without LLVM, GCC, NASM, or libc.
---

# Dopant Agent Skill

Read this file once, then start implementing. Prefer compiler feedback (`dopant check`) over speculation.

- **Targets:** x86-64 **Linux** (static zero-libc ELF64) and **Windows** (PE32+). Experimental Apple Silicon and Linux ARM64 builds require `/usr/bin/cc` and libc.
- **API discovery:** Run `dopant doc builtin`, `dopant doc std`, and `dopant doc std/<pkg>`. Do not scan the entire standard library before writing code.

## 1. Install (if `dopant` is not on PATH)

On Apple Silicon or Linux ARM64, use a source checkout with Python 3.10+ and the host C toolchain. Run `python3 verify.py --cold` and use `./build/dopant`. Targets are `macos-arm64` and `linux-arm64`. Use portable Dopant for these hosts.

Linux x86-64:

```sh
curl -fsSL https://dopant.pages.dev/install.sh | sh
export PATH="$HOME/.dopant:$PATH"
dopant doc std
```

Windows x86-64 (PowerShell):

```powershell
irm https://dopant.pages.dev/install.ps1 | iex
$env:PATH = "$env:LOCALAPPDATA\dopant;$env:PATH"
```

Keep the bundled `std/` directory next to the `dopant` / `dopant.exe` binary.

## 2. Core Verification Loop

```sh
dopant check path/to/pkg                       # parse + type-check + diagnostics
dopant test path/to/pkg                        # run `test "name" { ... }` (incl. *_test.dp)
dopant run path/to/main.dp -- arg1 arg2        # build & run temporary binary
dopant build -o app path/to/pkg                  # native executable
dopant build --subsystem gui -o app.exe pkg      # Windows GUI PE32+ (no console)
dopant build --target linux -o app path/to/pkg   # cross-compile static zero-libc ELF64
dopant fmt --check path/to/file.dp             # canonical formatting
dopant doc std/net                             # live API reference from source
```

Optional root `dopant.json`: `{"deps":{"pkg":{"repo":"...","rev":"<40-hex>"}}}` (`dopant fetch` caches under `<root>/.dopant/pkg/`; `import "./pkg"` selects local).

## 3. Companion x86-64 Assembly & CPUID Dispatch

Write portable Dopant first and lock behavior with `dopant test`, then add a companion `.asm` file beside the `.dp` module for hot loops:

```dopant
# In module.dp
pub asm "./kernel_avx2.asm" requires("avx2")
fun scan(buf: i64, len: i64, needle: i64, nlen: i64): i64 {
    ret scan_pure(buf, len, needle, nlen)
}
```

- **Calling convention (both Windows & Linux):** Win64-style args in `rcx, rdx, r8, r9`, return in `rax`. Volatile: `rax, rcx, rdx, r8-r11, xmm0-xmm5/ymm0-ymm5`. Preserve `rbx, rbp, rdi, rsi` if used. Emit `vzeroupper` before returning from YMM/AVX2 code.
- **Parameter/return types:** `i64`/`i32` parameters and `i64`/`i32`/`void` returns. Convert `list[u8].data` / `str.data` with `ptr(x.data)` when passing raw addresses as `i64`.
- **Supported `requires(...)` guards:** `"sha"`, `"avx2"`, `"aes"`, `"pclmul"`, `"aesgcm"`.
- **Built-in assembler:** supports GPRs (`rax..r11`), SSE2/SSSE3/SSE4.1/SHA-NI/AES-NI/PCLMUL (`xmm0..15`), and AVX2 VEX (`ymm0..15`: `vmovdqu`, `vpbroadcastb`, `vpcmpeqb`, `vpand`, `vpor`, `vpxor`, `vpmovmskb`, `vzeroupper`, `tzcnt`, `bsf`). Not full NASM; native code is unsafe and does not auto-pin GC objects. See `docs/UNSAFE_FFI.md` when needed.

Minimal working `.asm` example (`find_byte(buf: i64, len: i64, needle_ptr: i64): i64`):

```asm
section .text
find_byte:
    vpbroadcastb ymm0, [r8]
    xor rax, rax
.loop:
    lea r9, [rax + 32]
    cmp r9, rdx
    jg .done
    vmovdqu ymm1, [rcx + rax]
    vpcmpeqb ymm1, ymm1, ymm0
    vpmovmskb r10d, ymm1
    test r10d, r10d
    jnz .hit
    add rax, 32
    jmp .loop
.hit:
    tzcnt r10d, r10d
    add rax, r10
    vzeroupper
    ret
.done:
    mov rax, -1
    vzeroupper
    ret
```

## 4. Language Quick Reference

### Syntax & Types

- Newline-terminated statements (**no `;`**; calls/params/literals may wrap across lines inside `(...)` or `{...}`), `#` comments, no ternary `?:`, no `while`.
- Keywords (20): `fun type enum extern asm test import pub let ret err if else for match break continue defer true false`.
- Functions & methods: `fun f(x: i64): i64 { ret x + 1 }`; `fun (p: Point) len(): i64 { ret p.n }`. Omit `: void` on void function/method/closure bodies (`fun hello() { ... }`); value returns, `!void`, function types, and `extern`/`asm` declarations require explicit return types. Non-`void` functions must explicitly `ret` on all paths. Local `let` bindings are reassignable and shadow outer names.
- Control flow: strict `bool` conditions; `if` expressions require `else`. Loops: `for cond { ... }`, `for true { ... }`, `for i in 0..n { ... }` (half-open), `for x in coll { ... }`, `for k, v in m { ... }` (no tuple destructuring).
- Package constants: top-level `[pub] let name = expr` (optional scalar type) is a compile-time constant visible package-wide (scalars, `str`, other constants, layout queries, int/bool/str ops; no runtime calls, float arithmetic, or mutable values).
- Primitives: `i64`, `i32`, `u8`, `u16`, `u32`, `bool`, `str`, `f32`, `f64`, `void`. Lossless widening is implicit: `u8→u16→u32→i64` and `u8/u16→i32→i64`. In-range signed literals adapt to `i32` in context. `u8/u16/u32(x)` truncate low N bits; `i32(x)` truncates to low 32 bits and sign-extends; ordinary int math yields `i64`; integer `/` truncates toward zero, `%` keeps dividend sign (`-7 % 3 == -1`); no implicit int↔float or narrowing. Floats support `+ - * /` (no `%`, bitwise, or map keys).
- Compound assignments `+= -= *= /= %= &= |= ^= <<= >>=` evaluate target once (shift counts `0..63`; div/mod by zero traps).
- Strings: immutable, byte-indexed UTF-8; `s[i]` is a byte, slicing copies; `+`/`+=` concatenate; `'x'` is a byte char. `str(view[u8])` copies raw bytes. String helpers live in `std/strings`. Opt-in `f"hi {x}"` uses `str(x)` (`{{` escapes `{`; no format specifiers).
- Containers: construct with `list[T]{ ... }` / `list[T]{}`, `map[K, V]{ k: v }` / `map[K, V]{}`, and compile-time `view[T]{ ... }` / `view[T]{}`. Bare `[...]` and `{...}` value literals are rejected. `view[T]` is also an explicit zero-copy read-only window (`view(xs)`, `xs[a..b]`). Lookup `m[k]` returns `option[V]`, assignment `m[k] = v` inserts/replaces. `none` requires type context.
- Structs & enums: `type P { ... }` (one `field: Type` per line; construct all fields `P { x: 1, y: 2 }`). `enum E { ... }` (**one variant per line, no commas**; unit, `Tuple(T)`, or `Struct { a: A }`). Comparable structs/enums support `==` / `!=`. Exhaustive `match` arms: `E.V(x) => expr` or `=> { stmts }`; unit variants may share an arm `E.A | E.B => expr`, and ordinary `match` supports wildcard `_ => ...`. `option[T]` uses `some(v)` / `none`.
- First-class `fun(A): R` and read-only value-capture closures `fun(x: i64): i64 { ret x + n }`.
- Explicit Tier-2 generics: `type Box[T] { v: T }`, `fun id[T](x: T): T { ret x }`. **Always pass `[T]` explicitly** (`Box[str]`, `id[i64](1)`). No inference, traits, generic methods, generic enums, or closures inside generic functions.
- Contracts & `defer`: `pre cond` / `post cond` (`result` = return value) sit between return type and `{`. `defer { expr() }` takes one expression at outer function scope and runs LIFO on `ret`/`err`/`?` (not `panic`/`exit`).

### Errors (`!T` & `error`)

- `!T`: `fun load(p: str): !str` succeeds with `ret val` (bare `ret` for `!void`) and fails with `err MyErr.Bad(p)`.
- **`!T` is a return contract only.** Consume every fallible call immediately via `?`, `? { ... }`, `??`, `match call() { ok(v) => ... err(e) => ... }`, or `ret call()`. No bare calls, `let x = call()`, `!T` fields/params/containers, or `!!T`.
- **Typed error arms & selective recovery:** in `!T` `match`, `err(e: MyError) => ...` binds the concrete error before catch-all `err(e) => ...`. Inline `read(p)? { FileErr.NotFound(_) => "{}" }` recovers named enum variants and propagates the rest.
- `error` is first-class; construct with `error(x)`, format with `str(e)`. `??` is lazy fallback on `option` or `!T`.

### Packages & OS Boundaries

- Extensionless `import "path/name"` resolves `path/name.dp` or `path/name/` (both = error). Export with `pub`. `*_windows.dp`, `*_linux.dp` and `*_macos.dp` select the OS. `*_posix.dp` selects Linux and macOS.
- CLI arguments come from `std/os` (`os.args()[1..]` excludes executable; no global `argv`). Prefer `std/process` for subprocesses and `std/fs` for files.
