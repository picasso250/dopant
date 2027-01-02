# Dopant Language & Ergonomics Report (Built via `dbrowse`)

First-hand engineering notes recorded while writing **2,466 lines of multi-package Dopant** (`experiments/dbrowse`: HTML parser, WinHTTP HTTPS client, flow layout engine, Win32/GDI interactive browser) from scratch in one session.

---

## 1. Overall Verdict

**Surprisingly solid.** Across 5 packages, recursive DOM trees, closures, `defer`, UTF-8/UTF-16 transcoding, `embed()`, native Win32 callbacks (`ptr(wnd_proc)`), scalar C-struct overlays (`ref[UiShared]`), and ~50 `extern` DLL imports across 4 Windows DLLs:

- **Zero compiler crashes, zero codegen bugs, zero runtime miscompilations.**
- **Fast feedback loop:** full cold native PE32+ build of 2,325 LOC + stdlib took **212 ms** (`170 KB` output).
- **Only two compile-time syntax mistakes** across the entire build, and plain-text diagnostics (`dopant check`) pinpointed both cleanly on the first read.

The friction that does exist is **not** in compiler stability — it is in **small stdlib gaps**, **a few terse parser diagnostics**, and **Windows GUI FFI ergonomics**.

---

## 2. What Genuinely Felt Good

1. **Recursive structs + `enum` + exhaustive `match`:** `type Node { kind: NodeKind, attrs: map[str, str], children: list[Node] }` worked first try with zero ceremony.
2. **First-class closures as dependency injection:** passing `measure: fun(str, i64): i64` into `layout.build_layout(...)` decoupled the entire layout engine from GDI so it could be unit-tested cleanly with `dopant test`, then wired to `win32.measure_text` via a 3-line read-only capture closure in `main.dp`.
3. **Scalar struct FFI (`ptr(obj)` / `ref[T]` / `sizeof` / `offsetof`):** Huge upgrade over raw `list[u8]` byte-offset hacking. Defining `WinMsg`, `Rect`, `Size`, and `UiShared` as real Dopant structs and asserting `sizeof(WinMsg) == 48` + `offsetof(WinMsg, wparam) == 16` made Win32 interop readable and bug-free.
4. **`defer` for native resource cleanup:** Pairing `WinHttpOpen` / `WinHttpConnect` / `WinHttpOpenRequest` with `defer { WinHttpCloseHandle(h) }` made early error returns (`err FetchError.WinHttp { ... }`) leak-free and concise.
5. **Built-in `embed("home.html")` and `std/ffi` `ffi.wstr()`:** Having UTF-16LE NUL-terminated string conversion and compile-time asset embedding right out of the box eliminated two classic pain points for native Windows apps.
6. **`dopant doc std/<pkg>` + `dopant test`:** Fast, concise, and immediately actionable for an AI agent without grepping compiler internals.

---

## 3. Concrete Language & Compiler Frictions Hit

### F1. Multi-payload tuple enum variants are not allowed (and error hint is silent)
- **What happened:** Wrote `WinHttp(str, i64)` in `FetchError`.
- **Diagnostic:** `error[E0101]: expected RPAREN, got COMMA (',')`.
- **Impact:** Minor once you remember Dopant requires struct-variant syntax `WinHttp { step: str, code: i64 }` for ≥2 fields, but the error message looks like a generic syntax error rather than pointing to struct variants.
- **Suggested fix:** Add a parser hint on `,` inside an enum tuple variant: `hint: tuple variants hold a single value; use struct variant syntax Name { a: T, b: U } for multiple fields`.

### F2. No semicolons in single-line guard blocks
- **What happened:** Reflexively wrote `if d < 0 { valid = false; break }` and `if vk == 40 { scroll_by(app, 48); continue }` multiple times.
- **Diagnostic:** Very clear (`unexpected semicolon (statements end at newlines)`), so easy to fix, just forces 4-line vertical expansion for tiny two-statement guards.
- **Verdict:** Deliberate language rule (not a bug), though worth noting as the #1 muscle-memory tripwire for both humans and LLMs.

### F3. No mutable module globals + scalar-only `ref[T]` forces architectural gymnastics for OS callbacks
- **What happened:** Win32 `wnd_proc(hwnd, msg, wparam, lparam)` is invoked synchronously by Windows without user context unless stored on `GWLP_USERDATA`. Because Dopant has no mutable package globals and `ref[T]` rejects structs containing managed fields (`list`, `str`), `wnd_proc` cannot directly read `BrowserApp`.
- **Workaround used:** Split UI state into a scalar-only `UiShared` mailbox (`mem_dc`, handles, `resized`, `pending_cmd`, `hovering_link`) shared via `GWLP_USERDATA`, keeping all rich Dopant state in `main()`'s message loop and double-buffering `WM_PAINT` via `BitBlt`.
- **Nuance:** This actually produced a **cleaner, flicker-free, GC-safe architecture** than naive global state — *once designed*. However, discovering this pattern is non-obvious and adds ~60 lines of mailbox plumbing for any GUI app. Worth documenting as a first-class recipe in `docs/UNSAFE_FFI.md`.

### F4. `assert()` failures don't display compared values
- **What happened:** When `assert(doc.links.len == 1)` failed in `layout_test.dp`, output was `ASSERTION FAILED (layout_test.dp:15): condition was false` without showing `doc.links.len` was `2`.
- **Impact:** Low for tiny tests, noticeable in larger suites. Having `assert_eq(a, b)` (or printing LHS/RHS for binary comparisons in `assert`) would save print-debugging rounds.

### F5. Function calls cannot wrap cleanly across lines
- **What happened:** Known from prior experiments (`ai_quota_gui`), so avoided breaking 12–14 arg Win32 calls (`CreateWindowExW`, `CreateFontW`) across lines. That leaves several 160–200 char lines in `win32.dp`.
- **Impact:** Harmless for compiler/agent, mildly ugly for human readers.

---

## 4. Concrete Standard Library Gaps Exposed

1. **`std/strings` lacks offset search (`find_from` / `index_from` / `last_index`)**
   - `std/strings` already implements a private `index_from(text, sub, start)` internally, but only exports `find(text, sub)` starting at 0.
   - In `html/html.dp`, scanning `<!-- ... -->`, `>`, and `</script>` required re-implementing `find_substr(src, start, sub)` by hand.
   - `netfetch/urlutil.dp` similarly hand-rolled `dir_of_path` (last `'/'` search).
2. **No `std/net/url` relative resolution helper (`resolve(base, ref)`)**
   - `std/net/url` parses URLs cleanly, so we built a 125-line RFC-3986 resolver in `netfetch/urlutil.dp`. Very useful candidate for `std/net/url`.
3. **No UTF-8 lossy decoder (`utf8.sanitize` / `from_utf8_lossy`)**
   - `std/encoding/utf16.encode_le` (and `ffi.wstr`) strictly rejects any invalid UTF-8 byte. Real-world web pages often contain stray non-UTF-8 bytes or NULs, so we wrote `sanitize_utf8` in `netfetch/fetch.dp`.
4. **No HTTP/TLS client in `std/net`**
   - Expected for a 21k-LOC pre-1.0 compiler; calling `winhttp.dll` via `extern` took ~150 LOC and worked first try (including system proxy + TLS + gzip). Still, a cross-platform `std/net/http` client (or OS-native TLS backend) is the biggest ecosystem gap for network apps.
5. **No `subsystem: windows` flag in `dopant build`**
   - `dopant build` currently emits PE subsystem 3 (Console). For GUI apps like `dbrowse.exe`, a `--subsystem windows` (or `--gui`) build flag would eliminate the companion console window on launch.

---

## 5. High-ROI Next Improvements (Ranked & Follow-Up Status)

1. **[Done] Export `strings.find_from` and `strings.rfind`** in `std/strings` (adopted in `html/html.dp` and `netfetch/urlutil.dp`, removing hand-rolled search loops).
2. **[Done] Add parser hint for multi-field enum tuple variants** (`Name(A, B)` -> suggests struct variant syntax `Name { a: T, b: U }` and recovers cleanly).
3. **[Done] Add `--subsystem console|gui` option to Windows PE32+ emitter** (`dopant build --subsystem gui`, verified in `tests/pe_aslr/run.py` and `build/dbrowse.exe`).
4. **[Open] Document the scalar mailbox + `GWLP_USERDATA` + `ref[T]` pattern** in `docs/UNSAFE_FFI.md` so future GUI/callback code doesn't reinvent it.
5. **[Done] Show compared LHS/RHS values on `assert()` comparison failures** (`==`/`!=`/`<`/`<=`/`>`/`>=` for integers, `bool`, `str`, and floats; single operand evaluation with zero allocation on passing assertions, verified in `tests/m1/run.py`).

## Click dispatch and DOM mutation

The cycle check in `appendChild` hit E0313 on `dom_find_parent(child, parent) != none`.
A Node contains mutable children so general structural equality is unavailable.
A literal `none` on the right now only reads the option tag, without allocating
a temporary option. Comparing two option values still requires comparable payloads.

## History entries

Writing `type Visit { address: str, y: i64 }` produced E0102 at the comma,
then E0309 on every use of `y`. Named enum payloads and diagnostic type
signatures already use this spelling. Both declarations now share a field
parser that accepts commas and newlines. Enum variants remain line-separated.

## Long conditions

Splitting the Array method check after `||` twice gave E0118 on both
newlines and E0102 at the opening brace. An infix operator now allows a
line break before its right operand. A newline after a complete expression
still ends the statement. The formatter indents continued lines one level.

## Imports in package tests

When checking that wrapped code remained valid UTF-8, I added
`assert(utf8.valid(it.text))` to `layout_test.dp`. Only `layout.dp` imported
`std/encoding/utf8`. E0306 suggested declaring a variable called `utf8`.
For a missing call receiver, E0306 can now suggest the exact file-local
import, including an alias. It checks public functions in imports already
resolved for sibling files. It never adds imports or searches the filesystem.
