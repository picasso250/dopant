#!/usr/bin/env python3
"""Demonstrate a real 10-second child process blocking Qi's cooperative HTTP handler.

No tool-mcp services are invoked. Only ephemeral 127.0.0.1 TCP ports are used.
"""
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
NATIVE_TARGET = "windows" if os.name == "nt" else "linux"


def build(target: str, source: Path, output: Path):
    result = subprocess.run(
        [str(COMPILER), "build", "--target", target, "-o", str(output), str(source)],
        cwd=ROOT, text=True, capture_output=True, timeout=40,
    )
    assert result.returncode == 0 and output.is_file(), (result.stdout, result.stderr)
    assert output.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")


def exchange(port: int, path: str, timeout: float = 19.0):
    t0 = perf_counter()
    with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
        s.settimeout(timeout)
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode("ascii"))
        raw = b""
        while part := s.recv(4096):
            raw += part
            assert len(raw) < 4096, "unexpectedly large response"
    elapsed = perf_counter() - t0
    if not raw:
        return elapsed, "peer closed without response", b""
    head, sep, body = raw.partition(b"\r\n\r\n")
    assert sep, raw
    status = int(head.split(b"\r\n", 1)[0].split()[1])
    assert b"Connection: close" in head, head
    assert b"Content-Length: " + str(len(body)).encode("ascii") in head, head
    return elapsed, status, body


def main():
    assert COMPILER.is_file(), f"run python build.py first ({COMPILER})"
    with tempfile.TemporaryDirectory(prefix="qi-handler-blocking-", dir=ROOT / "build",
                                     ignore_cleanup_errors=True) as temp:
        path = Path(temp)
        for target in ("windows", "linux"):
            suffix = ".exe" if target == "windows" else ""
            build(target, ROOT / "examples" / "blocking_child.dp", path / ("child-" + target + suffix))
            build(target, ROOT / "examples" / "blocking_handler", path / ("server-" + target + suffix))
        suffix = ".exe" if NATIVE_TARGET == "windows" else ""
        server = path / ("server-" + NATIVE_TARGET + suffix)
        child = path / ("child-" + NATIVE_TARGET + suffix)
        proc = subprocess.Popen(
            [str(server), str(child)], cwd=ROOT,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        events = Queue()

        def stdout_reader():
            for line in iter(proc.stdout.readline, b""):
                events.put(line.decode("utf8", errors="replace").strip())

        reader = Thread(target=stdout_reader, daemon=True)
        reader.start()
        try:
            try:
                ready = events.get(timeout=5.0)
            except Empty as exc:
                raise AssertionError("Qi server did not announce port") from exc
            assert ready.startswith("QI_BLOCKING_LISTEN "), (ready, proc.poll())
            port = int(ready.split()[-1])

            control_elapsed, control_status, control_body = exchange(port, "/health")
            assert control_status == 200 and control_body == b"ok\n"
            assert control_elapsed < 1.5, f"healthy baseline too slow: {control_elapsed:.3f}s"
            print(f"CONTROL /health: {control_elapsed:.3f}s, HTTP {control_status}", flush=True)

            a_result = Queue()

            def slow_request():
                try:
                    a_result.put(exchange(port, "/slow"))
                except Exception as exc:
                    a_result.put(exc)

            worker = Thread(target=slow_request, daemon=True)
            worker.start()
            try:
                entered = events.get(timeout=4.0)
            except Empty as exc:
                raise AssertionError("slow handler never started") from exc
            assert entered == "QI_SLOW_HANDLER_ENTER", (entered, proc.poll())
            # At this point the handler has entered its synchronous child invocation.
            b_elapsed, b_status, b_body = exchange(port, "/health")
            assert b_status == 200 and b_body == b"ok\n", (b_status, b_body)
            assert b_elapsed >= 7.0, (
                f"expected the child to block the event loop, but B took {b_elapsed:.3f}s"
            )
            assert b_elapsed < 18.5, f"B latency exceeded child's 16s timeout: {b_elapsed:.3f}s"

            try:
                slow = a_result.get(timeout=4.0)
            except Empty as exc:
                raise AssertionError("client A did not finish or close after child exit") from exc
            assert not isinstance(slow, Exception), slow
            a_elapsed, a_status, a_body = slow
            assert a_elapsed >= 8.0, f"real external child did not wait ten seconds: {a_elapsed:.3f}s"
            assert a_status == 200 and a_body == b"slow-done\n", (a_status, a_body)
            assert proc.poll() is None, "experimental server crashed"

            print(f"EXPERIMENT /slow (A): {a_elapsed:.3f}s; outcome={a_status}", flush=True)
            print(f"EXPERIMENT /health (B, sent while A runs): {b_elapsed:.3f}s, HTTP {b_status}", flush=True)
            print("PASS: synchronous external process blocks all cooperative HTTP handlers", flush=True)
            print("FINDING: A now completes (idle-clock fixed), but unrelated B still waited", flush=True)
            print("Both Windows PE and Linux ELF built; only native host was executed", flush=True)
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3.0)
            reader.join(timeout=2.0)
            err = proc.stderr.read()
            if err:
                print("Qi stderr:", err.decode("utf8", errors="replace")[:2000], flush=True)


if __name__ == "__main__":
    main()
