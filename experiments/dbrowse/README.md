# `dbrowse` — Minimal Native Win32 HTML Browser in Dopant

A standalone, HTML-only native Windows browser written from scratch in **2,325 lines of Dopant** across 5 packages — **no LLVM, no GCC, no MSVC, no libc, no WebView2/Chromium**.

## Measured Numbers

- **Source size:** 2,325 LOC production `.dp` across 5 packages (`main.dp`, `html/`, `netfetch/`, `layout/`, `win32/`) + 141 LOC unit tests (14/14 passing)
- **Standalone binary:** **`170,496` bytes (~166.5 KB)** native x86-64 Windows PE32+ (`build/dbrowse.exe`)
- **Full build time:** **~212 ms** (`dopant build -o build/dbrowse.exe experiments/dbrowse/main.dp`)
- **Verified live pages:** `about:home` (embedded via `embed()`), `http://info.cern.ch/hypertext/WWW/TheProject.html`, `https://example.com/`, `https://news.ycombinator.com/`, `https://dopant.pages.dev/`
- **GUI smoke test:** local multi-page fixture passed `WM_MOUSEWHEEL` scroll, rendered link `WM_LBUTTONDOWN` navigation (`Page One` -> `Page Two`), `WM_COMMAND` Back button (`Page Two` -> `Page One`), `WM_CLOSE` clean exit (`DBROWSE_CLOSED`), and GDI handle count stability (`62 -> 62`)

## Architecture

| Package | LOC | Responsibility |
| --- | --- | --- |
| `html/` | 454 | Tolerant HTML5-subset tokenizer, named + decimal/hex UTF-8 entity decoder, raw-text skipping (`<script>`/`<style>`), auto-closing DOM tree builder |
| `netfetch/` | 364 | URL normalization, RFC-3986 relative URL resolution, local `file://` reader, native `winhttp.dll` HTTP/HTTPS fetcher (automatic proxy + gzip/deflate + redirect final URL + UTF-8 sanitization) |
| `layout/` | 583 | Pure flow layout engine with abstract `fun(str, i64): i64` text measurer, ASCII word + CJK per-character wrapping, `<pre>` / `<blockquote>` / lists / headings / tables, clickable link hit-testing |
| `win32/` | 557 | UTF-16LE Win32 + ClearType GDI renderer, double-buffered offscreen `mem_dc`, scalar-only `UiShared` mailbox via `GWLP_USERDATA` + `ref[UiShared]` (zero GC-managed references inside `wnd_proc`) |
| `main.dp` | 367 | Embedded `about:home`, navigation/history stack, plain-text/Markdown `<pre>` fallback, keyboard shortcuts, `--dump-layout` headless mode |

## Build & Run

From the repository root:

```powershell
# Run all unit tests (14 tests across html, netfetch, layout)
.\build\dopant.exe test experiments\dbrowse\html
.\build\dopant.exe test experiments\dbrowse\netfetch
.\build\dopant.exe test experiments\dbrowse\layout

# Build standalone Windows GUI executable (~166 KB, ~0.2 s, no console window)
.\build\dopant.exe build --subsystem gui -o build\dbrowse.exe experiments\dbrowse\main.dp

# Launch interactive browser (defaults to embedded about:home)
.\build\dbrowse.exe
.\build\dbrowse.exe https://news.ycombinator.com/

# Headless layout inspection
.\build\dopant.exe run experiments\dbrowse\main.dp -- --dump-layout https://dopant.pages.dev/

# Automated GUI smoke test (no physical mouse movement; add --shots to save PNGs)
py -3 experiments\dbrowse\smoke.py --shots
```

## Scope & Honest Limitations (v1)

- **HTML-only**: no CSS cascade/Flex/Grid, no JavaScript, no image decoding (`<img>` renders `[alt]` text), no forms/cookies.
- **Windows x86-64 only**: uses `winhttp.dll`, `user32.dll`, `gdi32.dll`, `kernel32.dll`.
- **Synchronous fetch**: loading a slow remote page blocks the UI thread briefly until WinHTTP completes (with 8–15 s timeouts).
- **No console window with `--subsystem gui`**: `dopant build --subsystem gui` emits PE subsystem 2 (`WINDOWS_GUI`), eliminating the companion console window on Explorer launch (added as a direct follow-up from this experiment).

## Language Ergonomics Log

See [FRICTION.md](FRICTION.md) for the candid, first-hand report of every strength, papercut, and stdlib gap observed while building `dbrowse`.
