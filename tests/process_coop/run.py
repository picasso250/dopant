#!/usr/bin/env python3
"""Compare synchronous child wait versus pollable std/process in a Qi HTTP loop."""
from __future__ import annotations
import os
from pathlib import Path
from queue import Queue, Empty
import socket
import subprocess
import tempfile
from threading import Thread
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
TARGET = "windows" if os.name == "nt" else "linux"


def compile_for(target: str, source: Path, output: Path):
    result = subprocess.run(
        [str(COMPILER), "build", "--target", target, "-o", str(output), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=40)
    assert result.returncode == 0 and output.is_file(), (
        target, source, result.stdout, result.stderr)
    assert output.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")


def exchange(port: int, path: str):
    t0 = perf_counter()
    with socket.create_connection(("127.0.0.1", port), timeout=4) as s:
        s.settimeout(18)
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode("ascii"))
        raw = bytearray()
        while part := s.recv(4096):
            raw.extend(part)
            assert len(raw) < 8192
    elapsed = perf_counter() - t0
    head, delimiter, body = bytes(raw).partition(b"\r\n\r\n")
    assert delimiter and b"Connection: close" in head
    assert b"Content-Length: " + str(len(body)).encode() in head
    return elapsed, int(head.split(b"\r\n", 1)[0].split()[1]), body


def cancelled_client_test(server: Path, child: Path):
    """RST a client during a child job; the child must be killed and reaped promptly."""
    import struct
    proc = subprocess.Popen(
        [str(server), str(child)], cwd=ROOT,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = Queue()
    captured = []

    def collect():
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf8", errors="replace").strip()
            captured.append(line)
            lines.put(line)

    reader = Thread(target=collect, daemon=True)
    reader.start()
    try:
        ready = lines.get(timeout=5)
        assert ready.startswith("QI_ASYNC_PROCESS_LISTEN "), (ready, proc.poll())
        port = int(ready.split()[-1])
        sock = socket.create_connection(("127.0.0.1", port), timeout=4)
        sock.sendall(b"GET /slow HTTP/1.1\r\nHost: localhost\r\n\r\n")
        assert lines.get(timeout=4) == "QI_PROCESS_SPAWNED", captured
        # RST, not a half-close: explicitly abandon the response.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
        sock.close()
        found = lines.get(timeout=5)
        assert found == "QI_PROCESS_ORPHAN_REAPED", (
            "abandoned child wasn't reaped promptly", found, captured)

        for _ in range(3):
            elapsed, status, body = exchange(port, "/health")
            assert status == 200 and body == b"ok\n"
            assert elapsed < 1.5, elapsed

        _, stderr = proc.communicate(timeout=5)
        reader.join(timeout=2)
        assert proc.returncode == 0 and not stderr, (proc.returncode, stderr)
        assert any("QI_ASYNC_PROCESS_DONE served=3" in l and "reaped=1" in l
                   for l in captured), captured
        print("PASS disconnected client: child terminated/reaped; server stayed responsive", flush=True)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=5)
        reader.join(timeout=2)


def main():
    assert COMPILER.is_file(), f"compiler missing: {COMPILER}"
    with tempfile.TemporaryDirectory(prefix="qi-process-coop-", dir=ROOT / "build",
                                     ignore_cleanup_errors=True) as temporary:
        out = Path(temporary)
        for target in ("windows", "linux"):
            suffix = ".exe" if target == "windows" else ""
            compile_for(target, ROOT / "examples" / "blocking_child.dp",
                        out / ("child-" + target + suffix))
            compile_for(target, ROOT / "examples" / "process_coop_server.dp",
                        out / ("server-" + target + suffix))
        suffix = ".exe" if TARGET == "windows" else ""
        child = out / ("child-" + TARGET + suffix)
        server = out / ("server-" + TARGET + suffix)
        proc = subprocess.Popen(
            [str(server), str(child)], cwd=ROOT,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        lines = Queue()
        observed_lines = []

        def read_lines():
            for raw in iter(proc.stdout.readline, b""):
                line = raw.decode("utf8", errors="replace").strip()
                observed_lines.append(line)
                lines.put(line)

        reader = Thread(target=read_lines, daemon=True)
        reader.start()
        try:
            try:
                ready = lines.get(timeout=5)
            except Empty as exc:
                raise AssertionError("Qi did not report a bound port") from exc
            assert ready.startswith("QI_ASYNC_PROCESS_LISTEN "), (ready, proc.poll())
            port = int(ready.split()[-1])

            baseline, status, body = exchange(port, "/health")
            assert status == 200 and body == b"ok\n"
            assert baseline < 1.5, baseline

            results = Queue()

            def request_a():
                try:
                    results.put(exchange(port, "/slow"))
                except Exception as exc:
                    results.put(exc)

            worker = Thread(target=request_a, daemon=True)
            worker.start()
            try:
                spawned = lines.get(timeout=4)
            except Empty as exc:
                raise AssertionError("Qi did not spawn external child") from exc
            assert spawned == "QI_PROCESS_SPAWNED", (spawned, proc.poll())

            wait_b, status_b, body_b = exchange(port, "/health")
            assert status_b == 200 and body_b == b"ok\n"
            assert wait_b < 1.5, f"B stalled for {wait_b:.3f}s while child ran"

            try:
                answer = results.get(timeout=15)
            except Empty as exc:
                raise AssertionError("A did not complete after 10-second child") from exc
            assert not isinstance(answer, Exception), answer
            wait_a, status_a, body_a = answer
            assert 8.0 <= wait_a <= 15.0, wait_a
            assert status_a == 200 and body_a == b"slow-done\n", (status_a, body_a)

            stdout, stderr = proc.communicate(timeout=4)
            reader.join(timeout=2)
            assert proc.returncode == 0, (proc.returncode, stdout, stderr)
            assert not stderr, stderr
            output = "\n".join(observed_lines)
            assert "QI_ASYNC_PROCESS_DONE served=3" in output, output

            print(f"CONTROL /health: {baseline:.3f}s (HTTP 200)", flush=True)
            print(f"PROCESS /slow A: {wait_a:.3f}s (HTTP 200)", flush=True)
            print(f"PROCESS /health B: {wait_b:.3f}s (HTTP 200, during A)", flush=True)
            print("PASS: std/process.try_wait keeps other Qi HTTP clients responsive", flush=True)
            print("Both Windows PE and Linux ELF built; only native host was executed", flush=True)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)
            reader.join(timeout=3)

        cancelled_client_test(server, child)


if __name__ == "__main__":
    main()
