"""Automated GUI smoke test for dbrowse (no physical mouse movement).

Verifies:
1. Native Win32 window launch and title rendering on local HTML fixture.
2. Non-blank GDI rendering (text + blue link pixels + code block shading).
3. Programmatic WM_MOUSEWHEEL scrolling changes rendered pixels.
4. Programmatic WM_LBUTTONDOWN on a rendered <a> link navigates to page 2.
5. Programmatic WM_COMMAND (Back button) returns to page 1.
6. GDI handle count stays bounded across repaints.
7. Clean WM_CLOSE shutdown (exit 0 + DBROWSE_CLOSED).
8. Optional screenshot capture of live pages (about:home, news.ycombinator.com).
"""

import ctypes
import ctypes.wintypes as wt
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
user32.SetProcessDPIAware()

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
user32.GetGuiResources.argtypes = [wt.HANDLE, wt.DWORD]

CHROME_H = 44
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_LBUTTONDOWN = 0x0201
WM_MOUSEWHEEL = 0x020A
ID_BTN_BACK = 101


def find_hwnd_for_pid(pid: int, timeout: float = 8.0) -> int:
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = []

        def cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd):
                return True
            wpid = wt.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid:
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value:
                    found.append(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        if found:
            return found[0]
        time.sleep(0.1)
    raise RuntimeError(f"No visible window found for PID {pid}")


def get_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def wait_title(hwnd: int, needle: str, timeout: float = 8.0) -> str:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        last = get_title(hwnd)
        if needle in last:
            return last
        time.sleep(0.1)
    raise AssertionError(f"Timed out waiting for title containing {needle!r}; got {last!r}")


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


def capture_window_rgb(hwnd: int):
    rc = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    w, h = rc.right - rc.left, rc.bottom - rc.top
    if w <= 0 or h <= 0:
        raise RuntimeError(f"Invalid client size {w}x{h}")
    hdc = user32.GetDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mem_dc, bmp)
    # PW_CLIENTONLY (1) | PW_RENDERFULLCONTENT (2)
    user32.PrintWindow(hwnd, mem_dc, 3)

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h  # top-down
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0  # BI_RGB
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)

    gdi32.SelectObject(mem_dc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, hdc)
    return w, h, buf.raw


def save_png(path: str, w: int, h: int, bgra: bytes):
    rows = []
    stride = w * 4
    for y in range(h):
        row = bytearray([0])
        base = y * stride
        for x in range(w):
            i = base + x * 4
            row.extend((bgra[i + 2], bgra[i + 1], bgra[i]))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def find_blue_link_pixel(w: int, h: int, bgra: bytes):
    """Locate a solid horizontal blue link underline (immune to 1px ClearType fringes)."""
    stride = w * 4
    for y in range(CHROME_H + 10, h - 30):
        base = y * stride
        run = 0
        for x in range(10, w - 20):
            i = base + x * 4
            b, g, r = bgra[i], bgra[i + 1], bgra[i + 2]
            if b > 160 and r < 90 and b - r > 90:
                run += 1
                if run >= 10:
                    return x - 4, y - 4
            else:
                run = 0
    return None


def find_green_button_pixel(w: int, h: int, bgra: bytes):
    """Locate the solid lime-green (#b7ef48) JS test button."""
    stride = w * 4
    for y in range(CHROME_H + 10, h - 30):
        base = y * stride
        run = 0
        for x in range(10, w - 20):
            i = base + x * 4
            b, g, r = bgra[i], bgra[i + 1], bgra[i + 2]
            if g > 220 and r > 160 and b < 100:
                run += 1
                if run >= 14:
                    return x - 6, y + 4
            else:
                run = 0
    return None


def get_gdi_count(pid: int) -> int:
    hproc = kernel32.OpenProcess(0x0400, False, pid)
    if not hproc:
        return -1
    try:
        return int(user32.GetGuiResources(hproc, 0))
    finally:
        kernel32.CloseHandle(hproc)


def run_interactive_fixture(exe: str):
    with tempfile.TemporaryDirectory(prefix="dbrowse_smoke_") as tmp:
        p1 = os.path.join(tmp, "page1.html")
        p2 = os.path.join(tmp, "page2.html")
        filler = "".join(f"<p>Paragraph {i}: Dopant native Win32 HTML browser scroll verification text 中文排版。</p>" for i in range(40))
        with open(p1, "w", encoding="utf-8") as f:
            f.write(
                "<!doctype html><html><head><title>Page One</title></head><body>"
                "<h1>First Page</h1>"
                '<p>Click <a href="page2.html" onclick="document.title = &quot;Seen&quot;">Go To Second Page</a> right here.</p>'
                "<pre>fun main() {\n    println(\"hello\")\n}</pre>"
                f"{filler}</body></html>"
            )
        with open(p2, "w", encoding="utf-8") as f:
            f.write(
                "<!doctype html><html><head><title>Page Two</title></head><body>"
                "<h1>Second Page Reached!</h1>"
                '<p id="msg">Navigation succeeded. <a href="page1.html">Back to first</a></p>'
                '<div style="display:flex;gap:8px;margin-top:8px"><button id="js-btn" style="background:#b7ef48;padding:10px">Run JS</button></div>'
                '<p><a href="#end%20section">Jump to the end</a></p>'
                f'{filler}<h2 id="end section">At the end</h2>'
                "<script>"
                "let c = 0;"
                "document.getElementById('js-btn').addEventListener('click', () => {"
                "  c++;"
                "  document.getElementById('msg').textContent = 'JS updated DOM #' + c;"
                "  document.title = 'JS Clicked ' + c;"
                "});"
                "</script>"
                "</body></html>"
            )

        url1 = "file:///" + p1.replace("\\", "/")
        proc = subprocess.Popen([exe, url1], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            hwnd = find_hwnd_for_pid(proc.pid)
            t1 = wait_title(hwnd, "Page One")
            time.sleep(0.25)

            w, h, img1 = capture_window_rgb(hwnd)
            blue_pt = find_blue_link_pixel(w, h, img1)
            assert blue_pt is not None, "Expected rendered blue link pixels on Page One"
            gdi_before = get_gdi_count(proc.pid)

            # 1) Scroll down via WM_MOUSEWHEEL and verify pixels change
            wheel_down = ((-120) & 0xFFFF) << 16
            user32.PostMessageW(hwnd, WM_MOUSEWHEEL, wheel_down, 0)
            time.sleep(0.25)
            _, _, img_scrolled = capture_window_rgb(hwnd)
            assert img_scrolled != img1, "Expected WM_MOUSEWHEEL to scroll viewport pixels"

            # Scroll back to top
            wheel_up = (120 & 0xFFFF) << 16
            user32.PostMessageW(hwnd, WM_MOUSEWHEEL, wheel_up, 0)
            time.sleep(0.25)
            _, _, img_top = capture_window_rgb(hwnd)
            blue_pt = find_blue_link_pixel(w, h, img_top)
            assert blue_pt is not None, "Expected blue link pixel visible after scrolling back to top"

            # 2) Click the rendered link via WM_LBUTTONDOWN (no OS cursor hijack)
            lx, ly = blue_pt
            lparam = (ly << 16) | (lx & 0xFFFF)
            user32.PostMessageW(hwnd, WM_LBUTTONDOWN, 1, lparam)
            t2 = wait_title(hwnd, "Page Two")
            time.sleep(0.2)

            # 2b) Click the L1 JS button on Page Two and verify live DOM + title update
            w2, h2, img_p2 = capture_window_rgb(hwnd)
            btn_pt = find_green_button_pixel(w2, h2, img_p2)
            assert btn_pt is not None, "Expected rendered green JS button on Page Two"
            bx, by = btn_pt
            user32.PostMessageW(hwnd, WM_LBUTTONDOWN, 1, (by << 16) | (bx & 0xFFFF))
            t_js = wait_title(hwnd, "JS Clicked 1")
            time.sleep(0.2)
            _, _, img_p2_after = capture_window_rgb(hwnd)
            assert img_p2_after != img_p2, "Expected JS click to mutate DOM and repaint pixels"

            # Same-document navigation must preserve the running script and
            # return to the prior scroll position in both directions.
            anchor = find_blue_link_pixel(w2, h2, img_p2_after)
            assert anchor is not None
            ax, ay = anchor
            user32.PostMessageW(hwnd, WM_LBUTTONDOWN, 1, (ay << 16) | ax)
            time.sleep(0.2)
            _, _, jumped = capture_window_rgb(hwnd)
            assert find_green_button_pixel(w2, h2, jumped) is None, "anchor did not scroll"
            for vk, at_top in [(37, True), (39, False), (37, True)]:
                user32.PostMessageW(hwnd, 0x0104, vk, 1 << 29)  # WM_SYSKEYDOWN + Alt
                time.sleep(0.2)
                _, _, restored = capture_window_rgb(hwnd)
                assert (find_green_button_pixel(w2, h2, restored) is not None) == at_top
            user32.PostMessageW(hwnd, WM_LBUTTONDOWN, 1, (by << 16) | bx)
            wait_title(hwnd, "JS Clicked 2")

            # 3) Click Back button via WM_COMMAND
            user32.PostMessageW(hwnd, WM_COMMAND, ID_BTN_BACK, 0)
            t3 = wait_title(hwnd, "Page One")

            gdi_after = get_gdi_count(proc.pid)
            assert gdi_after - gdi_before < 20, f"Unexpected GDI handle growth: {gdi_before} -> {gdi_after}"

            # 4) Clean close
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            out, err = proc.communicate(timeout=5)
            assert proc.returncode == 0, f"Non-zero exit {proc.returncode}: {err}"
            assert "DBROWSE_CLOSED" in out, f"Missing DBROWSE_CLOSED marker; stdout={out!r}"
            print(f"SMOKE_PASS: title1={t1!r}, clicked={blue_pt} -> {t2!r}, js_btn={btn_pt} -> {t_js!r}, back -> {t3!r}, gdi={gdi_before}->{gdi_after}")
        finally:
            if proc.poll() is None:
                proc.kill()


def capture_live_shot(exe: str, url: str, expected_title: str, out_png: str):
    proc = subprocess.Popen([exe, url], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        hwnd = find_hwnd_for_pid(proc.pid)
        title = wait_title(hwnd, expected_title, timeout=15.0)
        time.sleep(0.3)
        w, h, bgra = capture_window_rgb(hwnd)
        save_png(out_png, w, h, bgra)
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        proc.communicate(timeout=5)
        print(f"SHOT_OK: {url} ({w}x{h}, title={title!r}) -> {out_png}")
    finally:
        if proc.poll() is None:
            proc.kill()


if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    exe = os.path.join(root, "build", "dbrowse.exe")
    run_interactive_fixture(exe)
    if "--shots" in sys.argv:
        shot_dir = os.path.join(root, "build", "dbrowse_shots")
        os.makedirs(shot_dir, exist_ok=True)
        capture_live_shot(exe, "about:home", "Minimal Native", os.path.join(shot_dir, "home.png"))
        capture_live_shot(exe, "https://news.ycombinator.com/", "Hacker News", os.path.join(shot_dir, "hn.png"))
        capture_live_shot(exe, "https://dopant.pages.dev/", "Dopant", os.path.join(shot_dir, "dopant.png"))
