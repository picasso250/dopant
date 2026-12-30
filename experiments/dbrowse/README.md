# `dbrowse` — Minimal Native Win32 HTML + CSS + JS Browser in Dopant

A native Windows browser and portable page renderer written in **~7.3k lines of Dopant**. The Windows build runs with **no LLVM, no GCC, no MSVC, no libc, no WebView2/Chromium**.

## Portable runner

The same HTML, CSS, JS, click dispatch and layout code also runs without a
desktop on Windows x64, Linux x64/ARM64 and Apple Silicon. From the repo root:

```sh
./build/dopant build -o build/dbrowse-cli experiments/dbrowse/cli
./build/dbrowse-cli about:home --click btn-inc --click btn-add --width 720 --svg build/home.svg
./build/dbrowse-cli https://example.com/ --svg build/example.svg
python experiments/dbrowse/check_cli.py
```

On Windows use the `.exe` suffix. Pass an absolute local path or a file URL
for local HTML. Clicks target element IDs in order before layout. The static
SVG draws text and shapes with estimated font metrics. It omits images and live links. Both renderers process linked stylesheets
and style blocks in document order, with up to six external stylesheets.
The embedded home and local-only pages need no HTTP client. Remote requests use WinHTTP on Windows and `/usr/bin/curl` on
POSIX. The JS subset is experimental. Use trusted pages only.

## Interaction

The Windows UI follows fragment links, decodes percent-encoded IDs and
restores scroll positions with Alt+Left and Alt+Right. Same-page history
keeps the JS environment alive. Cross-document navigation reloads the page.

Scripts can use template literals, `DOMContentLoaded`, `document.readyState`,
`matches()`, `closest()` and delegated click listeners. A click follows its
original ancestor path even if the handler moves a node. Use `preventDefault()`
or return `false` from `onclick` to cancel link navigation. Use
`stopPropagation()` to stop bubbling.

JS queries and CSS share compound and descendant selectors. A comma-separated
query yields each element once in document order. Array methods include
`map`, `filter`, `reduce`, `some`, `every`, `find` and `findIndex`. Array growth
is bounded by the script step budget. Oversized links and preformatted lines
wrap at UTF-8 boundaries because the viewport only scrolls vertically.

## Original Windows baseline

- **Source size:** **6,962 LOC** production `.dp` across 8 packages (`main.dp`, `html/`, `css/`, `img/`, `netfetch/`, `layout/`, `js/`, `win32/`) + 6-line `com_release.asm` + 421 LOC unit tests (**28/28 passing**)
- **Standalone binary:** **`474,112` bytes (~463 KB)** native x86-64 Windows PE32+ (`--subsystem gui`, zero console window)
- **Full build time:** **~0.26 s** (`dopant build --subsystem gui -o build/dbrowse.exe experiments/dbrowse/main.dp`)
- **Verified live pages:** `about:home` (embedded via `embed()`, with interactive L1 JS sandbox), `https://dopant.pages.dev/` (renders its own PNG screenshots via pure-Dopant PNG decoder), `https://news.ycombinator.com/` (loads external `news.css`), `http://info.cern.ch/hypertext/WWW/TheProject.html`, `https://example.com/`
- **GUI smoke test:** local multi-page fixture passed `WM_MOUSEWHEEL` scroll, rendered link `WM_LBUTTONDOWN` navigation (`Page One` -> `Page Two`), live `<script>` button click DOM/title mutation, `WM_COMMAND` Back button (`Page Two` -> `Page One`), `WM_CLOSE` clean exit (`DBROWSE_CLOSED`), and GDI handle count stability (`32 -> 32`)

## Architecture: 2-Primitive Layout Kernel

Instead of implementing W3C's overlapping layout modes (`block`, `inline-block`, `float`, `table`, `grid`, margin collapsing), `dbrowse` reduces layout to **two orthogonal primitives** over a uniform Box tree:

1. **Flex Box container** (`row` / `column` / `wrap` / `space-between` / grid-degraded equal columns) — the single container layout model.
2. **Inline text-flow leaf** (ASCII word + CJK per-character wrapping, links, inline highlights) — for leaf text paragraphs.

Pipeline: `DOM -> O(1) Bucket-Indexed CSS -> Unified Box Tree -> Flex/Inline Layout -> Flat Display List -> Double-Buffered Win32 GDI`.

| Package | Responsibility |
| --- | --- |
| `html/` | Tolerant HTML5-subset tokenizer, named + decimal/hex UTF-8 entity decoder, `<style>` and `<script>` preservation, auto-closing DOM tree builder |
| `css/` | `id`/`class`/`tag`/`*` O(1) bucket-indexed CSS parser, external `<link rel="stylesheet">` collector, `:root` custom properties (`var(--x)`), descendant selectors, specificity sort, inline `style=""`, colors, lengths, grid-column parsing |
| `img/` | Pure-Dopant PNG decoder (`std/compress/flate`, 8-bit Gray/RGB/Palette/GrayAlpha/RGBA + all 5 scanline filters) + Windows `gdiplus.dll` fallback for JPEG/GIF/BMP with a 6-line `.asm` COM `IUnknown::Release` |
| `netfetch/` | URL normalization, RFC-3986 relative URL resolution, local `file://` reader, native `winhttp.dll` HTTP/HTTPS text & binary (`fetch_bytes`) fetcher (automatic proxy + gzip/deflate + redirect final URL) |
| `layout/` | Unified Box tree builder + Flex container layout + Inline leaf wrapper + aspect-ratio `BoxKind.Image` + clickable link & DOM element hit-testing |
| `js/` | Self-contained pure-Dopant L1 JavaScript interpreter with closures, arrow functions, arrays/objects, `Math`, `JSON`, `fetch`, DOM query/mutation, `style`/`classList`, click event dispatch/bubbling, and step-budget protection |
| `win32/` | UTF-16LE Win32 + ClearType GDI + `HALFTONE` `StretchDIBits` image renderer, double-buffered offscreen `mem_dc`, scalar-only `UiShared` mailbox via `GWLP_USERDATA` + `ref[UiShared]` |
| `main.dp` | Embedded `about:home`, session CSS & image caches, `<script>` execution & event bridge, navigation/history stack, plain-text/Markdown `<pre>` fallback, keyboard shortcuts, `--dump-layout` headless mode |

## Build & Run

From the repository root:

```powershell
# Run unit tests across html, css, img, netfetch, layout, js
.\build\dopant.exe test experiments\dbrowse\html
.\build\dopant.exe test experiments\dbrowse\css
.\build\dopant.exe test experiments\dbrowse\img
.\build\dopant.exe test experiments\dbrowse\netfetch
.\build\dopant.exe test experiments\dbrowse\layout
.\build\dopant.exe test experiments\dbrowse\js

# Build standalone Windows GUI executable (no console window)
.\build\dopant.exe build --subsystem gui -o build\dbrowse.exe experiments\dbrowse\main.dp

# Launch interactive browser (defaults to embedded about:home)
.\build\dbrowse.exe
.\build\dbrowse.exe https://dopant.pages.dev/
.\build\dbrowse.exe https://news.ycombinator.com/

# Automated GUI smoke test (no physical mouse movement; add --shots to save PNGs)
py -3 experiments\dbrowse\smoke.py --shots
```

## Current Scope & Future Milestones

- **Implemented:** HTML5-subset + external `<link rel="stylesheet">` / `<style>` / `style=""` CSS + Flex/Inline 2-primitive layout + pure-Dopant PNG (`std/compress/flate`) & GDI+ JPEG/GIF/BMP decoding + pure-Dopant L1 JavaScript interpreter with DOM/click event bridge + WinHTTP HTTPS + Win32 GUI (`--subsystem gui`).
- **Planned / Not yet implemented:** ES modules / `async`/`await` / full Web APIs, forms/cookies, SVG rendering, and asynchronous background image loading.

## Language Ergonomics Log

See [FRICTION.md](FRICTION.md) for the candid, first-hand report of every strength, papercut, and stdlib gap observed while building `dbrowse` (and the compiler/stdlib improvements it directly drove).
