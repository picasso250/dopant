#!/usr/bin/env python3
"""Actual native Qi MCP tools/call shell + output redirection + child polling.

Only loopback 127.0.0.1. Never touches production tool-mcp or public tunnels.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "mcp_probe"))
import run as mcp

COMPILER = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
SOURCE = ROOT / "examples" / "mcp_shell_server.dp"
TOTAL_RESPONSES = 160


def build(target: str, out: Path):
    cmd = [str(COMPILER), "build", "--target", target, "-o", str(out), str(SOURCE)]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert result.returncode == 0 and out.is_file(), (cmd, result.stdout, result.stderr)


class Client:
    def __init__(self, port: int, token: str):
        self.port, self.token, self.count = port, token, 0

    def send(self, *, method: str = "tools/list", params=None, headers=True,
             token=None, host="localhost", origin=None, modern=False):
        self.count += 1
        ident = self.count
        if modern:
            rpc = mcp.modern(method, ident, params)
            version = mcp.MODERN
        else:
            rpc = mcp.rpc(method, ident, params)
            version = mcp.LEGACY
        wire = mcp.http_request(rpc, version=version, host=host, origin=origin)
        auth = (self.token if token is None else token)
        if headers:
            wire = wire.replace(b"Content-Length:",
                                ("X-Qi-Token: " + auth + "\r\nContent-Length:").encode(), 1)
        status, resp_headers, body = mcp.exchange(self.port, wire)
        data = json.loads(body) if body and body.lstrip().startswith(b"{") else None
        return status, data

    def health(self, headers=False):
        self.count += 1
        req = b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n"
        status, _, body = mcp.exchange(self.port, req)
        assert status == 200 and body == b"ok\n", (status, body)
        return status

    def call(self, tool: str, args: dict, *, modern=False):
        status, data = self.send(method="tools/call",
                                 params={"name": tool, "arguments": args},
                                 modern=modern)
        assert status == 200 and data and "result" in data, (status, data)
        result = data["result"]
        assert len(result["content"]) == 1 and result["content"][0]["type"] == "text", result
        text = json.loads(result["content"][0]["text"])
        return result["isError"], text

    def until_done(self, job_id: str, limit=8.0, interval=0.17):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            error, data = self.call("job_status", {"job_id": job_id})
            assert not error, data
            if not data["running"]:
                return data
            time.sleep(interval)
        raise AssertionError("child job never completed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--go-project", type=Path, default=None,
                        help="opt-in real Go project tested via Qi MCP shell")
    options = parser.parse_args()
    assert COMPILER.exists(), "run python build.py first"
    if os.name != "nt":
        with tempfile.TemporaryDirectory(prefix="qi-mcp-shell-xbuild-", dir=ROOT / "build") as directory:
            build("linux", Path(directory) / "mcp-shell")
            build("windows", Path(directory) / "mcp-shell.exe")
        print("PASS MCP shell portable PE/ELF compile (Windows PowerShell native run skipped)", flush=True)
        return
    pwsh = shutil.which("pwsh.exe")
    assert pwsh, "PowerShell 7 must be installed"
    with tempfile.TemporaryDirectory(prefix="qi-mcp-shell-", dir=ROOT / "build",
                                     ignore_cleanup_errors=True) as temporary:
        work = Path(temporary)
        exe = work / "mcp-shell.exe"
        build("windows", exe)
        # We keep a compile-only check for Linux until there is a Linux script runner.
        build("linux", work / "mcp-shell-linux")
        token = secrets.token_urlsafe(32)
        proc = subprocess.Popen(
            [str(exe), "0", str(TOTAL_RESPONSES), token, str(work), pwsh],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        events = queue.Queue()
        observed = []

        def drain_output():
            for line in iter(proc.stdout.readline, b""):
                decoded = line.decode("utf8", errors="replace").strip()
                observed.append(decoded)
                events.put(decoded)

        reader = threading.Thread(target=drain_output, daemon=True)
        reader.start()
        try:
            try:
                ready = events.get(timeout=6)
            except queue.Empty as exc:
                raise AssertionError("Qi MCP server did not start") from exc
            assert ready.startswith("QI_MCP_SHELL_LISTEN "), (ready, proc.poll())
            port = int(ready.split()[-1])
            cli = Client(port, token)
            cli.health()
            status, _ = cli.send(headers=False)
            assert status == 401, status
            status, _ = cli.send(token="wrong-token")
            assert status == 401, status
            status, _ = cli.send(origin="http://evil.example")
            assert status == 403, status
            status, data = cli.send(modern=True)
            assert status == 200, (status, data)
            names = [t["name"] for t in data["result"]["tools"]]
            assert names == ["shell", "job_status"], names
            status, data = cli.send(method="initialize", params={
                "protocolVersion": mcp.LEGACY, "capabilities": {},
                "clientInfo": {"name": "test-client", "version": "1"}
            })
            assert status == 200 and data["result"]["capabilities"] == {"tools": {}}
            print("PASS MCP initialize + modern tools/list + token/Origin protections", flush=True)

            error, data = cli.call("shell", {
                "command": 'Write-Output "HELLO_QI"; Write-Error "ERROR_QI"',
                "timeout_ms": 4000
            }, modern=True)
            assert not error and data["running"], data
            result = cli.until_done(data["job_id"])
            assert result["exit_code"] == 0 and not result["timed_out"], result
            assert "HELLO_QI" in result["stdout"], result
            assert "ERROR_QI" in result["stderr"], result
            assert b"HELLO_QI" in base64.b64decode(result["stdout_base64"])
            assert b"ERROR_QI" in base64.b64decode(result["stderr_base64"])
            print("PASS actual MCP tools/call: isolated stdout/stderr capture, base64 bytes", flush=True)

            error, data = cli.call("shell", {"command": "Start-Sleep -Seconds 2; Write-Output 'LATE_OK'", "timeout_ms": 5000})
            assert not error and data["running"], data
            start = time.monotonic()
            cli.health()
            assert time.monotonic() - start < 0.5
            result = cli.until_done(data["job_id"], limit=7.0)
            assert result["exit_code"] == 0 and "LATE_OK" in result["stdout"], result
            print("PASS background process, concurrent health, status polling", flush=True)

            error, data = cli.call("shell", {"command": "Write-Output 'FAILED'; exit 7"})
            assert not error, data
            result = cli.until_done(data["job_id"])
            assert result["exit_code"] == 7, result
            print("PASS nonzero exit code delivered through MCP", flush=True)

            error, data = cli.call("shell", {"command": "Start-Sleep -Seconds 5; Write-Output 'NEVER'", "timeout_ms": 700})
            assert not error, data
            # No status polling while the process exceeds its deadline:
            # the HTTP server tick must terminate and reap it autonomously.
            time.sleep(1.4)
            result = cli.until_done(data["job_id"])
            assert result["timed_out"] and result["exit_code"] != 0, result
            assert "NEVER" not in result["stdout"], result
            print("PASS unattended timeout kill + reap + response", flush=True)

            error, data = cli.call("shell", {"command": "Write-Output ('z' * 9000)", "timeout_ms": 4000})
            assert not error, data
            result = cli.until_done(data["job_id"])
            assert result["exit_code"] == 0 and result["stdout_bytes"] > 9000, result
            assert len(result["stdout"]) <= 8192, len(result["stdout"])
            assert len(base64.b64decode(result["stdout_base64"])) == result["stdout_bytes"]
            print("PASS 8 KiB text preview cap with raw output preserved in Base64", flush=True)

            error, data = cli.call("job_status", {"job_id": "unknown"})
            assert error and data["error"] == "unknown job_id", data
            error, data = cli.call("shell", {"command": "", "timeout_ms": 1000})
            assert error, data
            error, data = cli.call("shell", {"command": "echo hi", "shell": "bash"})
            assert error, data
            print("PASS safe input and job lookup errors", flush=True)

            if options.go_project is not None:
                go = shutil.which("go.exe")
                assert go, "Go must be installed for the external integration test"
                project = str(options.go_project.resolve(strict=True))
                assert "'" not in project and "'" not in go
                command = f"& '{go}' -C '{project}' test ./..."
                error, data = cli.call("shell", {"command": command, "timeout_ms": 60000})
                assert not error and data["running"], data
                result = cli.until_done(data["job_id"], limit=70, interval=0.7)
                assert not result["timed_out"] and result["exit_code"] == 0, result
                assert result["stdout_bytes"] > 0, result
                print(f"PASS real Go repository tests through Qi MCP tools/call: "
                      f"stdout_bytes={result['stdout_bytes']}", flush=True)

            assert cli.count < TOTAL_RESPONSES, cli.count
            while cli.count < TOTAL_RESPONSES:
                cli.health()
            _, stderr = proc.communicate(timeout=8)
            reader.join(timeout=2)
            assert proc.returncode == 0, (proc.returncode, observed, stderr)
            assert not stderr, stderr.decode("utf8", errors="replace")
            assert any(f"QI_MCP_SHELL_DONE served={TOTAL_RESPONSES}" in s for s in observed), observed[-10:]
            print(f"PASS Qi MCP shell native Windows (HTTP responses={cli.count}); "
                  f"Linux ELF cross-compiled", flush=True)
        finally:
            if proc.poll() is not None and not any("QI_MCP_SHELL_DONE" in s for s in observed):
                print("Unexpected Qi server exit:", proc.returncode, observed[-8:], file=sys.stderr)
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)
            reader.join(timeout=3)


if __name__ == "__main__":
    main()
