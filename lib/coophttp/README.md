# Callback reuse experiment: is async syntax necessary here?

This is a controlled comparison of the *same* single-threaded readiness-based
HTTP server behavior:

| Variant | Code |
| --- | --- |
| Manual connection state machine | `examples/http_coop_server.dp` |
| Same state machine moved into reusable library | `lib/coophttp/coophttp.dp` |
| Callback-based application | `examples/http_coop_callback.dp` |

Run both real-socket test suites (Windows native; Windows/Linux compile):

```powershell
python tests/netpoll/run.py
python tests/coophttp/run.py
```

Each test checks:
1. Slow client A sends only half a header; B must complete without A.
2. 100 idle clients must not stall new requests; RSS snapshot is optional.
3. Idle clients are reaped after roughly three seconds.

`coophttp.run(listener, expected, route)` takes a callback
`fun(str): list[u8]`. Each completed HTTP header is passed to the callback,
which renders the HTTP response bytes. The library owns accepted clients but
**not** the passed listener. Both variants have the same one-response-per-client
and `GET /health` behavior.

Measured on Windows from the first native compile/test run:

| Metric | Manual | Callback + reusable driver |
| --- | ---: | ---: |
| Application Qi LOC | 181 | 43 |
| New reusable library Qi LOC | 0 | 162 |
| Application + new library LOC | 181 | 205 |
| Native PE executable bytes | 90,112 | 90,624 |
| 100 stalled clients / new request | pass | pass |

Thus application LOC falls by 138 lines (76.2%), while total code rises
by 24 lines for the *first* consumer. The library amortizes only when reused;
latency and memory snapshots are noisy, not evidence of speedups.

This comparison isolates **API reuse**, *not* automatic coroutine lowering:
the state machine remains hand-written, just once in the library. Count the
library LOC as well as application LOC before claiming a total reduction.
Useful for small request-response servers, but not evidence that an async
syntax/compiler transform is unnecessary for nested suspension points.

## Current limitations
Identical to `examples/http_coop_server.dp`: no POST bodies, TLS, keep-alive,
futures, timeout cancellation primitives, or authentic MCP server support.
Not production-safe. No public bind; only 127.0.0.1.
