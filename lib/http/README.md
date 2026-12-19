# Qi HTTP/1.1 prototype (pure Qi)

`lib/http` is an ordinary Qi package built on `std/net`, `std/bytes` and (for
cooperative serving) the experimental `lib/netpoll`; it adds no compiler
builtins, additional language syntax, or stage-1 changes.
The example also imports `std/encoding/json` for a local POST echo endpoint. Both the
Windows PE executable and Linux static ELF executable compile from the same
`examples/http_server.dp` source.

```powershell
python build.py
.\build\dopant.exe build -o build\http_server.exe examples\http_server.dp
.\build\http_server.exe 8080
# In another terminal: curl -i http://127.0.0.1:8080/health
python tests/http/run.py
```

`http_server.exe 0 16` requests an ephemeral port and exits after exactly
16 accepted connections; the first output line is `QI_HTTP_LISTEN <port>`.
Without a count (or with 0), it serves indefinitely. The example deliberately
binds **127.0.0.1 only**.

## API

- `http.Request`: `method`, `target`, `host`, `headers` (lowercase-name map),
  `content_length` (`i64`), `body` (`list[u8]`).
- `http.Response`: `status`, `content_type`, `body` (UTF-8 `str`).
- `http.parse_request(headers: str): !http.Request`: parses a complete header
  section terminated by CRLFCRLF; its returned `body` is empty because it does **not**
  read from the socket. `serve_one` reads the declared body into `Request.body`.
- `http.serve_one(listener: net.TcpListener, handler: fun(http.Request): http.Response): !void`:
  accept one client, read its request, invoke the callback on GET/HEAD/POST,
  write a response and **always attempt to close the accepted socket**
  with `defer` (close errors logged without replacing request errors).
- `http.serve(listener, handler): !void`: loop `serve_one`, sequentially;
  blocks until an error. The caller owns and closes the listener.
- `http.serve_cooperative(listener, expected: i64, handler: fun(Request): Response): !http.CoopStats`:
  nonblocking, single-threaded multi-connection mode with the **same**
  `Request`/`Response` types as `serve`. Returns when `expected` complete
  responses have been written (`0` means serve indefinitely), returning
  `CoopStats { served, peak }`. Caller still owns and closes listener.
  The cooperative mode reads exactly `Content-Length` for POST in batches,
  supports up to 180 clients, and closes idle clients after ~3 seconds.
- `http.serve_cooperative_with_tick(listener, expected, handler, tick: fun(): void): !http.CoopStats`:
  same event loop, with a small nonblocking callback every poll cycle even
  when no clients send requests. Intended for observing child processes and
  task timeouts. The callback **must never block**; normal
  `serve_cooperative` now delegates to this with a no-op callback.

Each response includes an `HTTP/1.1` status line, `Content-Type`, byte-accurate
`Content-Length` (except 204), and `Connection: close`. HEAD reports the length
of the GET body but does not transmit the body. Unsupported methods return 405
with `Allow: GET, HEAD`; malformed requests return 400; missing or duplicate
Host headers return 400; oversized headers return 431; oversized bodies return
413; other protocol versions return 505. `bytes.Buffer` accumulates request
headers and bodies without repeated string conversion. POST accepts decimal
`Content-Length` and reads exactly that many bytes, including bytes already
received with the headers. The limit is **1 MiB per request**.

The example handles `POST /echo` with `Content-Type: application/json` and uses
`std/encoding/json` to parse and stringify its body. It is a test server, not
an MCP implementation or a production HTTP server.
`defer` runs the accepted-socket cleanup on both success and `?` propagation.
`!T` preserves either HTTP errors or underlying
network errors without a closed union or manual wrapping.

## Limits / not a production web server

- HTTP/1.1 **close-after-response** only, no keep-alive or pipelining.
- GET, HEAD, and POST with fixed `Content-Length` only; no chunked transfer,
  multipart parsing, trailers, streaming responses, or advanced method semantics.
- Up to 8192 bytes of headers and 1048576 bytes of request body. Basic validation
  only; duplicate header fields, `Expect`, and `Transfer-Encoding` are rejected.
  No authentication, TLS, IPv6, or DNS. The blocking mode has no read deadline;
  cooperative mode has a simple 3-second idle timeout measured using the
  monotonic clock.
  Time spent inside synchronous Handler callbacks is excluded from its
  logical inactivity clock, so an active long-running request is not
  mistakenly closed; such callbacks **still block the entire event loop**.
- Handler must return an appropriate status/content type/body; it is not
  sandboxed, and there is no resource-lifetime ownership checker. **A blocking
  or long-running handler stalls the entire cooperative event loop**. This
  is a readiness-based callback server, not language-level `async/await`.
- In cooperative mode, isolated client read/write errors close that socket;
  transient aborted accepts do not crash the listener, while fatal poll/clock
  errors propagate as `!T`. Active accepted sockets are cleaned up on return.
  No per-handler cancellation or production backpressure guarantees.
- Only bind localhost in the example. Do not expose this prototype directly
  to the public internet, even via port-forwarding or reverse proxy, without
  further protocol hardening, limits, and security testing.

The HTTP/1.1 message framing and `Host` checks follow the core requirements of
[RFC 9112](https://www.rfc-editor.org/rfc/rfc9112), narrowed to a deliberately
small supported subset. Cross-platform regression tests are in
`tests/http/run.py` and use real socket requests, including split headers,
malformed input, HTTP status codes, CRLF framing and EOF/close semantics.

## MCP protocol probe (not the production tool-mcp)

A second **pure Qi** example exercises the HTTP JSON-RPC seam with zero tools:

```powershell
.\build\dopant.exe build -o build\mcp_probe.exe examples\mcp_probe_server.dp
.\build\mcp_probe.exe 0
python tests/mcp_probe/run.py
python tests/http_coop/run.py   # 100 stalled POST clients + malformed/aborted peers
```

The first line printed by the server is `QI_MCP_LISTEN <port>`. To exit after
N **completed responses**, pass `0 N`. The listener binds **127.0.0.1 only**.
This probe now uses `http.serve_cooperative`, not blocking `http.serve`.

- Legacy MCP **2025-11-25**: `initialize`, `notifications/initialized`
  (HTTP 202, empty body), `tools/list` (empty array).
- Modern MCP **2026-07-28**: `server/discover`, `tools/list` (empty array),
  with per-request `_meta` and HTTP protocol/method header validation. The
  server advertises both revisions and does not mint session IDs.
- The server preserves JSON-RPC string and integer IDs, returns structured
  parse/validation/method errors and identifies itself in the version-appropriate
  response field. Only exact `application/json` POSTs with both MCP Accept
  media types are accepted.
- `Host` must identify loopback, and **all** requests containing an `Origin`
  header are rejected. That is deliberately conservative: no browser clients.

The example intentionally does **not** implement any actual tools, `tools/call`,
authentication, OAuth, a session state machine, old-version SSE GET, 2026
subscriptions, general task scheduling, handler suspension, or production-compliant
transport error/Allow headers for every case. It is a protocol research probe, **not**
a drop-in replacement for the real `tool-mcp` service. Never expose it to
the LAN or Internet, including through tunnels or proxies.

Reference protocol revisions:
- https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
- https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
