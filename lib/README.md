# Non-`std` Qi packages (`lib/`)

`lib/` holds ordinary folder-as-package Qi libraries that sit outside the
shipped `std/` namespace (either experimental networking/HTTP layers or
compiler-adjacent tools). Import them by relative path or vendor them.

- `lib/http/`: pure-Qi localhost HTTP/1.1 GET/HEAD/POST server (`serve` and
  experimental `serve_cooperative`).
- `lib/netpoll/`: experimental nonblocking TCP readiness polling on Windows and
  Linux.
- `lib/coophttp/`: controlled callback-reuse experiment comparing a manual
  cooperative HTTP state machine against a reusable driver.
- `lib/kv/`: experimental single-file append-log KV with CRC checks, tail recovery
  and compaction; see [format and ownership contract](kv/README.md).
- `lib/dopant_fetch/`: Git pinned-commit dependency fetcher backing `dopant fetch`.

The early `lib/fs/` and `lib/os/` prototypes have been promoted to `std/fs` and
`std/os` and removed.

- `lib/win32/`: thin Windows x64 API bindings, constants and native ABI records.
- `lib/gdi/`: small GDI drawing and owned double-buffer helpers; no GUI framework.

## Testing convention

- Pure-Qi white-box unit tests belong alongside the package in `*_test.dp` (or inline `test` blocks) and are automatically discovered and executed by `python test.py` (or `python test.py pkg_tests` / `dopant test lib/<pkg>`). `dopant build` and `dopant doc` automatically exclude `*_test.dp`.
- Multi-process, network, fault-injection, Python-differential, or black-box `pub`-surface integration suites live in their own `tests/<name>/` directories.
