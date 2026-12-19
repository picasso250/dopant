#!/usr/bin/env python3
"""Native Qi MCP protocol probe over HTTP/1.1; no live tool-mcp involved."""
from __future__ import annotations

import json
import os
from pathlib import Path
from queue import Queue, Empty
import socket
import subprocess
from threading import Thread
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "examples" / "mcp_probe_server.dp"
COMPILER = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
TARGET = "windows" if os.name == "nt" else "linux"
ACCEPT = "application/json, text/event-stream"
LEGACY = "2025-11-25"
MODERN = "2026-07-28"


def rpc(method, id=1, params=None):
    data = {"jsonrpc": "2.0", "method": method}
    if id is not ...:
        data["id"] = id
    if params is not None:
        data["params"] = params
    return data


def modern(method, id=1, params=None):
    body = rpc(method, id=id, params=params or {})
    body["params"]["_meta"] = {
        "io.modelcontextprotocol/protocolVersion": MODERN,
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": {"name": "test-client", "version": "0.1"},
    }
    return body


def http_request(body, *, version=None, host="localhost", origin=None,
                 accept=ACCEPT, content_type="application/json", method="POST",
                 route="/mcp", length=None):
    if isinstance(body, dict):
        body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    headers = [f"{method} {route} HTTP/1.1", f"Host: {host}"]
    if accept is not None:
        headers.append(f"Accept: {accept}")
    if content_type is not None:
        headers.append(f"Content-Type: {content_type}")
    if version is not None:
        headers.append(f"MCP-Protocol-Version: {version}")
    if origin is not None:
        headers.append(f"Origin: {origin}")
    # Every modern call must mirror the JSON-RPC method in Mcp-Method.
    if version == MODERN and method == "POST":
        parsed = json.loads(body) if isinstance(body, bytes) else body
        headers.append(f"Mcp-Method: {parsed.get('method', 'none')}")
    headers.append(f"Content-Length: {len(body) if length is None else length}")
    return ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + body


def case(name, payload, status, checks=None, split=False):
    return name, payload, status, checks, split


def success(method, ident, result_check):
    def check(data):
        assert data["jsonrpc"] == "2.0", data
        assert data["id"] == ident, data
        assert "error" not in data, data
        result_check(data["result"])
    return check


def error(code, ident=None):
    def check(data):
        assert data["jsonrpc"] == "2.0", data
        assert data["id"] == ident, data
        assert data["error"]["code"] == code, data
        if code == -32022:
            assert data["error"]["data"]["supported"] == [MODERN, LEGACY], data
            assert data["error"]["data"]["requested"] == "2099-01-01", data
    return check


def modern_result(result):
    assert result["tools"] == [], result
    assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "qi-mcp-probe"


def legacy_result(result):
    assert result["tools"] == [], result


def init_result(result):
    assert result["protocolVersion"] == LEGACY, result
    assert result["serverInfo"]["name"] == "qi-mcp-probe", result
    assert result["capabilities"] == {"tools": {}}, result


def discover_result(result):
    assert result["supportedVersions"] == [MODERN, LEGACY], result
    assert result["capabilities"] == {"tools": {}}, result
    assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "qi-mcp-probe", result


init = rpc("initialize", 5, {
    "protocolVersion": LEGACY,
    "clientInfo": {"name": "probe", "version": "1.0"},
    "capabilities": {},
})
init_alt = rpc("initialize", 10, {
    "protocolVersion": "2025-06-18",
    "clientInfo": {"name": "probe", "version": "1.0"},
    "capabilities": {},
})

CASES = [
    case("health", http_request(b"", method="GET", route="/health"), 200, lambda b: b == b"ok\n"),
    case("legacy initialize", http_request(init), 200, success("initialize", 5, init_result)),
    case("legacy negotiate older", http_request(init_alt), 200, success("initialize", 10, init_result)),
    case("legacy initialized notification", http_request(rpc("notifications/initialized", id=...), version=LEGACY), 202, lambda b: b == b""),
    case("legacy list tools", http_request(rpc("tools/list", 6), version=LEGACY), 200, success("tools/list", 6, legacy_result)),
    case("legacy string ID", http_request(rpc("tools/list", "id-中文"), version=LEGACY), 200, success("tools/list", "id-中文", legacy_result)),
    case("legacy unknown method", http_request(rpc("tools/call", 7), version=LEGACY), 200, error(-32601, 7)),
    case("modern discover", http_request(modern("server/discover", 20), version=MODERN), 200, success("server/discover", 20, discover_result)),
    case("modern list tools", http_request(modern("tools/list", 21), version=MODERN), 200, success("tools/list", 21, modern_result)),
    case("modern split POST", http_request(modern("tools/list", 22), version=MODERN), 200, success("tools/list", 22, modern_result), True),
    case("modern missing handler", http_request(modern("tools/call", 23), version=MODERN), 404, error(-32601, 23)),
    case("invalid json", http_request(b'{"jsonrpc":2.0,'), 400, error(-32700, None)),
    case("invalid JSON-RPC", http_request({"jsonrpc": "1.0", "id": 1, "method": "tools/list"}, version=LEGACY), 400, error(-32600, None)),
    case("missing RPC method", http_request({"jsonrpc": "2.0", "id": 1}, version=LEGACY), 400, error(-32600, None)),
    case("bad RPC id", http_request(rpc("tools/list", None), version=LEGACY), 400, error(-32600, None)),
    case("bad initialize params", http_request(rpc("initialize", 4, {"protocolVersion": LEGACY})), 200, error(-32602, 4)),
    case("wrong content type", http_request(init, content_type="text/plain"), 400, error(-32600, None)),
    case("missing accept", http_request(init, accept=None), 400, error(-32600, None)),
    case("origin blocked", http_request(init, origin="https://attacker.example"), 403, None),
    case("host blocked", http_request(init, host="attacker.example"), 403, None),
    case("modern method mismatched", http_request(modern("tools/list", 24), version=MODERN).replace(b"Mcp-Method: tools/list", b"Mcp-Method: tools/call"), 400, error(-32020, 24)),
    case("modern meta version mismatch", http_request(modern("tools/list", 25), version=MODERN).replace(b'"2026-07-28"', b'"2025-11-25"'), 400, error(-32020, 25)),
    case("modern missing version header", http_request(modern("tools/list", 28)), 400, error(-32020, 28)),
    case("modern missing method header", http_request(modern("tools/list", 29), version=MODERN).replace(b"Mcp-Method: tools/list\r\n", b""), 400, error(-32020, 29)),
    case("modern missing capabilities", http_request(rpc("tools/list", 26, {"_meta": {"io.modelcontextprotocol/protocolVersion": MODERN}}), version=MODERN), 400, error(-32602, 26)),
    case("unsupported version", http_request(rpc("tools/list", 27), version="2099-01-01"), 400, error(-32022, 27)),
    case("GET MCP rejected", http_request(b"", method="GET"), 405, None),
    case("unknown path", http_request(init, route="/not-mcp"), 404, None),
    case("truncated body", http_request(init, length=999999), 400, None),
]


def compile_for(target, output):
    proc = subprocess.run([str(COMPILER), "build", "--target", target, "-o", str(output), str(SRC)],
                          cwd=ROOT, capture_output=True, text=True, timeout=40)
    assert proc.returncode == 0 and output.is_file(), (target, proc.stdout, proc.stderr)
    assert output.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")


def exchange(port, wire, split=False):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.settimeout(5)
        if split:
            mid = wire.index(b"\r\n\r\n") + 4
            s.sendall(wire[:mid + 9])
            time.sleep(0.025)
            s.sendall(wire[mid + 9:])
        else:
            s.sendall(wire)
        s.shutdown(socket.SHUT_WR)
        data = b""
        while part := s.recv(4096):
            data += part
            assert len(data) < 400000
    head, delimiter, body = data.partition(b"\r\n\r\n")
    assert delimiter, data
    lines = head.split(b"\r\n")
    status = int(lines[0].split()[1])
    headers = {}
    for line in lines[1:]:
        key, sep, value = line.partition(b": ")
        assert sep, line
        headers[key.lower()] = value
    assert headers[b"connection"] == b"close", headers
    assert int(headers[b"content-length"]) == len(body), (headers, len(body))
    return status, headers, body


def main():
    assert COMPILER.is_file(), f"run python build.py first ({COMPILER})"
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="qi-mcp-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        for target in ("windows", "linux"):
            compile_for(target, work / ("probe-" + target + (".exe" if target == "windows" else "")))
        exe = work / ("probe-" + TARGET + (".exe" if TARGET == "windows" else ""))
        server = subprocess.Popen([str(exe), "0", str(len(CASES))],
                                  cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ready_lines = Queue()
            Thread(target=lambda: ready_lines.put(server.stdout.readline()), daemon=True).start()
            try:
                ready = ready_lines.get(timeout=5).decode("utf8").strip()
            except Empty as exc:
                raise AssertionError("Qi MCP probe failed to publish a listening port") from exc
            assert ready.startswith("QI_MCP_LISTEN "), (ready, server.poll())
            port = int(ready.split()[-1])
            for name, wire, wanted, check, split in CASES:
                actual, headers, body = exchange(port, wire, split)
                assert actual == wanted, (name, actual, wanted, body)
                if check is not None:
                    if wanted in (200, 400, 404) and headers[b"content-type"] == b"application/json":
                        check(json.loads(body.decode("utf8")))
                    else:
                        assert check(body) is not False, (name, body)
                print("PASS Qi MCP probe", name, "=>", actual, flush=True)
            stdout, stderr = server.communicate(timeout=7)
            assert server.returncode == 0, (server.returncode, stdout, stderr)
            assert not stderr, stderr
            print(f"PASS native {TARGET} MCP probe ({len(CASES)} socket requests), Windows PE/Linux ELF built")
        finally:
            if server.poll() is None:
                server.kill()
            server.communicate(timeout=5)


if __name__ == "__main__":
    main()
