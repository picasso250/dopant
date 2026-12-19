#!/usr/bin/env python3
"""Single-thread nonblocking poll demo: real sockets and cross-target compilation."""
from __future__ import annotations

import os
from pathlib import Path
import queue
import socket
import subprocess
import tempfile
import threading
import time

try:
    import psutil  # optional RSS snapshot; no extra dependency required in CI
except ImportError:
    psutil = None

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
SOURCE = ROOT / "examples" / "http_coop_server.dp"
TARGET = "windows" if os.name == "nt" else "linux"
GET = b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n"
PARTIAL = b"GET /health HTTP/1.1\r\nHost: localhost\r\nX-Slow: "
MAX_RESPONSE_SECONDS = 1.5


def compile_for(target: str, output: Path, source: Path) -> None:
    command = [str(COMPILER), "build", "--target", target, "-o", str(output), str(source)]
    result = subprocess.run(command, capture_output=True, text=True, cwd=ROOT, timeout=40)
    assert result.returncode == 0 and output.is_file(), (command, result.stdout, result.stderr)
    assert output.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")


def start(exe: Path, completed: int):
    proc = subprocess.Popen([str(exe), "0", str(completed)], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = queue.Queue()
    threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
    try:
        line = lines.get(timeout=5).decode("utf-8").strip()
    except queue.Empty as exc:
        raise AssertionError("Qi server did not become ready") from exc
    assert line.startswith("QI_COOP_LISTEN "), (line, proc.poll())
    port = int(line.split()[-1])
    return proc, port


def read_complete(sock: socket.socket) -> bytes:
    sock.settimeout(5)
    data = b""
    while chunk := sock.recv(4096):
        data += chunk
        assert len(data) <= 65536
    status = data.split(b"\r\n", 1)[0]
    assert status == b"HTTP/1.1 200 OK", data
    head, sep, body = data.partition(b"\r\n\r\n")
    assert sep and body == b"OK\n", data
    assert b"Content-Length: 3\r\n" in head + b"\r\n"
    assert b"Connection: close\r\n" in head + b"\r\n"
    return data


def connect(port: int) -> socket.socket:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    return sock


def get_health(port: int) -> float:
    start = time.perf_counter()
    with connect(port) as c:
        c.sendall(GET)
        c.shutdown(socket.SHUT_WR)
        read_complete(c)
    return time.perf_counter() - start


def done(proc: subprocess.Popen, expected: int, peak_min: int):
    out, err = proc.communicate(timeout=8)
    assert proc.returncode == 0, (proc.returncode, out, err)
    assert not err, err
    line = out.decode("utf-8").strip()
    assert line.startswith("QI_COOP_DONE served="), line
    fields = dict(kv.split("=") for kv in line.split()[1:])
    assert int(fields["served"]) == expected, line
    assert int(fields["peak"]) >= peak_min, line
    return line


def test_slow_first(exe: Path):
    proc, port = start(exe, 2)
    try:
        with connect(port) as a:
            a.sendall(PARTIAL)
            time.sleep(0.08)  # ensure A's incomplete request has arrived
            b_latency = get_health(port)
            assert b_latency < MAX_RESPONSE_SECONDS, b_latency
            a.settimeout(0.05)
            try:
                unexpected = a.recv(1)
                raise AssertionError(f"A should still be pending: {unexpected!r}")
            except socket.timeout:
                pass
            a.sendall(b"yes\r\n\r\n")
            a.shutdown(socket.SHUT_WR)
            read_complete(a)
        line = done(proc, 2, 2)
        print(f"PASS slow A cannot block B: B={b_latency*1000:.1f} ms ({line})", flush=True)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=3)


def test_hundred_slow(exe: Path):
    proc, port = start(exe, 2)
    clients = []
    try:
        for i in range(100):
            sock = connect(port)
            sock.sendall(PARTIAL)
            clients.append(sock)
            if (i + 1) % 25 == 0:
                time.sleep(0.01)
        time.sleep(0.25)
        rss_kib = (psutil.Process(proc.pid).memory_info().rss // 1024
                   if psutil is not None else None)
        latency = get_health(port)
        assert latency < MAX_RESPONSE_SECONDS, latency
        second = get_health(port)
        assert second < MAX_RESPONSE_SECONDS, second
        line = done(proc, 2, 100)
        rss_part = f" RSS_snapshot={rss_kib} KiB" if rss_kib is not None else ""
        print(f"PASS 100 stalled clients: B={latency*1000:.1f} ms "
              f"C={second*1000:.1f} ms{rss_part} ({line})", flush=True)
    finally:
        for sock in clients:
            sock.close()
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=3)


def test_timeout(exe: Path):
    proc, port = start(exe, 1)
    try:
        with connect(port) as a:
            a.sendall(PARTIAL)
            # The idle socket should be closed by the nonblocking event loop.
            a.settimeout(6)
            start_time = time.monotonic()
            data = a.recv(100)
            elapsed = time.monotonic() - start_time
            assert data == b"", data
            assert 2.5 <= elapsed < 5.0, elapsed
        latency = get_health(port)
        assert latency < MAX_RESPONSE_SECONDS, latency
        line = done(proc, 1, 1)
        print(f"PASS idle timeout: {elapsed:.2f} seconds, B={latency*1000:.1f} ms ({line})",
              flush=True)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=3)


def main(source: Path = SOURCE):
    assert source.is_file(), source
    assert COMPILER.is_file(), f"compiler missing: {COMPILER}"
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="qi-netpoll-",
                                     ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        for target in ("windows", "linux"):
            suffix = ".exe" if target == "windows" else ""
            compile_for(target, root / ("server-" + target + suffix), source)
            compile_for(target, root / ("would-block-" + target + suffix),
                        ROOT / "tests/netpoll/would_block.dp")
        probe = root / ("would-block-" + TARGET + (".exe" if TARGET == "windows" else ""))
        result = subprocess.run([str(probe)], cwd=ROOT, capture_output=True, timeout=15)
        assert result.returncode == 0 and result.stdout.strip() == b"QI_NETPOLL_WOULDBLOCK_OK",             (result.returncode, result.stdout, result.stderr)
        print("PASS nonblocking accept/read, WouldBlock mapping, EOF vs none, hard errors", flush=True)
        exe = root / ("server-" + TARGET + (".exe" if TARGET == "windows" else ""))
        test_slow_first(exe)
        test_hundred_slow(exe)
        test_timeout(exe)
        print(f"PASS Qi native {TARGET} readiness server ({source.name}); PE/ELF built; "
              f"native binary={exe.stat().st_size} bytes", flush=True)


if __name__ == "__main__":
    main()
