#!/usr/bin/env python3
"""Run Dopant language regressions against an existing compiler (no bootstrap or metrics)."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from build import EXE_EXT, HOST_TARGET


ROOT = Path(__file__).resolve().parent
COMPILER = ROOT / "build" / ("dopant" + EXE_EXT)
CORE_SUITES = (
    "self_contained", "examples", "e2e", "assembler", "seed",
    "m1", "m2", "m3", "m4", "m5", "m5_2", "m5_3", "m6_1", "m6_2", "m8", "m9", "m9_2", "m10",
    "floats", "fstrings", "bitops", "compound_assign", "view", "extend", "core_closure", "str_order", "generics", "open_error", "contracts", "map_pairs",
    "defer", "implicit_void", "import_fmt", "extern_dedup", "ffi_callback", "ref_native", "argv_scope",
    "asm_functions", "asm_dispatch", "dce", "symbol_isolation", "natural_layout", "unsigned_widths", "signed_widths", "pe_aslr", "lazyguard_etw", "global_let", "sema_symtab", "alloc_overflow",
)
STD_AND_TOOL_SUITES = (
    "stdlib", "stdlib_extra", "bytes", "sha256", "sha256_asm", "process", "os_capture",
    "deps", "file_modules", "run_cli", "dns", "docs", "doc_cli", "help_cli", "lint",
)
EXPERIMENTAL_SUITES = (
    "kv", "http", "httpclient", "netpoll", "coophttp", "http_coop", "mcp_probe", "mcp_shell",
)
SELF_HOSTED_SUITES = CORE_SUITES + STD_AND_TOOL_SUITES + EXPERIMENTAL_SUITES
SPECIAL_SUITES = ("pkg_tests", "portable")
# Native smoke programs and package tests which make no x86 image assumptions.
PORTABLE_RUN = (
    "m5_2/features", "m6_1/features", "bitops/bitops", "floats/features",
    "fstrings/fstring_smoke", "generics/sort", "compound_assign/compound_assign", "view/owner",
    "core_closure/features", "map_pairs/features", "m8/net_api_smoke", "netpoll/would_block",
)
PORTABLE_TEST = (
    "tests/defer/semantics.dp", "std/encoding/base64", "std/encoding/hex", "std/encoding/utf8", "std/fs", "std/gc",
    "std/hash/crc32", "std/math", "std/net", "std/net/url", "std/random", "std/sort",
    "std/strings", "std/time", "experiments/dbrowse/html", "experiments/dbrowse/css",
    "experiments/dbrowse/layout", "experiments/dbrowse/js",
)

# Dispatch slower suites first so parallel execution minimizes tail latency.
SLOW_PRIORITY = (
    "mcp_shell", "stdlib", "netpoll", "coophttp", "m8", "http_coop",
    "deps/fetch", "kv", "unsigned_widths", "str_order", "lazyguard_etw",
)


def qi_file_matches_host(path: Path, host: str) -> bool:
    suffix = re.search(r"_(linux|windows|macos|posix)(?:_test)?$", path.stem)
    if not suffix:
        return True
    system = host.split("-")[0]
    return suffix[1] == system or (suffix[1] == "posix" and system != "windows")


def discover_pkg_test_dirs(host: str) -> list[str]:
    """Find every src/, std/, or lib/ package containing native `dopant test` cases for this host."""
    dirs: set[str] = set()
    for base in (ROOT / "src", ROOT / "std", ROOT / "lib"):
        if not base.is_dir():
            continue
        for qi in sorted(base.rglob("*.dp")):
            if not qi_file_matches_host(qi, host):
                continue
            if qi.stem.endswith("_test") or re.search(r'(?m)^test\s+"', qi.read_text(encoding="utf-8", errors="replace")):
                dirs.add(qi.parent.relative_to(ROOT).as_posix())
    return sorted(dirs)


def run_step_streaming(title: str, command: list[str], env: dict[str, str] | None = None) -> tuple[bool, float]:
    print(f"\n=== {title} ===", flush=True)
    t0 = time.perf_counter()
    result = subprocess.run(command, cwd=ROOT, env=env)
    return result.returncode == 0, time.perf_counter() - t0


def run_step_captured(
    name: str,
    title: str,
    command: list[str],
    env: dict[str, str] | None = None,
) -> tuple[str, str, bool, float, str]:
    t0 = time.perf_counter()
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    dt = time.perf_counter() - t0
    output = (result.stdout or "") + (result.stderr or "")
    return name, title, result.returncode == 0, dt, output


def build_steps(
    selected_suites: tuple[str, ...],
    stress: bool,
    include_pkg_tests: bool,
    include_vm_protocol: bool,
    base_env: dict[str, str],
    jobs: int,
) -> list[tuple[str, str, list[str], dict[str, str]]]:
    steps: list[tuple[str, str, list[str], dict[str, str]]] = []
    stdlib_jobs = jobs if len(selected_suites) == 1 and not include_pkg_tests else max(1, min(4, jobs // 2))
    for suite in selected_suites:
        if suite == "portable":
            for source in PORTABLE_RUN:
                steps.append((source, f"native: {source}", [str(COMPILER), "run", f"tests/{source}.dp"], base_env))
            for pkg in PORTABLE_TEST:
                steps.append((pkg, f"dopant test: {pkg}", [str(COMPILER), "test", pkg], base_env))
            continue
        command = [sys.executable, str(ROOT / "tests" / suite / "run.py")]
        step_env = base_env
        if suite == "stdlib":
            if stress:
                command.append("--stress")
            step_env = dict(base_env, DOPANT_STDLIB_JOBS=str(stdlib_jobs))
        steps.append((suite, f"self-hosted: {suite}", command, step_env))
        if suite == "deps":
            steps.append((
                "deps/fetch",
                "dopant fetch: pinned Git integration",
                [sys.executable, str(ROOT / "tests" / "deps" / "fetch_run.py")],
                base_env,
            ))
    if include_pkg_tests:
        for pkg_dir in discover_pkg_test_dirs(HOST_TARGET):
            steps.append((
                f"pkg:{pkg_dir}",
                f"dopant test: {pkg_dir}",
                [str(COMPILER), "test", pkg_dir],
                base_env,
            ))
    if include_vm_protocol:
        steps.append((
            "linux_vm/protocol",
            "Linux VM protocol (host-only)",
            [sys.executable, str(ROOT / "tests/linux_vm/test_runner.py")],
            base_env,
        ))
    return steps


def priority_key(step: tuple[str, str, list[str], dict[str, str]]) -> tuple[int, int]:
    name = step[0]
    if name in SLOW_PRIORITY:
        return (0, SLOW_PRIORITY.index(name))
    return (1, 0)


def print_timing_summary(
    timings: list[tuple[str, float, bool]],
    wall: float,
    workers: int,
    slow_threshold: float,
) -> None:
    if not timings:
        return
    cumulative = sum(dt for _, dt, _ in timings)
    speedup = cumulative / wall if wall > 0 else 1.0
    print(f"\n=== Timing ({len(timings)} suites, wall {wall:.2f}s, cumulative {cumulative:.2f}s, {speedup:.1f}x with -j {workers}) ===")
    ordered = sorted(timings, key=lambda item: item[1], reverse=True)
    shown = ordered[:5]
    # Also surface any additional suite exceeding slow_threshold.
    for item in ordered[5:]:
        if item[1] >= slow_threshold:
            shown.append(item)
    for name, dt, ok in shown:
        flag = f"  [SLOW >= {slow_threshold:.1f}s]" if dt >= slow_threshold else ""
        status = "" if ok else "  [FAILED]"
        print(f"  {name:<22} {dt:>6.2f}s{status}{flag}")


def main() -> int:
    default_jobs = max(1, min(os.cpu_count() or 1, 8))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suites", nargs="*",
                        help="Optional subset of suite names to run (e.g. portable, m6_2 stdlib)")
    parser.add_argument("-j", "--jobs", type=int, default=default_jobs,
                        help=f"Max parallel test suites (default: {default_jobs}; use 1 for sequential)")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Print full output of passing suites even in parallel mode")
    parser.add_argument("--slow-threshold", type=float, default=5.0,
                        help="Highlight suites taking at least this many seconds (default: 5.0)")
    parser.add_argument("--linux-vm", action="store_true",
                        help="Also run real QEMU Linux integration tests")
    parser.add_argument("--core-only", action="store_true",
                        help="Run only core compiler/language suites (skip stdlib & experimental libs)")
    parser.add_argument("--stress", action="store_true",
                        help="Run extended randomized Base64/JSON differential tests")
    parser.add_argument("--skip-build", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if not COMPILER.is_file():
        print(f"\nMissing compiler: {COMPILER}. Run `python build.py` first.")
        return 1

    if not args.suites and HOST_TARGET.endswith("-arm64"):
        print(f"Running portable suites on {HOST_TARGET}")
        args.suites = ["portable"]
    if args.suites:
        valid_names = SELF_HOSTED_SUITES + SPECIAL_SUITES
        unknown = [s for s in args.suites if s not in valid_names]
        if unknown:
            print(f"Unknown suite(s): {', '.join(unknown)}")
            print(f"Available: {', '.join(valid_names)}")
            return 2
        deduped = tuple(dict.fromkeys(args.suites))
        include_pkg_tests = "pkg_tests" in deduped
        selected = tuple(s for s in deduped if s != "pkg_tests")
        include_vm_protocol = False
    else:
        selected = CORE_SUITES if args.core_only else SELF_HOSTED_SUITES
        include_pkg_tests = not args.core_only
        include_vm_protocol = True

    env = os.environ.copy()
    env["DOPANT_TEST_COMPILER"] = str(COMPILER)

    workers = max(1, args.jobs)
    steps = build_steps(selected, args.stress, include_pkg_tests, include_vm_protocol, env, workers)
    effective_workers = min(workers, len(steps)) if steps else 1

    failed: list[str] = []
    timings: list[tuple[str, float, bool]] = []
    wall_start = time.perf_counter()

    if effective_workers == 1:
        for name, title, command, step_env in steps:
            ok, dt = run_step_streaming(title, command, env=step_env)
            timings.append((name, dt, ok))
            if not ok:
                failed.append(name)
    else:
        ordered_steps = sorted(steps, key=priority_key)
        failed_outputs: list[tuple[str, str, float, str]] = []
        with ThreadPoolExecutor(max_workers=effective_workers) as pool:
            futures = [
                pool.submit(run_step_captured, name, title, command, step_env)
                for name, title, command, step_env in ordered_steps
            ]
            for fut in as_completed(futures):
                name, title, ok, dt, output = fut.result()
                timings.append((name, dt, ok))
                if ok:
                    if args.verbose:
                        print(f"\n=== {title} ({dt:.2f}s) ===", flush=True)
                        if output.strip():
                            print(output.rstrip(), flush=True)
                    else:
                        print(f"  PASS  {name:<22} {dt:>6.2f}s", flush=True)
                else:
                    failed.append(name)
                    failed_outputs.append((name, title, dt, output))
                    print(f"  FAIL  {name:<22} {dt:>6.2f}s", flush=True)

        for _, title, dt, output in failed_outputs:
            print(f"\n=== FAILED: {title} ({dt:.2f}s) ===", flush=True)
            if output.strip():
                print(output.rstrip(), flush=True)

    if args.linux_vm:
        ok, dt = run_step_streaming(
            "Linux VM DNS (QEMU)",
            [sys.executable, str(ROOT / "tests/dns/run.py"), "--linux-vm"], env=env,
        )
        timings.append(("dns/linux_vm", dt, ok))
        if not ok:
            failed.append("dns/linux_vm")
        ok, dt = run_step_streaming(
            "Linux VM dopant run (QEMU)",
            [sys.executable, str(ROOT / "tests/run_cli/vm.py")], env=env,
        )
        timings.append(("run_cli/linux_vm", dt, ok))
        if not ok:
            failed.append("run_cli/linux_vm")
        ok, dt = run_step_streaming(
            "Linux VM subprocess capture (QEMU)",
            [sys.executable, str(ROOT / "tests/os_capture/run.py"), "--linux-vm"], env=env,
        )
        timings.append(("os_capture/linux_vm", dt, ok))
        if not ok:
            failed.append("os_capture/linux_vm")
        ok, dt = run_step_streaming(
            "Linux VM integration (QEMU, clean poweroff)",
            [sys.executable, str(ROOT / "tests/linux_vm/run.py"), "--compiler", str(COMPILER)],
        )
        timings.append(("linux_vm/integration", dt, ok))
        if not ok:
            failed.append("linux_vm/integration")

    wall = time.perf_counter() - wall_start
    print_timing_summary(timings, wall, effective_workers, args.slow_threshold)

    if failed:
        print(f"\nFAILED: {', '.join(failed)}")
        return 1

    extra = " + Linux QEMU execution" if args.linux_vm else ""
    mode = " + extended random tests" if args.stress else ""
    scope = f"selected suites ({len(args.suites)})" if args.suites else "language suites + Linux VM protocol"
    print(f"\nTESTS PASSED ({scope}{extra}{mode}; metrics separate; no bootstrap performed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
