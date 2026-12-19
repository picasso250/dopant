# Qi HTTP client (experimental)

A synchronous, bounded native HTTP/HTTPS client for Windows x86-64.
It uses the operating system's WinHTTP/Schannel DLLs, not curl, a child
process, a third-party TLS library, or a Qi compiler extension.

```dopant
import "lib/httpclient"

fun main() {
    let headers: map[str, str] = {"Content-Type": "application/json"}
    let r = httpclient.request(
        "POST", "https://example.com/api", headers,
        bytes("{\"hello\":true}"), 1048576, 15000
    ) ?? panic("request failed")
    println(str(r.status))
    println(str(view(r.body)))
}
```

Use a relative import path from the calling source, or distribute this
package alongside the application. For the in-repository example:
```powershell
.\build\dopant.exe build -o build\http_client.exe examples\http_client.dp
.\build\http_client.exe https://api.deepseek.com/
python tests/httpclient/run.py
```

API:
- `request(method: str, url: str, headers: map[str, str], body: list[u8], max_body: i64, timeout_ms: i64): !Response`.
- `Response { status: i64, headers: str, body: list[u8] }`. The header
  string is WinHTTP's CRLF-delimited response headers (including the
  status line), converted from UTF-16; it is not a byte-exact wire trace.
  Non-2xx status is returned normally, not as a transport error.
- Errors are typed, including native WinHTTP stage/code and size limits.
  The library never logs URLs, headers, request bodies, or credentials.

Supported methods: GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS. GET and
HEAD must have an empty body. Body bytes are preserved. Request and
response bodies are capped at 16 MiB (caller chooses a lower response
limit); aggregate request headers at 16 KiB and response headers at
64 KiB on the wire. Headers use a restricted ASCII subset, reject CR/LF
and case-insensitive duplicates, and leave Host/framing to WinHTTP.
HTTP and HTTPS URLs require an ASCII DNS name (IDNs as A-labels) or
IPv4 literal, optional decimal port, and an already percent-encoded
path/query. No userinfo, fragment, IPv6 literals, or automatic URL
encoding. Explicit Authorization/Cookie over plaintext is rejected
except for literal 127.0.0.1; callers must not put other sensitive data
in a plaintext request.

Security and scope:
- TLS 1.2 only for this first Windows 10-compatible backend; certificate
  chain and hostname checks remain enabled. There is no insecure mode,
  trust-store mutation, custom CA, or client certificate configuration.
  Schannel/WinHTTP policy governs trust and revocation behavior.
- No automatic redirects, ambient automatic authentication, or cookie
  jar. Direct network connection (no proxy discovery or proxy support).
- A new synchronous session per request; WinHTTP handles HTTP framing,
  including chunked response transfer decoding. No content decompression
  or streaming API. Callers must inspect status and body themselves.
- Timeout is configured for resolution, connect, send, receive, and
  response headers. It is not a hard end-to-end deadline and actual
  Windows timeout notification can be delayed. A peer sending periodic
  data can keep an operation alive longer.
- Linux currently returns `Error.UnsupportedPlatform`. Its cross-build
  has no WinHTTP imports and does not silently fall back to curl.
- Not a general replacement for the curl CLI. No multipart, uploads
  from disk, SSE, retries, HTTP/2 selection, or connection reuse yet.

Tests use loopback HTTP with a Python fixture, a binary POST including
a mock Bearer header, chunked response, status codes, no redirects,
bounds, timeouts, and input validation. When OpenSSL is present, a
separate local untrusted-certificate test runs without changing trust.
Both PE and ELF builds are checked. Live HTTPS is a separate optional
manual smoke test (no API key or paid API call needed).

Implementation references: Microsoft WinHTTP WinHttpOpenRequest,
WinHttpQueryHeaders, WinHttpReadData, WinHttpSetTimeouts, and WinHTTP
option flags:
https://learn.microsoft.com/en-us/windows/win32/winhttp/option-flags
https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpopenrequest
https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpqueryheaders
https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpreaddata
https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpsettimeouts
