# `dbrowse` — Minimal Native Win32 HTML + Basic CSS Browser in Dopant

A standalone native Windows browser written from scratch in **~3.5k lines of Dopant** across 6 packages — **no LLVM, no GCC, no MSVC, no libc, no WebView2/Chromium**.

## Measured Numbers

- **Source size:** ~3,450 LOC production `.dp` across 6 packages (`main.dp`, `html/`, `css/`, `netfetch/`, `layout/`, `win32/`) + 219 LOC unit tests (19/19 passing)
- **Standalone binary:** **`246,784` bytes (~241 KB)** native x86-64 Windows PE32+ (`--subsystem gui`, zero console window)
- **Full build time:** **~250 ms** (`dopant build --subsystem gui -o build/dbrowse.exe experiments/dbrowse/main.dp`)
- **Verified live pages:** `about:home` (embedded via `embed()`), `https://dopant.pages.dev/`, `https://news.ycombinator.com/`, `http://info.cern.ch/hypertext/WWW/TheProject.html`, `https://example.com/`
- **GUI smoke test:** local multi-page fixture passed `WM_MOUSEWHEEL` scroll, rendered link `WM_LBUTTONDOWN` navigation (`Page One` -> `Page Two`), `WM_COMMAND` Back button (`Page Two` -> `Page One`), `WM_CLOSE` clean exit (`DBROWSE_CLOSED`), and GDI handle count stability (`60 -> 60`)

## Architecture: 2-Primitive Layout Kernel

Instead of implementing W3C's overlapping layout modes (`block`, `inline-block`, `float`, `table`, `grid`, margin collapsing), `dbrowse` reduces layout to **two orthogonal primitives** over a uniform Box tree:

1. **Flex Box container** (`row` / `column` / `wrap` / `space-between` / grid-degraded equal columns) — the single container layout model.
2. **Inline text-flow leaf** (ASCII word + CJK per-character wrapping, links, inline highlights) — for leaf text paragraphs.

Pipeline: `DOM -> O(1) Bucket-Indexed CSS -> Unified Box Tree -> Flex/Inline Layout -> Flat Display List -> Double-Buffered Win32 GDI`.

| Package | Responsibility |
| --- | --- |
| `html/` | Tolerant HTML5-subset tokenizer, named + decimal/hex UTF-8 entity decoder, `<style>` preservation, `<script>` skipping, auto-closing DOM tree builder |
| `css/` | `id`/`class`/`tag`/`*` O(1) bucket-indexed CSS parser, `:root` custom properties (`var(--x)`), descendant selectors, specificity sort, inline `style=""`, `#rgb`/`#rrggbb`/`rgb()`/`light-dark()` colors, `px`/`em`/`rem`/`%`/grid-column parsing |
| `netfetch/` | URL normalization, RFC-3986 relative URL resolution, local `file://` reader, native `winhttp.dll` HTTP/HTTPS fetcher (automatic proxy + gzip/deflate + redirect final URL + UTF-8 sanitization) |
| `layout/` | Unified Box tree builder + Flex container layout + Inline leaf wrapper + clickable link hit-testing |
| `win32/` | UTF-16LE Win32 + ClearType GDI renderer, double-buffered offscreen `mem_dc`, scalar-only `UiShared` mailbox via `GWLP_USERDATA` + `ref[UiShared]` |
| `main.dp` | Embedded `about:home`, navigation/history stack, plain-text/Markdown `<pre>` fallback, keyboard shortcuts, `--dump-layout` headless mode |

## Build & Run

From the repository root:

```powershell
# Run all 19 unit tests across html, css, netfetch, layout
.\build\dopant.exe test experiments\dbrowse\html
.\build\dopant.exe test experiments\dbrowse\css
.\build\dopant.exe test experiments\dbrowse\netfetch
.\build\dopant.exe test experiments\dbrowse\layout

# Build standalone Windows GUI executable (~241 KB, ~0.25 s, no console window)
.\build\dopant.exe build --subsystem gui -o build\dbrowse.exe experiments\dbrowse\main.dp

# Launch interactive browser (defaults to embedded about:home)
.\build\dbrowse.exe
.\build\dbrowse.exe https://dopant.pages.dev/
.\build\dbrowse.exe https://news.ycombinator.com/

# Automated GUI smoke test (no physical mouse movement; add --shots to save PNGs)
py -3 experiments\dbrowse\smoke.py --shots
```

## Current Scope & Future Milestones

- **Implemented:** HTML5-subset + `<style>` / `style=""` CSS + Flex/Inline 2-primitive layout + WinHTTP HTTPS + Win32 GUI (`--subsystem gui`).
- **Planned / Not yet implemented:** external `<link rel="stylesheet">` fetching, PNG/JPEG image decoding, and scripting/JS — all designed to slot cleanly into the 4-stage `DOM -> Style -> Box Tree -> Paint` pipeline without adding legacy W3C layout modes.

## Language Ergonomics Log

See [FRICTION.md](FRICTION.md) for the candid, first-hand report of every strength, papercut, and stdlib gap observed while building `dbrowse` (and the 3 compiler/stdlib improvements it directly drove).
