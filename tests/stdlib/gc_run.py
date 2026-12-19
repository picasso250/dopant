#!/usr/bin/env python3
"""Test std/gc explicit collection, auto toggle, defer composability, stats and cross-target builds."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path

ROOT = Path(__file__).resolve().parents[2]

SMOKE_SOURCE = """import "std/gc"

fun make_garbage(blocks: i64): i64 {
    let acc = 0
    for i in 0..blocks {
        let buf = list_fill(16384, i)
        acc += buf[16383]
    }
    ret acc
}

fun main(): void {
    let kept = "gc-smoke-" + str(7)
    let prev = gc.set_auto(false)
    assert(prev && !gc.stats().auto_enabled)
    let before = gc.stats()
    assert(make_garbage(100) > 0)
    let paused = gc.stats()
    assert(paused.collections == before.collections)
    assert(paused.live_bytes >= before.live_bytes + 8388608)
    gc.collect()
    let collected = gc.stats()
    assert(collected.collections == before.collections + 1)
    assert(collected.live_bytes < paused.live_bytes)
    assert(!gc.set_auto(true) && gc.stats().auto_enabled)
    assert(kept == "gc-smoke-7")
    println("QI_STD_GC_OK")
}
"""


def main() -> None:
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    unit = subprocess.run([str(compiler), "test", "std/gc"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert unit.returncode == 0, (unit.stdout, unit.stderr)
    doc = subprocess.run([str(compiler), "doc", "std/gc"], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert doc.returncode == 0, (doc.stdout, doc.stderr)
    for snippet in (
        "pub type Stats {",
        "pub fun collect(): void",
        "pub fun set_auto(enabled: bool): bool",
        "pub fun stats(): Stats",
    ):
        assert snippet in doc.stdout, (snippet, doc.stdout)
    with tempfile.TemporaryDirectory(dir=ROOT / "build", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        src = folder / "gc_smoke.dp"
        src.write_text(SMOKE_SOURCE, encoding="utf-8", newline="\n")
        for target in ("windows", "linux"):
            image = folder / ("gc_smoke.exe" if target == "windows" else "gc_smoke")
            build = subprocess.run(
                [str(compiler), "build", "--target", target, "-o", str(image), str(src)],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            assert build.returncode == 0 and image.is_file(), (target, build.stdout, build.stderr)
            if target == host:
                run = subprocess.run([str(image)], capture_output=True, text=True, timeout=30)
                assert run.returncode == 0 and run.stdout.strip() == "QI_STD_GC_OK", (run.returncode, run.stdout, run.stderr)
    print("PASS std/gc: explicit collect, auto toggle, prev-state restore, stats, dopant doc, PE/ELF builds")


if __name__ == "__main__":
    main()
