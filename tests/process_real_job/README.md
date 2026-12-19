# Qi guarded process runner — real task experiment

The small Qi CLI `examples/guarded_run.dp` uses existing `std/process` and `std/os` to run an executable with a deadline, observe its exit code, and terminate/reap/close it on timeout. It does not change the standard library or replace production `tool-mcp`.

## Reproduce

Run from the Qi repository:

```powershell
python build.py
.\build\dopant.exe build -o build\guarded_run.exe examples\guarded_run.dp
.\build\guarded_run.exe 180000 "C:\Program Files\Go\bin\go.exe" -C "C:\Users\MECHREV\projects\tool-mcp" test ./...
python tests/process_real_job/run.py
```

The executable uses `guarded_run <timeout_ms> <executable> [args...]`. It prints a `QI_JOB_RESULT timeout=<0|1> exit=<code>` status line. A normal child exit propagates the direct child's code; timeout returns 124. Timeout range: 1–600000 ms. Optional: `python tests/process_real_job/run.py --go-project <path>` executes a real Go test suite.

## First verified real task

2026-12-05 Windows: Qi launched local `go.exe` and ran `go test ./...` in the existing `tool-mcp` repository. It observed exit code **0** after **30,876 ms**; the production `tool-mcp.exe` process remained running. Separate native checks verified normal exit 0, failure 7, and timeout 124. Windows PE and Linux ELF cross-builds are covered.

## Limits

Only the **direct child** is killed; spawned descendants may survive, so this is not a reliable process-tree supervisor. stdout/stderr are **not captured or guaranteed forwarded** by `std/process`; this CLI reports exit status, not full test logs. It is a single-job polling example, not a general HTTP scheduler, worker pool or asynchronous subprocess stream.
