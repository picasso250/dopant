#!/usr/bin/env python3
"""Parity verification and alternating head-to-head benchmark:
   Dopant dgrep (pure fallback vs original built-in AVX2 .asm) vs ripgrep (-F).

Honest scope: fixed-string single-file literal search only (no regex,
no .gitignore, no Unicode case folding). Reports startup overhead separately
from 50 MiB and 200 MiB workloads, and tests both default rg and rg --mmap.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BENCH_DIR = ROOT / "build" / "dgrep-bench"
DGREP = BENCH_DIR / ("dgrep.exe" if os.name == "nt" else "dgrep")
RG = ROOT / "build" / "bench-tools" / ("rg.exe" if os.name == "nt" else "rg")


def find_rg() -> Path:
    if RG.is_file():
        return RG
    found = shutil.which("rg")
    if found:
        return Path(found)
    raise SystemExit("ripgrep (rg) not found; install rg or place it at build/bench-tools/rg(.exe)")


def build_dgrep() -> None:
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    compiler = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
    subprocess.run([str(compiler), "build", "-o", str(DGREP), str(HERE)], cwd=ROOT, check=True)


def run_cmd(cmd: list[str]) -> tuple[int, bytes, float]:
    t0 = time.perf_counter_ns()
    p = subprocess.run(cmd, capture_output=True)
    dt = (time.perf_counter_ns() - t0) / 1e9
    return p.returncode, p.stdout, dt


def verify_parity(rg: Path) -> None:
    with tempfile.TemporaryDirectory(dir=BENCH_DIR) as tmp:
        d = Path(tmp)
        samples = {
            "empty.log": b"",
            "no_trailing_nl.log": b"alpha beta\nERROR timeout here\nlast line ERROR timeout",
            "boundaries.log": (
                b"A" * 31 + b"X" + b"\n"
                + b"B" * 32 + b"XY" + b"\n"
                + b"C" * 63 + b"XYZ" + b"\n"
                + b"D" * 64 + b"NEEDLE_AT_64" + b"\n"
                + b"E" * 127 + b"NEEDLE_AT_127" + b"\n"
                + b"dup MATCH one MATCH two MATCH\n"
                + b"near_miss: ERROR timeouX not it\n"
                + b"real_hit: ERROR timeout ok\n"
                + b"1234567890" * 20 + b"LONG_LINE_HIT_END\n"
            ),
        }
        for name, data in samples.items():
            (d / name).write_bytes(data)

        cases = [
            ("empty.log", "ERROR"),
            ("no_trailing_nl.log", "ERROR timeout"),
            ("no_trailing_nl.log", "missing"),
            ("boundaries.log", "X"),
            ("boundaries.log", "XY"),
            ("boundaries.log", "XYZ"),
            ("boundaries.log", "NEEDLE_AT_64"),
            ("boundaries.log", "NEEDLE_AT_127"),
            ("boundaries.log", "MATCH"),
            ("boundaries.log", "ERROR timeout"),
            ("boundaries.log", "LONG_LINE_HIT_END"),
            ("boundaries.log", "NO_SUCH_PATTERN_ANYWHERE"),
        ]
        for fname, pat in cases:
            fp = str(d / fname)
            for count_flag in ([], ["-c"]):
                rc_rg, out_rg, _ = run_cmd([str(rg), "-F", "--no-line-number", "--color=never", "--threads=1", *count_flag, pat, fp])
                rc_avx, out_avx, _ = run_cmd([str(DGREP), *count_flag, pat, fp])
                rc_pure, out_pure, _ = run_cmd([str(DGREP), "--pure", *count_flag, pat, fp])
                assert (rc_avx, out_avx) == (rc_rg, out_rg), (fname, pat, count_flag, rc_rg, rc_avx)
                assert (rc_pure, out_pure) == (rc_rg, out_rg), (fname, pat, count_flag, rc_rg, rc_pure)
    print(f"PASS parity: 24 edge-case checks (byte-identical stdout & exit codes vs {rg.name})")


def ensure_50mb_log() -> Path:
    log_path = BENCH_DIR / "server_50mb.log"
    if log_path.is_file() and log_path.stat().st_size >= 50 * 1024 * 1024:
        return log_path
    rng = random.Random(20261225)
    endpoints = [
        "GET /api/v2/items?page=1 HTTP/1.1 200",
        "POST /api/v2/orders HTTP/1.1 201",
        "GET /api/v2/users/profile HTTP/1.1 200",
        "GET /healthz HTTP/1.1 200",
        "PUT /api/v2/sessions/refresh HTTP/1.1 204",
        "GET /static/app.bundle.js HTTP/1.1 304",
        "POST /api/v2/metrics/ingest HTTP/1.1 202",
        "GET /api/v2/search?q=compiler HTTP/1.1 200",
    ]
    chunks: list[bytes] = []
    total = 0
    target = 50 * 1024 * 1024
    line_no = 0
    while total < target:
        ts = f"2026-12-25T{(line_no // 36000) % 24:02d}:{(line_no // 600) % 60:02d}:{(line_no // 10) % 60:02d}.{line_no % 1000:03d}Z"
        r = line_no % 1009
        if r == 73:
            line = f"{ts} level=ERROR service=gateway req={line_no:07d} msg=\"ERROR upstream timeout after 5000ms\" node=edge-{line_no % 16:02d}\n"
        elif r in (19, 311, 701):
            line = f"{ts} level=WARN service=proxy req={line_no:07d} status=503 Service Unavailable retry=1 latency_ms=1420\n"
        else:
            ep = endpoints[rng.randrange(len(endpoints))]
            line = f"{ts} level=INFO service=edge req={line_no:07d} \"{ep}\" bytes={200 + (line_no * 37) % 9000} latency_ms={1 + (line_no % 45)}\n"
        b = line.encode("ascii")
        chunks.append(b)
        total += len(b)
        line_no += 1
    log_path.write_bytes(b"".join(chunks))
    print(f"Generated {log_path.name}: {log_path.stat().st_size:,} bytes ({line_no:,} lines)")
    return log_path


def bench_workload(
    rg: Path,
    log_path: Path,
    label: str,
    pattern: str,
    count_only: bool,
    rounds: int = 15,
    measure_pure: bool = True,
) -> dict[str, float]:
    flags = ["-c"] if count_only else []
    tools = [
        ("dgrep (AVX2 .asm)", [str(DGREP), *flags, pattern, str(log_path)]),
        ("rg -F --mmap", [str(rg), "-F", "--mmap", "--no-line-number", "--color=never", *flags, pattern, str(log_path)]),
        ("rg -F (default)", [str(rg), "-F", "--no-line-number", "--color=never", *flags, pattern, str(log_path)]),
    ]
    ref_rc, ref_out, _ = run_cmd(tools[1][1])
    ref_hash = hashlib.sha256(ref_out).hexdigest()

    pure_med = 0.0
    if measure_pure:
        pure_times = []
        for _ in range(3):
            rc, out, dt = run_cmd([str(DGREP), "--pure", *flags, pattern, str(log_path)])
            assert rc == ref_rc and hashlib.sha256(out).hexdigest() == ref_hash, f"pure mismatch on {label}"
            pure_times.append(dt)
        pure_med = statistics.median(pure_times)

    times: dict[str, list[float]] = {name: [] for name, _ in tools}
    for r in range(rounds):
        order = tools[r % len(tools):] + tools[:r % len(tools)]
        for name, cmd in order:
            rc, out, dt = run_cmd(cmd)
            assert rc == ref_rc and hashlib.sha256(out).hexdigest() == ref_hash, f"{name} mismatch on {label}"
            times[name].append(dt)

    size_mib = log_path.stat().st_size / (1024 * 1024)
    avx_med = statistics.median(times["dgrep (AVX2 .asm)"])
    rgm_med = statistics.median(times["rg -F --mmap"])
    rgd_med = statistics.median(times["rg -F (default)"])
    print(f"\n=== {label} (pattern={pattern!r}, stdout={len(ref_out):,} B, sha256={ref_hash[:12]}) ===")
    if measure_pure:
        print(f"  dgrep --pure     : {pure_med*1000:7.2f} ms ({size_mib/pure_med:7.1f} MiB/s)")
        pure_note = f"{pure_med/avx_med:5.1f}x vs pure | "
    else:
        pure_note = ""
    rate_avx = f" ({size_mib/avx_med:7.1f} MiB/s)" if size_mib >= 1.0 else ""
    rate_rgm = f" ({size_mib/rgm_med:7.1f} MiB/s)" if size_mib >= 1.0 else ""
    rate_rgd = f" ({size_mib/rgd_med:7.1f} MiB/s)" if size_mib >= 1.0 else ""
    print(f"  dgrep (AVX2 .asm): {avx_med*1000:7.2f} ms{rate_avx}  [{pure_note}{rgm_med/avx_med:.2f}x vs rg --mmap | {rgd_med/avx_med:.2f}x vs rg]")
    print(f"  rg -F --mmap     : {rgm_med*1000:7.2f} ms{rate_rgm}")
    print(f"  rg -F (default)  : {rgd_med*1000:7.2f} ms{rate_rgd}")
    return {"avx": avx_med, "rg_mmap": rgm_med, "rg_def": rgd_med, "pure": pure_med}


def main() -> int:
    rg = find_rg()
    build_dgrep()
    rg_ver = subprocess.check_output([str(rg), "--version"], text=True).splitlines()[0]
    print(f"dgrep binary: {DGREP.stat().st_size:,} bytes | {rg_ver} ({rg.stat().st_size:,} bytes)")
    verify_parity(rg)
    log50 = ensure_50mb_log()

    tiny = BENCH_DIR / "tiny.log"
    tiny.write_bytes(b"hello world\nERROR upstream timeout\n")
    try:
        startup = bench_workload(rg, tiny, "Startup baseline (35 B file, -c)", "ERROR upstream timeout", count_only=True, rounds=11, measure_pure=False)
    finally:
        tiny.unlink(missing_ok=True)

    bench_workload(rg, log50, "50 MiB log: print matching lines", "ERROR upstream timeout", count_only=False)
    bench_workload(rg, log50, "50 MiB log: count rare error (-c)", "ERROR upstream timeout", count_only=True)
    bench_workload(rg, log50, "50 MiB log: miss (0 hits, -c)", "FATAL_KERNEL_PANIC_XYZ", count_only=True)

    log200 = BENCH_DIR / "server_200mb.log"
    log200.write_bytes(log50.read_bytes() * 4)
    try:
        r200 = bench_workload(rg, log200, "200 MiB log: count rare error (-c)", "ERROR upstream timeout", count_only=True, rounds=11, measure_pure=False)
        net_avx = r200["avx"] - startup["avx"]
        net_rgm = r200["rg_mmap"] - startup["rg_mmap"]
        print(f"\n=== 200 MiB steady-state (total minus 35 B startup) ===")
        print(f"  dgrep (AVX2 .asm): {net_avx*1000:7.2f} ms ({200.0/net_avx:7.1f} MiB/s)  [{net_rgm/net_avx:.2f}x vs rg --mmap]")
        print(f"  rg -F --mmap     : {net_rgm*1000:7.2f} ms ({200.0/net_rgm:7.1f} MiB/s)")
    finally:
        log200.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
