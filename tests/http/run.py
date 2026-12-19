#!/usr/bin/env python3
"""Real HTTP/1.1 requests against a Qi native server; build PE and ELF."""
from __future__ import annotations

import os
from queue import Empty, Queue
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'examples' / 'http_server.dp'
COMPILER = ROOT / 'build' / ('dopant.exe' if os.name == 'nt' else 'dopant')
HOST = 'windows' if os.name == 'nt' else 'linux'


# One socket per request: this HTTP/1.1 subset explicitly closes every response.
BIG_JSON = b'{"text":"' + b'x' * 4096 + b'"}'
UTF8_JSON = '{"text":"中文"}'.encode('utf-8')


def post(body: bytes, headers: bytes = b'Content-Type: application/json\r\n') -> bytes:
    return (b'POST /echo HTTP/1.1\r\nHost: localhost\r\n' + headers +
            b'Content-Length: ' + str(len(body)).encode() + b'\r\n\r\n' + body)


CASES = (
    ('root', b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n', 200, b'<h1>Hello from Dopant HTTP/1.1</h1>\n', False),
    ('health', b'GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n', 200, b'OK\n', False),
    ('lowercase Host', b'GET /health HTTP/1.1\r\nhost: localhost\r\n\r\n', 200, b'OK\n', False),
    ('token punctuation', b'GET /health HTTP/1.1\r\nHost: localhost\r\nX_Trace: pass\r\n\r\n', 200, b'OK\n', False),
    ('case-sensitive method', b'get /health HTTP/1.1\r\nHost: localhost\r\n\r\n', 405, b'Method Not Allowed\n', False),
    ('split TCP headers', b'GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n', 200, b'OK\n', True),
    ('HEAD', b'HEAD /health HTTP/1.1\r\nHost: localhost\r\n\r\n', 200, b'', False),
    ('not found', b'GET /missing HTTP/1.1\r\nHost: localhost\r\n\r\n', 404, b'Not Found\n', False),
    ('method not allowed', b'POST /health HTTP/1.1\r\nHost: localhost\r\nContent-Length: 0\r\n\r\n', 405, b'Method Not Allowed\n', False),
    ('JSON echo', post(b'{"x":1}'), 200, b'{"x":1}', False),
    ('JSON echo split body', post(b'{"x":1}'), 200, b'{"x":1}', True),
    ('JSON echo large multi-read', post(BIG_JSON), 200, BIG_JSON, False),
    ('JSON echo UTF-8', post(UTF8_JSON), 200, UTF8_JSON, False),
    ('JSON echo empty body', post(b''), 400, b'Bad Request\n', False),
    ('JSON echo invalid data', post(b'not json'), 400, b'Bad Request\n', False),
    ('JSON echo wrong content type', post(b'{"x":1}', b'Content-Type: text/plain\r\n'), 400, b'Bad Request\n', False),
    ('POST no length', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n\r\n', 400, b'Bad Request\n', False),
    ('POST truncated body', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: 9\r\n\r\n{"x":1}', 400, b'Bad Request\n', False),
    ('POST invalid length', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Length: +7\r\n\r\n', 400, b'Bad Request\n', False),
    ('POST negative length', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Length: -1\r\n\r\n', 400, b'Bad Request\n', False),
    ('POST duplicate length', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Length: 0\r\ncontent-length: 0\r\n\r\n', 400, b'Bad Request\n', False),
    ('POST length too large', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Length: 1048577\r\n\r\n', 413, b'Payload Too Large\n', False),
    ('POST length overflow', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Length: 99999999999999999999999999\r\n\r\n', 413, b'Payload Too Large\n', False),
    ('POST chunked unsupported', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n', 400, b'Bad Request\n', False),
    ('POST expect unsupported', b'POST /echo HTTP/1.1\r\nHost: localhost\r\nExpect: 100-continue\r\nContent-Length: 7\r\n\r\n', 400, b'Bad Request\n', False),
    ('missing host', b'GET / HTTP/1.1\r\nUser-Agent: tests\r\n\r\n', 400, b'Bad Request\n', False),
    ('duplicate Host', b'GET / HTTP/1.1\r\nHost: a\r\nHost: b\r\n\r\n', 400, b'Bad Request\n', False),
    ('invalid Host whitespace', b'GET / HTTP/1.1\r\nHost: a b\r\n\r\n', 400, b'Bad Request\n', False),
    ('duplicate Content-Length', b'GET / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 0\r\nContent-Length: 0\r\n\r\n', 400, b'Bad Request\n', False),
    ('wrong protocol', b'GET / HTTP/1.0\r\nHost: localhost\r\n\r\n', 505, b'HTTP Version Not Supported\n', False),
    ('oversized headers', b'GET / HTTP/1.1\r\nHost: localhost\r\nX-Fill: ' + b'a'*8300 + b'\r\n\r\n', 431, b'Request Header Fields Too Large\n', False),
    ('malformed header', b'GET / HTTP/1.1\r\nHost localhost\r\n\r\n', 400, b'Bad Request\n', False),
    ('bare LF', b'GET / HTTP/1.1\nHost: localhost\r\n\r\n', 400, b'Bad Request\n', False),
    ('request body unsupported', b'GET / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 2\r\n\r\n', 400, b'Bad Request\n', False),
    ('chunked request unsupported', b'GET / HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n', 400, b'Bad Request\n', False),
    ('request zero-body allowed', b'GET /health HTTP/1.1\r\nHost: localhost\r\nContent-Length: 0\r\n\r\n', 200, b'OK\n', False),
)


def compile_for(target: str, output: Path) -> None:
    proc = subprocess.run([str(COMPILER), 'build', '--target', target, '-o', str(output), str(SOURCE)],
                          cwd=ROOT, capture_output=True, text=True, timeout=40)
    assert proc.returncode == 0 and output.is_file(), (target, proc.stdout, proc.stderr)
    assert output.read_bytes().startswith(b'MZ' if target == 'windows' else b'\x7fELF')


def read_response(raw: bytes) -> tuple[int, dict[bytes, bytes], bytes]:
    head, separator, body = raw.partition(b'\r\n\r\n')
    assert separator, raw
    lines = head.split(b'\r\n')
    assert lines[0].startswith(b'HTTP/1.1 '), lines[0]
    status = int(lines[0].split(b' ')[1])
    headers = {}
    for line in lines[1:]:
        key, separator, value = line.partition(b': ')
        assert separator, line
        key = key.lower()
        assert key not in headers, (key, headers)
        headers[key] = value
    assert headers.get(b'connection') == b'close', headers
    assert headers.get(b'content-type'), headers
    return status, headers, body


def main() -> None:
    assert COMPILER.is_file(), f'run python build.py first ({COMPILER})'
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='qi-http11-', ignore_cleanup_errors=True) as work_name:
        work = Path(work_name)
        for target in ('windows', 'linux'):
            compile_for(target, work / ('http-' + target + ('.exe' if target == 'windows' else '')))
        program = work / ('http-' + HOST + ('.exe' if HOST == 'windows' else ''))
        server = subprocess.Popen([str(program), '0', str(len(CASES))], cwd=ROOT,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            # Bound the readiness wait; an unexpected server hang must not stall CI.
            ready_lines: Queue[bytes] = Queue()
            Thread(target=lambda: ready_lines.put(server.stdout.readline()), daemon=True).start()
            try:
                ready = ready_lines.get(timeout=5).decode('utf8').strip()
            except Empty as exc:
                raise AssertionError('Qi HTTP server did not publish a listening port in 5s') from exc
            assert ready.startswith('QI_HTTP_LISTEN '), (ready, server.poll())
            port = int(ready.removeprefix('QI_HTTP_LISTEN '))
            assert 0 < port <= 65535
            for name, request, expected_status, expected_body, split in CASES:
                with socket.create_connection(('127.0.0.1', port), timeout=5) as client:
                    client.settimeout(5)
                    if split:
                        cut = len(request) - 3  # even the CRLFCRLF terminator spans two reads
                        client.sendall(request[:cut])
                        time.sleep(0.03)
                        client.sendall(request[cut:])
                    else:
                        client.sendall(request)
                    client.shutdown(socket.SHUT_WR)
                    raw = b''
                    while chunk := client.recv(8192):
                        raw += chunk
                        assert len(raw) < 64_000, name
                    status, headers, body = read_response(raw)
                    assert status == expected_status, (name, status, expected_status, raw)
                    assert body == expected_body, (name, body, expected_body)
                    if status != 204:
                        expected_len = 3 if name == 'HEAD' else len(body)
                        assert headers.get(b'content-length') == str(expected_len).encode(), (name, headers)
                    if status == 405:
                        assert headers.get(b'allow') == b'GET, HEAD', (name, headers)
                    if name.startswith('JSON echo') and status == 200:
                        assert headers.get(b'content-type') == b'application/json', (name, headers)
                print('PASS HTTP/1.1', name, '=>', status)
            stdout, stderr = server.communicate(timeout=6)
            assert server.returncode == 0, (server.returncode, stdout, stderr)
            assert not stderr, stderr
            print(f'PASS Qi native {HOST} HTTP/1.1: {len(CASES)} real socket requests, PE/ELF builds')
        finally:
            if server.poll() is None:
                server.kill()
            server.communicate(timeout=5)


if __name__ == '__main__':
    main()
