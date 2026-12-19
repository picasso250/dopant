#!/usr/bin/env python3
"""M8 real TCP loopback integration: two independently launched Qi processes."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
from abi_contracts import check as check_abi_contracts
COMPILER = ROOT / "build" / ("dopant" if os.name != "nt" else "dopant.exe")


def build(source: str, output: Path, target: str) -> None:
    result = subprocess.run([str(COMPILER), "build", "--target", target, "-o", str(output), str(HERE / source)],
                            cwd=ROOT, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0 and output.exists(), (result.stdout, result.stderr)


def main() -> None:
    assert COMPILER.is_file(), f"missing compiler: {COMPILER}"
    check_abi_contracts()
    host = "windows" if os.name == "nt" else "linux"
    with tempfile.TemporaryDirectory(prefix="qi-m8-net-", ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        # Cross-compile both targets, even when only the host can run them.
        for target in ("windows", "linux"):
            suffix = ".exe" if target == "windows" else ""
            for source in ("net_server.dp", "net_client.dp", "net_api_smoke.dp"):
                build(source, work / f"{source}-{target}{suffix}", target)
        server_bin = work / ("server.exe" if host == "windows" else "server")
        client_bin = work / ("client.exe" if host == "windows" else "client")
        build("net_server.dp", server_bin, host)
        build("net_client.dp", client_bin, host)
        # A plain application must never acquire a WinSock import because the
        # compiler also embeds the optional network runtime source text.
        plain = work / ("plain.exe" if host == "windows" else "plain")
        compile_plain = subprocess.run([str(COMPILER), "build", "--target", host,
                                         "-o", str(plain), str(ROOT / "tests/e2e/pass/m33_array_length.dp")],
                                       cwd=ROOT, capture_output=True, text=True, timeout=90)
        assert compile_plain.returncode == 0, compile_plain.stdout + compile_plain.stderr
        assert b"ws2_32.dll" not in plain.read_bytes().lower(), "network import leaked into plain executable"
        if host == "windows":
            assert b"ws2_32.dll" in server_bin.read_bytes().lower(), "network image lacks WinSock import"
        api_smoke = work / ("net_api_smoke.dp-windows.exe" if host == "windows" else "net_api_smoke.dp-linux")
        probe = subprocess.run([str(api_smoke)], cwd=ROOT, capture_output=True, timeout=30)
        assert probe.returncode == 0 and probe.stdout.strip() == b"QI_M8_NET_API_SMOKE_OK", (probe.returncode, probe.stdout, probe.stderr)
        portfile = work / "port.txt"
        server = subprocess.Popen([str(server_bin), str(portfile)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 10
            # A file may exist before write_file() completes. Do not start the
            # client until the complete, newline-terminated port is visible.
            port_bytes = None
            while server.poll() is None and time.monotonic() < deadline:
                try:
                    value = portfile.read_bytes()
                    if value.endswith(b"\n") and value[:-1].isdigit():
                        port_bytes = value[:-1]
                        break
                except OSError:
                    pass
                time.sleep(0.04)
            if port_bytes is None:
                raise AssertionError(f"server did not publish complete port; exit status {server.poll()}")
            port = int(port_bytes)
            assert 0 < port <= 65535, port
            try:
                client = subprocess.run([str(client_bin), str(port)], cwd=ROOT,
                                        capture_output=True, timeout=8)
            except subprocess.TimeoutExpired as error:
                stdout, stderr = server.communicate(timeout=2) if server.poll() is not None else (b"", b"")
                raise AssertionError(f"client timeout! stdout={error.stdout!r} stderr={error.stderr!r}; server stdout={stdout!r} stderr={stderr!r}") from error
            stdout, stderr = server.communicate(timeout=20)
            assert client.returncode == 0, (client.returncode, client.stdout, client.stderr)
            assert server.returncode == 0, (server.returncode, stdout, stderr)
            assert client.stdout.strip() == b"QI_M8_CLIENT_OK", client.stdout
            assert stdout.strip() == b"QI_M8_SERVER_OK", stdout
            print(f"PASS M8 real two-process {host} TCP loopback: ephemeral port {port}, 64 KiB echo, EOF, both exit 0")
        finally:
            if server.poll() is None:
                server.kill()
            server.communicate(timeout=5)


if __name__ == "__main__":
    main()
