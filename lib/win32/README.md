# lib/win32

A deliberately small, x86-64 Windows SDK binding used by lib/gdi and
qi-win-shell. Import by relative path, e.g. import "../win32". Not std.
No window framework, hidden initialization, or resource ownership policy.

- Public externs use the original Win32 names. Pointers, handles and
  pointer-sized integer values are i64. Signed 32-bit results use i32;
  the currently supported native scalar ABI uses i64 argument slots
  for narrower integer SDK parameters (only the documented low bits
  are meaningful). This is not a complete Win32 binding.
- Raw APIs retain native error conventions and resource ownership.
  Check return values; restore selected GDI objects before deletion.
- Scalar structs are native x64 payloads, not C-style by-value aggregates.
  Use ptr(record) and keep the record/buffer alive for synchronous calls.
  POINT/RECT members are flattened; PAINTSTRUCT reserves 32 bytes inline.
  Layout assertions are checked against Windows SDK 10.0.26100.0.
- ImmDisableIME is available but never called automatically. It changes
  IME behavior for the calling process/thread, so callers must opt in.
- GDI declarations are low-level bindings, not a drawing library.
  Higher-level GDI ownership/drawing abstractions belong in a separate
  library when needed.

Test on an interactive Windows x64 machine:
  build/dopant.exe test lib/win32
  build/dopant.exe test lib/gdi
  build/dopant.exe build -o build/gui-smoke.exe experiments/gui_smoke
  python experiments/gui_smoke/smoke.py build/gui-smoke.exe
