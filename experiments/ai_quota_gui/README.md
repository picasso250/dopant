# Qi GUI / Step 1 — 2026-12-05

**Primary goal:** observe Qi programming experience, not to ship a full GUI.

## Result: PARTIAL — build and synthetic close pass; real click acceptance failed (user report)

Qi builds an independent Windows PE executable that:
- imports user32.dll and kernel32.dll with Qi extern;
- calls 12-argument CreateWindowExA with the built-in Windows STATIC class;
- shows a native titled window and runs a Qi-written PeekMessageA / TranslateMessage / DispatchMessageA event pump;
- watches IsWindow(hwnd) and exits the Qi for loop when the default Windows window procedure destroys the window on WM_CLOSE.

This deliberately uses **Windows' existing STATIC window procedure**. There is **no Qi callback / custom WndProc** yet. It is a native window but not a fully custom window class.

step1.dp: 38 lines, step1.exe: 15,360 bytes; dopant check: passes; dopant build: passes. Only Qi source + existing Qi compiler; no C shim, WPF, Electron or PowerShell in the GUI executable. PowerShell was used only to drive the external smoke test.

## Run

From repo root, in PowerShell:

    .\build\dopant.exe check --error-format=json experiments\ai_quota_gui\step1.dp
    .\build\dopant.exe build -o experiments\ai_quota_gui\step1.exe experiments\ai_quota_gui\step1.dp
    .\experiments\ai_quota_gui\step1.exe

Close the AI Quota - Qi Step 1 window. On normal close, the Qi program prints: Step 1: window closed, Qi process exiting

## Actual problems encountered, in order

1. Initial compile emitted 8 diagnostics from **three underlying mistakes**:
   - Broke the 12-parameter CreateWindowExA call across two lines. Qi's statement-line grammar did not accept it. Report included E0118, E0101, E0102, and cascading "expects 12 args, got 5".
   - Wrote while twice out of C/Python habit. Qi explicitly removed while and the compiler supplied a constructive E0114 hint to use for.
   - Wrote for i < 64 without let i = 0 first, generating a straightforward undefined-variable diagnostic. Replaced the allocation loop with list_fill(64, u8(0)).
2. After those fixes, Qi passed check and built the EXE without changing any compiler/runtime code. Its 12-argument DLL call, including arguments on the Win64 stack, worked at runtime.
3. IsWindow + built-in STATIC class was an expedient workaround for not yet having demonstrated a Qi WndProc callback. This does not prove custom event handling or custom drawing works.
4. The EXE's PE optional header currently specifies **subsystem 3 (console)**, rather than subsystem 2 (GUI). Direct launch can show a console as well as the GUI window.
5. All raw Win32 handles, strings, sizes, and constants are i64 calls / magic values. The type checker cannot protect us against a wrong HWND/flag/buffer. MSG was passed as list[u8] 64-byte storage (Win64 MSG is 48 bytes); this works but is error-prone manual ABI layout.
6. The A-suffixed Win32 APIs use ANSI codepage; window title stays ASCII. Unicode / UTF-16 is not solved in Step 1.

## Important correction — human click is not equivalent to synthetic WM_CLOSE

The user reports that clicking the real window close button did **not** exit the application. Earlier, an automated test successfully posted WM_CLOSE and observed process exit 0, and a subsequent UI Automation WindowPattern.Close also terminated the process. These tests are different events/paths from a verified physical mouse click, and do **not** invalidate the user's observation. We have not reproduced the precise click behavior or established the root cause.

Therefore, earlier unconditional "Step 1 PASS" is **withdrawn for human-interaction acceptance**. Keep build/ABI/window creation/synthetic close as verified sub-results only. GUI close via physical interaction: **user-reported failure, open investigation**.

AI ergonomics observation: Qi currently lacks a documented, convenient native callback / window-procedure pattern. The assistant bypassed the normal Win32 WndProc + WM_DESTROY/WM_QUIT architecture by using a built-in STATIC class and polling IsWindow. That path makes success harder to validate and likely contributed to premature confidence, but it is not proof that this specific click failure is a Qi compiler bug. The user's instruction to be deliberately adventurous is another confounding variable.

## Qi experience, preliminary

- **Positive:** existing direct PE/DLL FFI works, including 12 ABI arguments; fast check and build; usable diagnostics for while and undefined variables; explicit for-loops and list_fill were simple after looking up the 2k-token spec; small executable.
- **Friction:** line-break behavior inside calls was surprising; Win32 API surfaces as untyped i64 in Qi and cannot encode ownership or pointer validity; native callbacks and GUI PE subsystem remain untested/unsupported by this experiment.
- **Important separation:** C ABI's verbose Win32 calls and MSG allocation are Windows API complexity; Qi's line-based grammar and all-i64 extern interface are language/interface ergonomics. Do not infer "Qi is bad at GUI" from Step 1 alone.
- **Stop point:** Step 1 succeeded. Before pursuing animation, Step 2 should try basic GDI drawing from Qi. If custom WndProc becomes unavoidable, isolate that blocker and only then decide whether a narrow runtime primitive or shim is warranted.

Do not run GUI interactively in CI; it waits for a human close event.

## Step 1 callback rewrite — 2026-12-05, new Qi capability

New file: step1_callback.dp, compiled with current HEAD aa475ca (raw top-level Win64 function addresses added in d974e1a).
- Uses ptr(wnd_proc) as an actual Windows WNDCLASSA callback, no C shim, no built-in STATIC class.
- Qi itself handles WM_CLOSE -> DestroyWindow, WM_DESTROY -> PostQuitMessage, and GetMessageA loop -> process exit.
- First-pass dopant check + dopant build succeeded. The generated executable is 16,384 bytes.
- Existing independent experiments/dopant_win32_callback/smoke.py passed GDI drawing, repaint, native callback, WM_CLOSE, and exit code 0.

**A/B window caption hit test, twice:** old STATIC demo returned -1 (HTTRANSPARENT) at the close-button coordinates and stayed alive after pointer input. New Qi callback window returned 20 (HTCLOSE) and exited successfully (code 0, QI_DIRECT_CALLBACK_CLOSED) both times following injected pointer down/up at the caption close zone. This aligns with the user's earlier observation, but is a test of simulated physical pointer input rather than a personal hand-click.

**Safety:** automated tests briefly moved the shared OS mouse and interfered with the user's active mouse. The user noticed. We stopped and changed click_compare.py to require the explicit --allow-mouse opt-in; never run it by default again. Prefer headless window message tests or ask before any pointer injection. Original window-code lesson: choosing an unsuitable class to avoid callbacks can produce a GUI that appears correct but fails real interaction; Qi now offers the missing ptr(fn) primitive so there is no need for this workaround.

Previous Step 1 source and disputed test result are kept unchanged as a control group.

## Step 2 — four static vessels drawn by pure Qi GDI (2026-12-05)

**Scope:** Qi creates the native window, uses a real top-level WndProc via ptr(wnd_proc), and paints four solid-color ellipses with text. AGY is deliberately the largest. No quotas, no animation, no wave-shaped fill yet. This is a language-ergonomics experiment rather than a production UI.

**Concrete artifacts:**
- step2_bubbles.dp — 143 lines; 24 native extern declarations, 7 Dopant functions.
- step2_bubbles.exe — 20,480 bytes.
- smoke_step2.py — external-only test harness; it uses ctypes to inspect the Qi process belonging to the spawned PID. It does not implement the GUI or move the real mouse.

**Observed outcomes:**
- First dopant check: [], exit 0; first dopant build: success. No compiler/runtime changes.
- A real desktop window appeared with all four shapes and visible English labels. GDI paint draws distinguishable colors at four sampled points.
- Repainted 32 times with InvalidateRect + UpdateWindow; all four pixel samples stable. GDI resource count was 7 before / 7 after in one run and 13 before / 14 after in a later run. The test allows a small drift; these samples do not show a substantial leak, but cannot prove perfect resource cleanup (some GDI resources initialize lazily).
- The spawned window was closed with programmatic WM_CLOSE; it exited code 0 and printed QI_STEP2_CLOSED.
- Important test-harness false negative: the first smoke script used FindWindow by title/class and inadvertently selected the older preview process. It reported a close timeout and GDI handles=0 for the new process. This was a test authoring error, not a Qi compile/runtime bug. Corrected by enumerating windows and matching owning PID before further verification.

**Ergonomics evidence, separated by cause:**
1. **Positive language feature:** ptr(wnd_proc) changed the architecture from an unsafe STATIC-window shortcut to conventional WndProc/WM_PAINT/WM_DESTROY. The Qi program built first try. Native callback, 14-parameter CreateFontA, object dispatch and Win64 ABI all work.
2. **Qi FFI surface / standard library gap:** GDI needs 24 handwritten declarations; types are largely raw i64, so the compiler cannot distinguish brush, pen, window, device context, pointer or flags. Structs WNDCLASSA (72 bytes), PAINTSTRUCT (80 allocated), MSG (64 allocated) need manual byte buffers and offsets. Native handle ownership requires manual SelectObject/restore/DeleteObject. This makes the working code much more verbose than the visual layout.
3. **Windows/GDI intrinsic cost:** raw handles, painting lifecycle, COLORREF BGR ordering, callbacks and clipping/antialiasing limitations are Win32 API facts, not automatically Qi language failures. The lack of a Qi wrapper is a practical library ergonomics gap.
4. **Layout/UI drawback:** fixed device coordinates; the Windows DPI-scaled client rectangle was larger than the assumed design canvas, leaving unused white space. DPI, resizing, font metrics, Unicode and anti-aliasing remain unaddressed. The current display is deliberately flat colored circles, not the user's fluid blob mockup.
5. **Testing/agent drawback:** correct instrumentation matters at least as much as compiler success. The initial PID mix-up would have led to a false language diagnosis, had we not inspected its 0 GDI-handle anomaly. This should remain in the experiment log, not be erased.

**Provisional judgment:** Step 2 is technically successful, and the Qi code compiler experience was unusually smooth. The strongest friction today is low-level FFI ergonomics, not syntax. It is premature to call Qi unsuitable for native GUI. Do not conflate the Python-only smoke tester with the Qi GUI implementation.

**Suggested future Step 3:** try one liquid-level fill clipped to AGY's ellipse, then evaluate clipping, object lifetimes and effort before adding animation or external data. Avoid changing the compiler merely to avoid an inherently verbose Windows API.

## Explicit C-string improvement (after Step 2)

Added pure-Qi `std/ffi` with `ffi.cstr(s): !list[u8]`. It copies the bytes, rejects interior NUL, and appends one trailing zero. The caller must retain the list while any synchronous foreign call reads `.data`; the allocation is not an ABI-owned/pinned C string and must not be retained by external code. Updated Step 2 class name, title and font name to use the helper. Three focused unit tests pass, and the new `step2_cstr.exe` passed four color pixel checks, 32 repaints, and native WM_CLOSE / exit 0. The change affects correctness at the FFI boundary, not code size meaningfully. Win32 `A` functions still decode using the active Windows ANSI code page; this helper does not solve UTF-16 / `W` APIs.

## Step 3 — AGY liquid level with ellipse clipping (2026-12-05)

Primary experiment: native compositing ergonomics in Qi. Secondary: 65%-filled green AGY vessel, still a DEMO and not a real quota value. No GC/lifetime stress test was requested; caller owns ffi.cstr() buffers.

**Artifacts and scope:** step3_liquid.dp contains 182 Qi lines / 29 extern declarations and builds a 24,064-byte Win64 executable. Step 2 contains 144 lines / 24 externs (22,528-byte EXE with std/ffi). Incremental cost: +38 Qi lines and +5 externs for the first liquid-filled ellipse. Independent external tests are smoke_step3.py and gdi_stress.py. Neither moves the user's mouse.

**Implementation:** Draw pale ellipse with border; create an inset CreateEllipticRgn; save device context; select clip; select green brush; draw a partial-height PatBlt (PATCOPY); restore context; delete brush and region; label AGY and 65% DEMO. Original three satellite circles and native Qi Win32 callback remain.

**Results:** First dopant check: [] (zero diagnostics); first dopant build succeeded. Real screenshot showed green liquid below pale region and retained outline. Seven GetPixel samples passed including liquid, air, outside the vessel, and three satellites. 1,024 WM_PAINT repaints produced stable colors. Programmatic WM_CLOSE closed the window with exit 0 and QI_STEP3_CLOSED; this is not a human-mouse-click claim.

**Important controlled test:** An initially strict test flagged GDI resource handles growing during early repaint (7 -> 14 -> 42). Instead of attributing this to Step 3, we ran identical instrumentation against Step 2. Both versions had exactly the same trajectory across 0/16/32/64/128/256/512/1024 repaints: 5,7,7,7,14,42,42,42. The handle count plateaued. This is compatible with lazy GDI resource initialization/caches, not evidence for continued growth caused by the new clipping. Test now compares counts after 512 and 1,024 repaints.

**Actual developer experience:** Qi syntax and callback were comfortable, no compiler changes needed. Biggest friction was 5 additional handwritten FFI declarations and SaveDC/SelectClipRgn/SelectObject/RestoreDC/DeleteObject state+resource discipline. These calls are Win32 GDI complexity; the lack of a reusable Qi wrapper is an ecosystem gap. Geometry still uses hard-coded pixels, ANSI text, no DPI scaling, animation, data parsing or curved blob outline. No reason yet to add new syntax: try a tiny library once another use case needs the same operations.

**Testing lesson:** Always identify the correct process/window by PID and compare to an existing baseline before concluding that Qi caused a failure.


## Step 4 — native Qi reads the real ai-quota CLI, parses JSON and updates GUI (2026-12-05)

**Goal:** test process launch, stdout capture, JSON decoding and window updates as a Qi developer-experience experiment. This is separate from the older production PowerShell/WPF quota GUI; no changes to its implementation or CLI.

**Implementation files:**
- step4_live.dp — 224 Qi lines, 30 extern declarations; native Qi Win32 WndProc and GDI paint, click-to-refresh handler, labels and liquid.
- proc/proc_windows.dp — 137 Qi lines, 10 extern declarations: a Windows-only native synchronous subprocess stdout capture experiment using CreatePipe, SetHandleInformation, CreateProcessA (STARTUPINFOA manual layout, STARTF_USESTDHANDLES), ReadFile, CloseHandle, WaitForSingleObject, GetExitCodeProcess. No shell helper and no model calls. Command is the local node.exe executing the existing ai-quota/cli.js json.
- quota/quota_windows.dp — 158 Qi lines: uses existing std/encoding/json parser, extracts meaningful AGY/Codex/Gemini percentages and raw WorkBuddy credits, stores the last successfully decoded JSON snapshot in LOCALAPPDATA/ai-quota/qi-gui-snapshot.json; accepts an isolated snapshot path through QI_GUI_QUOTA_SNAPSHOT for tests.
- probe/main_windows.dp and probe/quota_probe_windows.dp — standalone Qt-free native capture and parsing probes.
- smoke_step4.py — external black-box tests (PID-bound HWND selection, GetPixel, WM_PAINT, WM_LBUTTONUP, WM_CLOSE). Python only tests native GUI; the app implementation is entirely Qi. Test uses a temporary snapshot file and never modifies the user's real snapshot or moves the cursor.

**Measured results:**
- Native capture first Qi check and build passed. Captured 2,945 bytes from a real ai-quota json command and decoded two AGY groups and two Codex windows.
- Qi quota probe decoded AGY lowest weekly bucket 0%, Codex weekly 62% (stale local snapshot), Gemini weekly 83% (browser-cached), WorkBuddy 156.16 credits (browser-cached). This is not equivalent to all AGY models being exhausted: the Claude/GPT weekly group was separately 78.8%. For AGY liquid, the experiment explicitly uses the *lowest valid weekly group*, not an aggregate.
- Step 4 combined GUI app compiled to 114,176 bytes. One real Qi compile integration failure exposed cross-package duplicate extern GetLastError; solved for the experiment by keeping that extern in proc and exposing a tiny public wrapper. Do not attribute the original failure to Win32. Other Qi check/build steps passed after the fix; compiler source was not modified.
- Black-box GUI test proved real AGY 0% produces the pale "empty" color. An *isolated fixture* with AGY weekly set to 80% produces the green filled color; then a WM_LBUTTONUP message makes the *Qi GUI itself* rerun the real CLI, parse and save the refreshed JSON, reverting the color to real 0%. All within a separate temp snapshot; actual local quota/cache not overwritten.
- 80 repeated JSON-read + GDI paint cycles took 0.101-0.105 s in observed runs (~1.3 ms/cycle; not a broad benchmark).
- Programmatic WM_CLOSE exited with code 0 and printed QI_STEP4_CLOSED.
- Real Win10 screenshot inspected: data-labelled bubbles (AGY 0% MIN WEEKLY, Codex 62%, Gemini 83%, WorkBuddy 156.16 cr), no static 65% placeholder. Window height was increased to avoid DPI-clipped footer.

**Explicit scope/semantics:** No paid model invocation or private quota endpoints; existing CLI still reads local session metadata, official agy usage with its 10-min cache, and the already-open browser-visible account pages or last-known cached snapshots. Codex is local-session snapshot and can be stale; Gemini/WorkBuddy may be browser-cached and are not claimed live. WorkBuddy credits are NOT turned into a percentage using the page's displayed denominator. The GUI starts instantly using the most recent saved JSON, and a click inside the window synchronously captures a new CLI JSON output. When capture fails, it retains the previous snapshot and sets a failure title.

**Qi ergonomics and remaining risks:**
1. Qi std/encoding/json is an effective, fully Qi-native general-purpose parser; it had no difficulties with the source schema.
2. The std/os.run_unchecked(path) API has neither argv nor stdout capture. 137 lines of raw Windows pipe/process code for this task is the dominant *real* developer experience gap. A small cross-platform std/os run-with-args/capture abstraction would address it better than syntax changes.
3. Cross-package duplicate extern function names cause an error even when both refer to the same DLL API, making raw FFI packages harder to compose. Solving it requires either dedicated binding modules or compiler-level duplicate extern normalization; do not reflexively change semantics without designing compatibility.
4. Using a synchronous pipe read directly in the WM_LBUTTONUP callback blocks UI interaction while the CLI works. There is no robust asynchronous refresh, cancellation or timeout for a hung child while ReadFile blocks. This remains a deliberate prototype restriction, not production-ready responsiveness.
5. The executable remains Windows console-subsystem, uses ANSI Win32 A APIs, manual Win64 structure layouts and hard-coded GDI pixel coordinates, and needs further care for Unicode, DPI and native handle resource safety.
6. Most source growth is backend code rather than actual UI drawing. Comparing GUI Step 3 (182 LOC) with Step 4 (224 LOC) alone would conceal the 137-line process layer + 158-line JSON/snapshot adapter. There is no evidence these limitations require new Qi keywords.

**Follow-up suggestion:** Stop GUI scope here until language-design decision. If evolving Qi, prototype a tiny std/os capture API and measure whether it reduces application code and agent work. Do not auto-refresh on a timer or claim background monitoring.
