#!/usr/bin/env python3
"""Experimental ordinary Qi fs/os packages, cross-target build and native smoke."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def run_build_and_smoke(
    compiler: Path,
    host: str,
    src_name: str,
    bin_stem: str,
    expected_stdout: bytes,
    pass_line: str | None = None,
    check_magic: bool = False,
) -> tuple[str, float, str]:
    t0 = time.perf_counter()
    src = HERE / src_name
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        for target in ("windows", "linux"):
            suffix = ".exe" if target == "windows" else ""
            binary = Path(directory) / f"{bin_stem}-{target}{suffix}"
            proc = subprocess.run(
                [str(compiler), "build", "--target", target, "-o", str(binary), str(src)],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            if proc.returncode != 0 or not binary.is_file():
                raise AssertionError(f"{src_name} ({target}) build failed:\n{proc.stdout}{proc.stderr}")
            if check_magic:
                data = binary.read_bytes()
                assert data[:2] == (b"MZ" if target == "windows" else b"\x7fE"), target
            if target == host:
                run = subprocess.run([str(binary)], cwd=ROOT, capture_output=True, timeout=30)
                if run.returncode != 0 or run.stdout.strip() != expected_stdout.strip():
                    raise AssertionError(
                        f"{src_name} run failed: rc={run.returncode} out={run.stdout!r} err={run.stderr!r}"
                    )
    return src_name, time.perf_counter() - t0, pass_line or ""


def run_script(label: str, script: Path, extra_args: list[str], timeout: int) -> tuple[str, float, str]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(script), *extra_args],
        cwd=ROOT, capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise AssertionError(f"{label} failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return label, time.perf_counter() - t0, proc.stdout.strip()


def default_jobs() -> int:
    env_val = os.environ.get("DOPANT_STDLIB_JOBS")
    if env_val:
        try:
            return max(1, int(env_val))
        except ValueError:
            pass
    return max(1, min(os.cpu_count() or 1, 8))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stress", action="store_true", help="run full Base64/JSON randomized differential counts")
    parser.add_argument("-j", "--jobs", type=int, default=default_jobs(), help="max parallel sub-suites")
    args = parser.parse_args()

    compiler = compiler_path()
    host = "linux" if sys.platform.startswith("linux") else "windows"
    stress_args = ["--stress"] if args.stress else []

    # Order slower suites first so parallel execution minimizes tail latency.
    tasks = [
        ("json", lambda: run_script("json", HERE / "json_run.py", stress_args, 600)),
        ("base64", lambda: run_script("base64", HERE / "base64_run.py", stress_args, 240)),
        ("csv", lambda: run_script("csv", HERE / "csv_run.py", [], 180)),
        ("flate", lambda: run_script("flate", HERE / "flate_run.py", [], 240)),
        ("gzip", lambda: run_script("gzip", HERE / "gzip_run.py", [], 240)),
        ("zip", lambda: run_script("zip", HERE / "zip_run.py", [], 240)),
        ("tar", lambda: run_script("tar", HERE / "tar_run.py", [], 240)),
        ("os", lambda: run_script("os", HERE / "os_run.py", [], 120)),
        ("ffi_utf16", lambda: run_script("ffi_utf16", HERE / "ffi_utf16_run.py", [], 180)),
        ("strings_time", lambda: run_script("strings_time", HERE / "strings_time_run.py", [], 180)),
        ("binary", lambda: run_script("binary", HERE / "binary_run.py", [], 180)),
        ("crc32", lambda: run_script("crc32", HERE / "crc32_run.py", [], 120)),
        ("path", lambda: run_script("path", HERE / "path_run.py", [], 120)),
        ("checked", lambda: run_script("checked", HERE / "checked_run.py", [], 90)),
        ("gc", lambda: run_script("gc", HERE / "gc_run.py", [], 120)),
        ("flag", lambda: run_script("flag", HERE / "flag_run.py", [], 120)),
        ("smoke", lambda: run_build_and_smoke(
            compiler, host, "smoke.dp", "stdlib", b"QI_STDLIB_PROTOTYPE_OK", check_magic=True,
        )),
        ("io_stream", lambda: run_build_and_smoke(
            compiler, host, "io_stream.dp", "io-stream", b"QI_IO_STREAM_OK",
            "PASS io: closure adapters, short reads/writes, bounds, errors, memory/file/TCP streams",
        )),
        ("fs_incremental", lambda: run_build_and_smoke(
            compiler, host, "fs_incremental.dp", "fs-incremental", b"QI_FS_INCREMENTAL_OK",
            "PASS fs incremental: stat/append/read_all/rename, UTF-8 path, EOF, errors, replacement",
        )),
        ("file_handle", lambda: run_build_and_smoke(
            compiler, host, "file_handle.dp", "file-handle", b"QI_FS_FILE_OK",
            "PASS fs.File: modes, cursor, EOF, sync, truncate, aliases, explicit close, GC and borrowed io adapters",
        )),
    ]

    workers = max(1, min(args.jobs, len(tasks)))
    t0 = time.perf_counter()
    if workers == 1:
        results = [fn() for _, fn in tasks]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(fn) for _, fn in tasks]
            results = [f.result() for f in futures]

    for _, _, out in results:
        if out:
            print(out)
    wall = time.perf_counter() - t0
    print(f"PASS stdlib prototype: ordinary packages; Windows/Linux images; "
          f"native fs/os/flag/csv/base64/json semantics ({wall:.2f}s, -j {workers})")


if __name__ == "__main__":
    main()
