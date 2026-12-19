# Qi netpoll: experimental single-thread I/O readiness

A real concurrency experiment without adding language syntax, threads, a C
runtime, or compiler builtins. The code lives in an ordinary Qi package,
`lib/netpoll`, with a shared API and two tiny platform-specific adapters:

- Windows: `ioctlsocket(FIONBIO)` and `WSAPoll` from `ws2_32.dll`.
- Linux x86-64: raw `fcntl` and `poll` syscalls.

`netpoll.set_nonblocking(socket.fd)` makes a TCP listener or stream
nonblocking. `netpoll.try_accept`, `try_read`, and `try_write` return
`option` where `none` means EAGAIN / WSAEWOULDBLOCK, distinct from EOF
(`some(0)`). `std/net` classifies both platform-specific codes as
`net.Error.WouldBlock`; `lib/netpoll` uses a single generic helper to turn
only that typed error into `none`. Other socket errors propagate unchanged.
`netpoll.wait`
accepts at most 256 `Watch { fd, read, write }` values, a 0..60000 ms
timeout, and returns corresponding `Ready { readable, writable, error }`
values. It is a **readiness** API, not an asynchronous I/O API.
Unclassified OS errors from `netpoll.wait` and `set_nonblocking` retain
negative platform-specific codes in `netpoll.Error.Os`.
Linux `poll` interruption (`EINTR`) returns an all-not-ready snapshot so the
caller can update its deadline and continue without crashing the server.

## Demo

```powershell
python build.py
.\build\dopant.exe build -o build\http_coop.exe examples\http_coop_server.dp
.\build\http_coop.exe 8081
# Another terminal: curl http://127.0.0.1:8081/health
python tests/netpoll/run.py
# This suite also builds tests/netpoll/would_block.dp for both targets and
# executes it on the host against real loopback TCP sockets.
```

Pass `0 N` to exit after exactly N complete responses. The first line is
`QI_COOP_LISTEN <ephemeral_port>`. The server binds **127.0.0.1 only**.
It handles a GET /health request using one request state machine per
connection, buffered nonblocking partial reads/writes, a 3-second idle
timeout, and a 180-client cap. It closes each connection after one response.

The regression test opens client A with an unfinished HTTP header. Client B
still must complete promptly. It repeats this under **100 stalled clients**,
then checks idle-timeout cleanup. Each test uses real sockets, bounded waits,
and a fresh compiled server. The test also compiles both Windows PE and Linux
ELF. Native Linux execution is separate from cross compilation.

## Limits

- This is **manual stackless state-machine scheduling**. It does not provide
  `async`, `await`, futures, a wake queue, task cancellation or automatic
  code generation.
- `lib/netpoll` is an experiment, NOT `std/net` or `std/async` yet.
- Level-triggered `poll` / `WSAPoll` with a fresh allocation per iteration,
  O(number of sockets) scanning and a 256-fd bound, not high-scale epoll/IOCP.
- Demo HTTP only implements GET, bounded headers, no request body, keep-alive,
  TLS or other HTTP features; it is not a substitute for `lib/http` or MCP.
- The demo measures idle time with `time.monotonic_ns` (converted to ms)
  and intentionally rejects idle peers after 3 seconds; a production timeout
  policy and cancellation API need separate design.
- `set_nonblocking` changes the OS-level socket mode; do not mix these
  sockets with existing blocking `std/net` functions such as `write_all`.
  Do not share a socket with another thread while modifying or polling it.
- No production exposure: no authentication, rate limiting, backpressure
  policy beyond the cap, or comprehensive robustness/security hardening.

The demonstration is designed to answer one question: can a stalled client
avoid blocking another one **without** a language-level coroutine feature?
