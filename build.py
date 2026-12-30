#!/usr/bin/env python3
"""Source-only bootstrap: Python runs the live compiler, then native Dopant self-compiles."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
HOST_TARGET = "linux" if sys.platform.startswith("linux") else "windows"
if platform.machine().lower() in ("arm64", "aarch64") and sys.platform in ("darwin", "linux"):
    HOST_TARGET = "macos-arm64" if sys.platform == "darwin" else "linux-arm64"
EXE_EXT = ".exe" if HOST_TARGET == "windows" else ""

STAGE2_SOURCE_FILES = (
    "dopant.dp",
    "diag.dp",
    "fmt.dp",
    "lexer.dp",
    "decimal.dp",
    "parser.dp",
    "ast_walk.dp",
    "ir.dp",
    "ir_walk.dp",
    "sema_types.dp",
    "sema_builtins.dp",
    "sema_expr.dp",
    "sema.dp",
    "mono.dp",
    "codegen_core.dp",
    "codegen_expr.dp",
    "codegen.dp",
    "dce.dp",
    "lint.dp",
    "common.dp",
    "asm.dp",
    "pe.dp",
    "elf.dp",
    "arm64.dp",
)
STAGE2_SOURCES = tuple("src/" + p for p in STAGE2_SOURCE_FILES)

def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reusable_native(path: Path) -> bool:
    # Source changes are expected: check the last local build, not
    # its equivalence to the current sources. This is not cold verification.
    try:
        meta = json.loads((BUILD / "cache" / "native.json").read_text("utf8"))
        return meta == {"target": HOST_TARGET, "sha256": sha256_file(path)}
    except (OSError, ValueError):
        return False


def atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def compile_self(compiler: Path, output: Path, sources: tuple[str, ...]) -> float:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.unlink(missing_ok=True)
    start = time.perf_counter()
    subprocess.run([str(compiler), "--std-root", "std", "-o", str(output), *sources],
                   cwd=ROOT, check=True, timeout=120)
    if not output.is_file():
        raise RuntimeError(f"missing output: {output}")
    return time.perf_counter() - start


def bootstrap(clean: bool = False, cold: bool = False) -> Path:
    start = time.perf_counter()
    if clean and BUILD.exists():
        shutil.rmtree(BUILD)
    report_path = BUILD / "metrics" / "bootstrap.json"
    report_path.unlink(missing_ok=True)
    gen1 = BUILD / "gen1" / ("dopant" + EXE_EXT)
    gen2 = BUILD / "gen2" / ("dopant" + EXE_EXT)
    gen3 = BUILD / "gen3" / ("dopant" + EXE_EXT)
    final = BUILD / ("dopant" + EXE_EXT)
    gen3.unlink(missing_ok=True)
    mode = "cold"
    native_seconds = 0.0
    if not (cold or clean) and reusable_native(final):
        before = time.perf_counter()
        try:
            print("=== Previous native Dopant -> live Gen 1 ===", flush=True)
            t1 = compile_self(final, gen1, STAGE2_SOURCES)
            print("=== Live Gen 1 -> native Gen 2 ===", flush=True)
            t2 = compile_self(gen1, gen2, STAGE2_SOURCES)
            if gen1.read_bytes() != gen2.read_bytes():
                # Codegen/assembler/runtime edits naturally make Gen 1 (built by
                # the previous compiler) differ from Gen 2 (built by Gen 1).
                # Advance one more step to verify the true fixed point Gen 2 == Gen 3.
                print("=== Live Gen 2 -> native Gen 3 (fixed-point convergence) ===", flush=True)
                t3 = compile_self(gen2, gen3, STAGE2_SOURCES)
                if gen2.read_bytes() != gen3.read_bytes():
                    raise RuntimeError("native generations did not converge")
                shutil.copy2(gen2, gen1)
                shutil.copy2(gen3, gen2)
                gen3.unlink(missing_ok=True)
                t1, t2 = t2, t3
            mode = "native"
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            native_seconds = time.perf_counter() - before
            print(f"Native bootstrap failed ({exc}); retrying with Python.", flush=True)
    if mode == "cold":
        gen1.parent.mkdir(parents=True, exist_ok=True)
        gen1.unlink(missing_ok=True)
        before = time.perf_counter()
        print("=== Python -> live Dopant Gen 1 ===", flush=True)
        asm = gen1.with_suffix(".s")
        arm = HOST_TARGET.endswith("-arm64")
        emit = ["--asm-only", "--asm", str(asm)] if arm else ["-o", str(gen1)]
        subprocess.run([sys.executable, str(ROOT / "bootstrap/seed.py"),
                        "--target", HOST_TARGET, "--std-root", "std",
                        *emit, *STAGE2_SOURCES], cwd=ROOT, check=True, timeout=300)
        if arm:
            strip = "-s" if HOST_TARGET == "linux-arm64" else "-Wl,-x"
            subprocess.run(["/usr/bin/cc", "-O2", str(asm), "runtime/arm64.c", "-o", str(gen1), strip],
                           cwd=ROOT, check=True, timeout=120)
        t1 = time.perf_counter() - before
        print("=== Live Gen 1 -> native Gen 2 ===", flush=True)
        t2 = compile_self(gen1, gen2, STAGE2_SOURCES)
        if gen1.read_bytes() != gen2.read_bytes():
            raise RuntimeError("Python seed differs from native fixed-point generation")
    # Never overwrite the last usable compiler until both generations agree.
    pending = final.with_name(final.name + ".tmp")
    shutil.copy2(gen2, pending)
    pending.replace(final)
    atomic_json(BUILD / "cache" / "native.json", {"target": HOST_TARGET, "sha256": sha256_file(final)})
    stages = {}
    for name, path, seconds in (("stage2_gen1", gen1, t1),
                                 ("stage2_gen2", gen2, t2),
                                 ("stage2_final", final, 0.0)):
        stages[name] = {"binary": path.relative_to(ROOT).as_posix(),
                        "seconds": round(seconds, 6),
                        "cached": False,
                        "bytes": path.stat().st_size, "sha256": sha256_file(path)}
    report = {"schema": 4, "measured_at_utc": datetime.now(timezone.utc).isoformat(),
              "platform": sys.platform, "unit_time": "seconds_wall", "unit_size": "bytes",
              "fixed_point": None, "phase_count": 2,
              "mode": mode, "failed_native_seconds": round(native_seconds, 6),
              "frozen_stages": [], "bridge_commits": [], "reused_stage1": False,
              "total_seconds": round(time.perf_counter() - start, 6), "stages": stages}
    atomic_json(report_path, report)
    print(f"OK: {final.relative_to(ROOT)}; {mode} bootstrap, generations identical; {report['total_seconds']:.3f}s", flush=True)
    return final


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--cold", action="store_true")
    args = parser.parse_args()
    bootstrap(clean=args.clean, cold=args.cold)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
