# Experiment: synchronous external process blocks cooperative HTTP

**Purpose:** Test whether `lib/http.serve_cooperative` can respond to client B while
client A's HTTP handler synchronously waits for a child process for 10 seconds.

**This is an intentionally negative experiment, NOT a preferred server design.**
It is deliberately NOT included in `test.py` because a future `std/process`
scheduler should change this result. `tool-mcp` is not touched.

## How to run

From repo root, after `python build.py`:

```powershell
python tests/blocking_handler/run.py
```

The test compiles the same Qi experiment server for Windows PE and Linux ELF
using target-specific Qi wrappers:

- `examples/blocking_handler/main.dp` – concurrent HTTP server, with
  `/health` returning immediately and `/slow` calling a **synchronous**
  subprocess capture function.
- `capture_windows.dp` – `os.capture_command_line` (CreateProcessW).
- `capture_linux.dp` – `os.capture_argv` (fork/execve).
- `examples/blocking_child.dp` – separate native Qi process which sleeps
  for **10,000 ms** and writes a completion marker.
- `tests/blocking_handler/run.py` – real loopback socket test.

The test starts the server on an ephemeral port on `127.0.0.1` and runs:

1. Control: `GET /health` without slow work.
2. A: `GET /slow` – enter the synchronous subprocess capture.
3. Once the server **announces it has entered** the handler, B sends
   `GET /health` from another client.
4. Measure A and B, then stop the standalone server.

### Windows native results (2026-12-05)

| Operation | Trial 1 | Trial 2 | Result |
| --- | ---: | ---: | --- |
| Control GET /health | 0.005 s | 0.004 s | HTTP 200 |
| A GET /slow, 10-second Qi child | 10.132 s | 10.048 s | Peer closed without response |
| B GET /health while A runs | 10.132 s | 10.048 s | HTTP 200 |

**After idle-clock fix:** A 10.057 s / HTTP 200; B 10.057 s / HTTP 200.

The initial trials exposed a **second bug**: the 3-second inactivity timeout
also counted time spent executing a handler and closed A without a response.
The cooperative server now subtracts handler execution time from its logical
idle clock. A subsequent Windows native run returned **HTTP 200 for A** after
10.057 s; B still waited **10.057 s**. Thus the timeout issue is fixed,
but the synchronous handler remains a blocking counterexample.

**Conclusion:** nonblocking socket readiness alone does not make blocking
handlers concurrent. `serve_cooperative` calls the handler directly inside
its single-threaded event loop. An application needs an asynchronous process
handle/polling interface or an appropriate scheduler to let other connections
progress while a child is running. That is *not* by itself proof that Qi
needs language-level stackless coroutines.

**Limits:** Only Windows was executed natively; Linux was cross-compiled.
Wall-clock measurements come from a single run and depend on host scheduling.
The test sets a deliberately broad timing tolerance and is not a benchmark
of throughput, scaling or production safety.
