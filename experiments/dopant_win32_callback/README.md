# Qi native Windows callbacks and GDI — Step 2

This experiment verifies the first **real callback into Qi from Windows**. It
extends the Step 1 `STATIC`-class demo, but it registers an independent Win32
window class and uses a Qi-defined `WndProc` instead of a system window procedure.

## Verified in a live Windows desktop session

- `ptr(wnd_proc)` resolves to the actual Qi machine-code entry (`lea rax, [symbol]`),
  not a managed function-value descriptor or a trampoline.
- Win32 calls Qi `wnd_proc(hwnd, message, wparam, lparam)` with four Win64 ABI lanes.
- Qi handles `WM_PAINT` with `BeginPaint` + `Ellipse` + `EndPaint` (GDI).
- Automated `GetPixel` reads a black ellipse outline on the white client area.
- `InvalidateRect` + `UpdateWindow` redraws the ellipse correctly.
- `WM_CLOSE` leads to `WM_DESTROY` / `PostQuitMessage` and process exit code 0.
- No C DLL, C# helper, PowerShell GUI wrapper, Electron, or external GUI framework.

## Reproduce

```powershell
python build.py
.\build\dopant.exe build -o experiments\dopant_win32_callback\wndproc.exe experiments\dopant_win32_callback\wndproc.dp
python experiments\dopant_win32_callback\smoke.py
```

For a callback test that does not create a GUI window:

```powershell
.\build\dopant.exe build -o experiments\dopant_win32_callback\enum_locales.exe experiments\dopant_win32_callback\enum_locales.dp
.\experiments\dopant_win32_callback\enum_locales.exe
```

The runnable GUI executable is still a Windows **console-subsystem** PE image,
so a console window may also appear. The raw `WNDCLASSA` structure is built
from a 72-byte array; this is an intentionally low-level ABI experiment, not
an ergonomic GUI framework. ANSI `A` APIs and 64-bit integer handles remain
potential sources of misuse. We have verified synchronous callbacks on the
original UI/owner thread, **not** cross-thread asynchronous callbacks or
closure-to-FFI conversion. The GUI smoke test opens then closes the window;
it is not intended to run unattended on a noninteractive desktop.

`ptr` is limited to named top-level functions with raw Win64 integer-ABI
signatures. A separate `ptr(str.data)` / `ptr(bytes.data)` form exposes a live
byte buffer's address as `i64` for native structs. These pointers are raw;
Qi does not manage their retention or lifetime across foreign calls.
