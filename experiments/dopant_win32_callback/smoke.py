"""Native Win32 smoke: Qi callback, GDI pixels, repaint and clean close."""
from __future__ import annotations
import ctypes as C
import os
from pathlib import Path
import subprocess
import sys
import time

if os.name != "nt":
    print("SKIP: Windows-only native callback smoke")
    sys.exit(0)

user = C.WinDLL("user32", use_last_error=True)
gdi = C.WinDLL("gdi32", use_last_error=True)
PTR = C.c_void_p
UINT = C.c_uint
DWORD = C.c_ulong
CALLBACK = C.WINFUNCTYPE(C.c_int, PTR, PTR)
user.EnumWindows.argtypes = [CALLBACK, PTR]
user.EnumWindows.restype = C.c_int
user.GetWindowThreadProcessId.argtypes = [PTR, C.POINTER(DWORD)]
user.GetWindowThreadProcessId.restype = DWORD
user.GetWindowTextW.argtypes = [PTR, C.c_wchar_p, C.c_int]
user.GetWindowTextW.restype = C.c_int
user.IsWindowVisible.argtypes = [PTR]
user.IsWindowVisible.restype = C.c_int
user.GetDC.argtypes = [PTR]
user.GetDC.restype = PTR
user.ReleaseDC.argtypes = [PTR, PTR]
user.ReleaseDC.restype = C.c_int
user.InvalidateRect.argtypes = [PTR, PTR, C.c_int]
user.InvalidateRect.restype = C.c_int
user.UpdateWindow.argtypes = [PTR]
user.UpdateWindow.restype = C.c_int
user.SendMessageW.argtypes = [PTR, UINT, PTR, PTR]
user.SendMessageW.restype = C.c_ssize_t
gdi.GetPixel.argtypes = [PTR, C.c_int, C.c_int]
gdi.GetPixel.restype = DWORD


def find_window(pid: int) -> int:
    found: list[int] = []
    @CALLBACK
    def visitor(hwnd, unused):
        other = DWORD(0)
        user.GetWindowThreadProcessId(hwnd, C.byref(other))
        if other.value == pid and user.IsWindowVisible(hwnd):
            found.append(hwnd)
        return 1
    assert user.EnumWindows(visitor, None)
    return found[0] if found else 0


def title_of(hwnd: int) -> str:
    buffer = C.create_unicode_buffer(256)
    user.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def sample_oval(hwnd: int) -> tuple[int, int, int]:
    dc = user.GetDC(hwnd)
    assert dc, "GetDC returned null"
    try:
        background = gdi.GetPixel(dc, 20, 20)
        # Ellipse's top edge is near x=290, y=65; allow raster rounding.
        pixels = [gdi.GetPixel(dc, x, y)
                  for x in range(270, 310, 2) for y in range(64, 76)]
        different = sum(p != background and p != 0xFFFFFFFF for p in pixels)
        dark = sum(p < 0x808080 for p in pixels)
        return background, different, dark
    finally:
        user.ReleaseDC(hwnd, dc)


def main():
    exe = Path(__file__).with_name("wndproc.exe")
    with subprocess.Popen([str(exe)], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        hwnd = 0
        try:
            for _ in range(70):
                if proc.poll() is not None:
                    break
                hwnd = find_window(proc.pid)
                if hwnd and "WM_PAINT OK" in title_of(hwnd):
                    break
                time.sleep(.1)
            assert hwnd, f"Qi window absent (process return={proc.poll()})"
            assert "WM_PAINT OK" in title_of(hwnd), f"Paint callback not confirmed: {title_of(hwnd)}"
            before = sample_oval(hwnd)
            print(f"PASS Qi WndProc callback: hwnd={hwnd}, title={title_of(hwnd)!r}")
            print(f"GDI first paint: background={before[0]:#x}, differing={before[1]}, dark={before[2]}")
            assert before[1] > 0 and before[2] > 0, "ellipse outline not drawn"
            assert user.InvalidateRect(hwnd, None, 1), "InvalidateRect failed"
            user.UpdateWindow(hwnd)
            after = sample_oval(hwnd)
            print(f"GDI redraw: background={after[0]:#x}, differing={after[1]}, dark={after[2]}")
            assert after[1] > 0 and after[2] > 0, "ellipse outline missing after repaint"
            user.SendMessageW(hwnd, 0x0010, None, None)  # WM_CLOSE
            stdout, stderr = proc.communicate(timeout=5)
            print(f"EXIT {proc.returncode}, stdout={stdout!r}, stderr={stderr!r}")
            assert proc.returncode == 0, "Qi exited abnormally"
            assert b"QI_WIN32_CALLBACK_OK" in stdout, "Qi main did not complete message loop"
            print("PASS real Qi WndProc + WM_PAINT GDI ellipse + repaint + WM_CLOSE")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate(timeout=3)


if __name__ == "__main__":
    main()
