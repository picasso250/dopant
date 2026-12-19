#!/usr/bin/env python3
"""Exercise a real Qi process watchdog, with opt-in external Go project tests."""
from __future__ import annotations

import argparse
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
TARGET = "windows" if os.name == "nt" else "linux"


def build(target: str, source: Path, dest: Path) -> None:
    result = subprocess.run(
        [str(COMPILER), "build", "--target", target, "-o", str(dest), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=45,
    )
    assert result.returncode == 0 and dest.is_file(), (result.stdout, result.stderr)
    assert dest.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")


def invoke(runner: Path, timeout: int, executable: Path, *args: str, expected: int) -> None:
    started = time.monotonic()
    result = subprocess.run(
        [str(runner), str(timeout), str(executable), *args],
        cwd=ROOT, capture_output=True, text=True, timeout=200,
    )
    elapsed = time.monotonic() - started
    assert result.returncode == expected, (expected, result.returncode, result.stdout, result.stderr)
    assert f"QI_JOB_RESULT timeout={int(expected == 124)}" in result.stdout, result.stdout
    print(f"PASS Qi job timeout={timeout} ms, status={expected}, wall={elapsed:.2f}s", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--go-project", type=Path, help="opt-in real Go repo for 'go test ./...'")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="qi-real-job-", dir=ROOT / "build",
                                     ignore_cleanup_errors=True) as temporary:
        work = Path(temporary)
        for target in ("windows", "linux"):
            suffix = ".exe" if target == "windows" else ""
            build(target, ROOT / "examples" / "guarded_run.dp", work / ("guard-" + target + suffix))
            build(target, ROOT / "tests" / "process" / "child.dp", work / ("child-" + target + suffix))
        suffix = ".exe" if TARGET == "windows" else ""
        runner = work / ("guard-" + TARGET + suffix)
        child = work / ("child-" + TARGET + suffix)
        invoke(runner, 3000, child, "sleep", "25", expected=0)
        invoke(runner, 3000, child, "exit7", expected=7)
        invoke(runner, 200, child, "sleep", "5000", expected=124)
        if args.go_project:
            project = args.go_project.resolve(strict=True)
            go = shutil.which("go")
            assert go, "go executable not found"
            invoke(runner, 180000, Path(go), "-C", str(project), "test", "./...", expected=0)
        print("PASS process real-job watchdog: success/failure/timeout", flush=True)


if __name__ == "__main__":
    main()
