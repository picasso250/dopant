# std/process — execution, bounded capture and child observation

Qi's first minimal child-process lifetime API, without compiler or Runtime changes:

- `spawn(executable: str, args: list[str]): !Child` — starts an explicit executable path; args excludes argv[0], no shell or PATH lookup.
- `child.try_wait(): !option[i64]` — immediate: `none` while running; `some(code)` when finished. Repeated calls return cached status.
- `child.kill(): !void` — forcibly requests termination, but does not wait or close.
- `child.close(): !void` — valid only after successful wait/reap. Prevents Windows process-handle leaks and Linux child zombies. Closing a running child returns `Error.Running`.

Only one owner should operate on and close each Child; this API has no implicit destructor or process-tree management. After kill, continue to poll then close.

### Platforms

Windows x64 uses CreateProcessW, WaitForSingleObject(0), GetExitCodeProcess, TerminateProcess and CloseHandle. It uses UTF-16 executable paths, conventional CRT argv quoting, CREATE_NO_WINDOW, and non-inherited handles. After a failed TerminateProcess, kill checks whether the process has already exited to avoid reporting a false termination error. Windows processes can define their own argument parser; Qi's current Windows `os.args()` only guarantees basic quoted arguments, not all embedded escaped quotes. Do not assume the argv encoding applies to cmd.exe, .bat files, or custom parsers.

Linux x86-64 uses fork/execve, wait4(WNOHANG), and kill(SIGKILL). Inherited environment, current directory and stdio. Qi TCP sockets are now created and accepted with close-on-exec, so they are **not** inherited by the executed child program (other unrelated file descriptors may still be inherited). **Failed execve exits 127**, which currently cannot be distinguished from a program that returns 127 itself.

The spawn/run APIs do not capture stdout/stderr or set timeouts. Neither target exposes public pipes, supports cwd/env overrides or automatically kills descendants. Prefer `process.capture` for bounded synchronous stdout capture. Windows native tested; Linux tested natively in a QEMU virtual machine with the real Linux kernel.

### Experiments

Run from Qi root after `python build.py`:

```powershell
python tests/process/run.py
python tests/process/run.py --linux-vm  # native Linux + TCP close-on-exec under QEMU
python tests/process_coop/run.py     # also tests cancel/disconnect/child reap
python tests/blocking_handler/run.py
```

The last two run independent 10-second child processes on loopback and compare different scheduling strategies. `examples/process_coop_server.dp` is an explicit manual state machine, **not a generic asynchronous HTTP framework**. It now detects client cancellation during process execution, asynchronously kills the child, retains its handle until wait/reap/close, and drains remaining children at shutdown. This is exercised with a TCP RST regression. It is intentionally not production-ready: it lacks process-tree cleanup, stdout capture, TLS, and a general deferred Handler API. It treats a read-side EOF during an active child as cancellation, even if the peer only half-closed its send side.

First Windows observations on 2026-12-05:

| Strategy | A slow process | B /health during A |
| --- | ---: | ---: |
| Synchronous Handler | 10.048 s | 10.048 s |
| Pollable process | 10.045 s | 0.015 s |

These measurements only establish feasibility for this workload, not the absence of other coroutine use cases.

## Synchronous run

`process.run(executable, args): !i64` starts an explicit executable path
directly and blocks until exit. Arguments exclude argv[0]. No shell or
PATH lookup. Standard input/output/error, environment and current directory
are inherited; there is no stdout capture or timeout. Nonzero exit status
is a successful return value. Windows uses CRT-style quoting and
CreateProcessW with inheritable handles; Linux uses execve and blocking
wait4 with EINTR retry. Linux execve failure produces status 127, as with
spawn. Windows programs with a nonstandard command-line parser may interpret
arguments differently.

## Portable stdout capture

```dopant
import "std/process"

fun run(exe: str): !void {
    let result = process.capture(exe, list[str]{ "--version" }, 65536, 5000)?
    println(str(view(result.stdout)))
    println(str(result.exit_code))
}
```

`capture(executable, args, max_bytes, timeout_ms): !Captured` uses the same explicit executable path and args convention as `run` and `spawn`: args excludes argv[0]. It captures stdout only, inherits stdin/stderr, cwd and environment, and never invokes a shell or searches PATH. Both limits must be positive. A nonzero child exit status is a normal result; invalid arguments, launch failures, excess output and timeout return `process.Error` (`InvalidArgument`, `Os(code)`, `OutputTooLarge`, `ProcessTimeout`). OS codes retain the package's negative-code convention. Capture distinguishes Linux execve failure from a child returning 127. Windows uses the same ordinary CRT quoting as spawn/run; custom parsers may differ. For raw command-line or custom argv[0] use `os.capture_command_line` or `os.capture_argv`. Timeout/cap handling is inherited from std/os; no process-tree termination guarantee.

Regression: `python tests/os_capture/run.py` (Windows/Linux builds and native host test; `--linux-vm` for native Linux under QEMU).
