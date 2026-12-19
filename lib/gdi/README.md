# lib/gdi

Thin Windows x64 helpers over lib/win32. No widgets, layout, theme, event
loop, hidden initialization, or GDI+ dependency.

- rgb produces a Win32 COLORREF from 8-bit channels.
- fill draws a solid rectangle (exclusive right/bottom) and releases its brush.
- buffer borrows a reference DC and creates an owned compatible DC and bitmap.
- Buffer.blit copies the whole buffer to a borrowed destination DC.
- Buffer.close restores/destroys the DC and releases the bitmap; repeated close
  is harmless. Check its bool result. Do not use the DC after close, copy
  ownership, or leave caller-owned fonts/pens selected into the buffer.
- All drawing coordinates are physical pixels. Callers handle DPI, text,
  painting policy, event loops and window state themselves.

Tests: build/dopant.exe test lib/gdi
Real-window smoke: build/dopant.exe build -o build/gui-smoke.exe experiments/gui_smoke
Then python experiments/gui_smoke/smoke.py build/gui-smoke.exe.
