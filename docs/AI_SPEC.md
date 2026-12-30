# Dopant · Agent Quick Reference

Read this specification once, then start implementing. Use your best guess. Prefer compiler feedback over speculation.

Use `dopant doc builtin` for builtin APIs, `dopant doc std` for the package catalog, and `dopant doc std/<pkg> ...` for package APIs when needed. Read library implementations only when public signatures and diagnostics are insufficient. Do not exhaustively investigate the standard library before writing code.

Build early, iterate on concrete errors, and verify behavior with end-to-end tests.

## CLI

Use `dopant --help` and `dopant <command> --help` for options. Check one compilation unit (one directory or explicit .dp files) with `dopant check INPUT`. `dopant build` / `dopant run` require `fun main()`; `dopant run INPUT -- args...` passes arguments to the program. `dopant test INPUT` runs `test "name" { ... }` (including `*_test.dp`; prefer cross-module E2E tests).

- Optional root `dopant.json`: `{"deps":{"pkg":{"repo":"...","rev":"<40-hex>"}}}` (`dopant fetch` caches under `<root>/.dopant/pkg/`; `import "./pkg"` selects local).

## Syntax & Types

- Newline-terminated statements (**no `;`**, may wrap after binary operators), `#` comments, no ternary `?:`, no `while`.
- Keywords (20): `fun type enum extern asm test import pub let ret err if else for match break continue defer true false`.
- Functions & methods: `fun f(x: i64): i64 { ret x + 1 }`; `fun (p: Point) len(): i64 { ret p.n }`. Omit `: void` on void function/method/closure bodies (`fun hello() { ... }`); value returns, `!void`, function types, and `extern`/`asm` declarations require explicit return types. Non-`void` functions must explicitly `ret` on all paths. Local `let` bindings are reassignable and shadow outer names.
- Control flow: strict `bool` conditions; `if` expressions require `else`. Loops: `for cond { ... }`, `for true { ... }` (infinite loop), `for i in 0..n { ... }` (half-open), `for x in coll { ... }`, `for k, v in m { ... }` (no tuple destructuring).
- Package constants: top-level `[pub] let name = expr` (optional scalar type) is a compile-time constant visible package-wide (scalars, `str`, other constants, layout queries, int/bool/str ops; no runtime calls, float arithmetic, or mutable values).
- Primitives: `i64`, `i32`, `u8`, `u16`, `u32`, `bool`, `str`, `f32`, `f64`, `void`. Lossless widening is implicit: `u8→u16→u32→i64` and `u8/u16→i32→i64`. In-range signed literals (including a leading minus) adapt to `i32` in context. `u8/u16/u32(x)` truncate low N bits; `i32(x)` truncates to low 32 bits and sign-extends; ordinary int math yields `i64`; integer `/` truncates toward zero, `%` is the remainder with the dividend’s sign (e.g. `-7 % 3 == -1`); no implicit int↔float or narrowing. Floats support `+ - * /` (no `%`, bitwise, or map keys).
- Compound assignments `+= -= *= /= %= &= |= ^= <<= >>=` evaluate target once (narrow integer targets compute in `i64` and wrap to low 8/16/32 bits; `i32` interprets the result as signed; shift counts 0..63; div/mod by zero traps).
- Strings: immutable, byte-indexed UTF-8; `s[i]` is a byte, slicing copies; unsigned byte ordering; `+`/`+=` concatenate, `'x'` is a byte char. `str(view[u8])` copies raw bytes without UTF-8 validation. String algorithms are in `std/strings`. Opt-in `f"hi {x}"` uses `str(x)` (including user-defined zero-argument `str(): str` methods; `{{` escapes `{`; no format specifiers).
- Containers: construct with `list[T]{ ... }` / `list[T]{}`, `map[K, V]{ k: v }` / `map[K, V]{}`, and compile-time `view[T]{ ... }` / `view[T]{}`. Bare `[...]` and `{...}` value literals are rejected. `view[T]` is also an explicit zero-copy read-only window (`view(xs)`, `xs[a..b]`), fixed range following owner growth, traps past live owner length; no implicit conversions. Lookup `m[k]` returns `option[V]`, assignment `m[k] = v` inserts/replaces. `none` needs type context. `opt == none` and `opt != none` test only the tag. API signatures: `dopant doc builtin`.
- Structs & enums: `type P { ... }` (separate fields with commas or newlines; construct all fields `P { x: 1, y: 2 }`). `enum E { ... }` (**one variant per line, no commas**; unit, `Tuple(T)`, or `Struct { a: A }`; recursive allowed). Exhaustive `match` arms: `E.V(x) => expr` or `=> { stmts }` (or single `ret`/`err`/`break`/`continue`/assign); patterns are not recursive; unit variants may share an arm `E.A | E.B => expr`. `option[T]` uses `some(v)`/`none`.
- First-class `fun(A): R` and read-only value-capture closures `fun(x: i64): i64 { ret x + n }`.
- Explicit Tier-2 generics: `type Box[T] { v: T }`, `fun id[T](x: T): T { ret x }`. **Always pass `[T]` explicitly** (`Box[str]`, `id[i64](1)`). No inference, traits, generic methods, generic enums, or closures inside generic functions.
- Contracts & `defer`: `pre cond` / `post cond` (`result` = return value) sit between return type and `{`. `defer { expr() }` takes one expression (no unhandled results, `?`, `match`, loops, or branches) at outer function scope and runs LIFO on `ret`/`err`/`?` (not `panic`/`exit`).

## Errors (`!T` & `error`)

- `!T`: `fun load(p: str): !str` succeeds with `ret val` (bare `ret` for `!void`) and fails with `err MyErr.Bad(p)`.
- **`!T` is a return contract only** (including `fun(): !T`). Consume every fallible call immediately via `?`, `? { ... }`, `??`, `match call() { ok(v) => ... err(e) => ... }`, or `ret call()`. No bare calls, `let x = call()`, `!T` fields/params/containers, or `!!T`. No `result[T,E]` type or `ok(x)`/`err(x)` value constructors.
- **Typed error arms & selective recovery**: in `!T` `match`, `err(e: MyError) => ...` binds the concrete error before a catch-all `err(e) => ...` (typed arms alone do not exhaust `!T`). Inline `read(p)? { FileErr.NotFound(_) => "{}" }` recovers named enum variants and propagates the rest.
- `error` is first-class (store, pass, re-raise via `err e`). Construct with `error(x)` (any non-void value; existing error unchanged); lazy `str(e)` (calls receiver `str(): str` if defined, else fallback text). `??` is lazy fallback on `option` or `!T` (`call() ?? default` / `?? ret ...` / `?? panic(...)`).

## Packages, `std/` & Builtins

- Modules: extensionless `import "path/name"` resolves `path/name.dp` or `path/name/` (both = error; same for `std/` and cached dep submodules). Directory modules own immediate selected `.dp` files (no file in two modules). Export with `pub`. File-scope imports may appear anywhere (`dopant fmt` hoists them). `*_windows.dp`/`*_linux.dp`/`*_macos.dp` select OS, `*_posix.dp` selects Linux and macOS.
- CLI arguments come from `std/os` (`os.args()[1..]` excludes executable; there is no global `argv`). Prefer `std/process` for subprocesses (explicit executable path, args exclude argv[0]); `std/fs` for filesystem operations.
- Unsafe native interfaces (`asm`, `extern`, `syscall`, `std/ffi`, `ptr`, `sizeof`/`alignof`/`offsetof`, struct layout & callbacks): see `docs/UNSAFE_FFI.md`.
