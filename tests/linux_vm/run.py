#!/usr/bin/env python3
"""Boot standalone Qi Linux ELF programs without a distro or PID-1 panic.

Build a pure-Qi /init supervisor that runs /test, reports its exit status,
then calls Linux reboot(POWER_OFF). QEMU exits normally after poweroff.
The only optional host dependencies are QEMU and a bootable x86-64 kernel.
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
HERE = Path(__file__).resolve().parent


class VMError(RuntimeError):
    """A guest test or its virtual machine did not finish correctly."""


def kernel_path(explicit: str | None) -> Path:
    if explicit:
        candidates = [Path(explicit).expanduser()]
    elif os.environ.get("DOPANT_LINUX_KERNEL"):
        candidates = [Path(os.environ["DOPANT_LINUX_KERNEL"]).expanduser()]
    else:
        candidates = [
            Path("C:/Program Files/WSL/tools/kernel"),
            Path(f"/boot/vmlinuz-{os.uname().release}") if hasattr(os, "uname") else Path("/nonexistent"),
        ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise VMError("Linux kernel not found. Supply --kernel PATH or DOPANT_LINUX_KERNEL.")


def qemu_path(explicit: str | None) -> str:
    qemu = explicit or shutil.which("qemu-system-x86_64")
    if not qemu:
        raise VMError("QEMU not found. Install qemu-system-x86_64 or supply --qemu PATH.")
    if not Path(qemu).is_file() and not shutil.which(qemu):
        raise VMError(f"QEMU executable not found: {qemu}")
    return qemu


def cpio_newc(entries: list[tuple[str, int, bytes, int, int]]) -> bytes:
    """Write deterministic Linux newc CPIO (no cpio, tar or root required)."""
    out = bytearray()
    for ino, (name, mode, data, major, minor) in enumerate(entries, 1):
        if name.startswith("/") or ".." in name.split("/"):
            raise VMError(f"Unsafe initramfs entry: {name}")
        path = name.encode("ascii") + b"\0"
        fields = (ino, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(path), 0)
        out.extend(b"070701" + b"".join(f"{value:08x}".encode("ascii") for value in fields))
        out.extend(path)
        out.extend(bytes((-len(out)) % 4))
        out.extend(data)
        out.extend(bytes((-len(out)) % 4))
    return bytes(out)


def make_initramfs(init: Path, program: Path, destination: Path,
                   extras: list[tuple[str, Path]] | None = None) -> None:
    entries = [
        ("dev", 0o40755, b"", 0, 0),
        ("dev/console", 0o20600, b"", 5, 1),
        ("init", 0o100755, init.read_bytes(), 0, 0),
        ("test", 0o100755, program.read_bytes(), 0, 0),
    ]
    for name, executable in (extras or []):
        if name in ("test", "init", "dev", "TRAILER!!!") or "/" in name or not name:
            raise VMError(f"Invalid extra guest executable name: {name!r}")
        entries.append((name, 0o100755, executable.read_bytes(), 0, 0))
    entries.append(("TRAILER!!!", 0, b"", 0, 0))
    destination.write_bytes(gzip.compress(cpio_newc(entries), mtime=0))


def build_elf(compiler: Path, source: Path, target: Path) -> None:
    result = subprocess.run(
        [str(compiler), "build", "--target", "linux", "-o", str(target), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=90,
    )
    if result.returncode != 0 or not target.is_file():
        raise VMError(f"Qi failed to build {source}:\n{result.stdout}{result.stderr}")


def parse_guest_status(log: bytes, token: str, qemu_exit: int, log_file: Path) -> int:
    text = log.decode("utf-8", errors="replace")
    matches = re.findall(rf"(?m)^QI_VM_RESULT:{re.escape(token)}:([-]?[0-9]+)\r?$", text)
    hint = f" (full serial log: {log_file})"
    if qemu_exit != 0:
        raise VMError(f"QEMU exited with status {qemu_exit}" + hint)
    if "Kernel panic" in text:
        raise VMError("Guest kernel panicked instead of shutting down" + hint)
    if f"QI_VM_POWER_OFF_FAILED:{token}:" in text:
        raise VMError("Guest poweroff syscall failed" + hint)
    if len(matches) != 1:
        raise VMError(f"Expected one tagged guest exit code, saw {len(matches)}" + hint)
    if "reboot: Power down" not in text:
        raise VMError("No clean Linux poweroff message" + hint)
    return int(matches[0])


def boot_case(
    name: str, source: Path, compiler: Path, supervisor: Path, token: str,
    qemu: str, kernel: Path, timeout: int, work: Path,
    extra_sources: list[tuple[str, Path]] | None = None,
) -> tuple[int, bytes]:
    program = work / f"{name}.elf"
    initrd = work / f"{name}.cpio.gz"
    logfile = BUILD / f"linux-vm-{name}.log"
    build_elf(compiler, source, program)
    extras = []
    for extra_name, extra_source in (extra_sources or []):
        extra_program = work / f"{name}-{extra_name}.elf"
        build_elf(compiler, extra_source, extra_program)
        extras.append((extra_name, extra_program))
    make_initramfs(supervisor, program, initrd, extras)
    command = [
        qemu, "-accel", "tcg", "-m", "512M", "-nodefaults",
        "-display", "none", "-no-reboot", "-serial", "stdio",
        "-kernel", str(kernel), "-initrd", str(initrd),
        "-append", "console=ttyS0 quiet rdinit=/init panic=1 nokaslr",
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout, cwd=ROOT)
    except subprocess.TimeoutExpired as error:
        log = (error.stdout or b"") + (error.stderr or b"")
        logfile.write_bytes(log)
        raise VMError(f"QEMU timed out after {timeout}s (log: {logfile})") from error
    log = result.stdout + result.stderr
    logfile.write_bytes(log)
    return parse_guest_status(log, token, result.returncode, logfile), log


def standard_sources(work: Path) -> list[tuple[str, Path, bytes]]:
    # Dynamically loaded stdlib oracles import their sibling batch client.
    sys.path.insert(0, str(ROOT / "tests/stdlib"))
    # Reuse the independent exact-Fraction oracle from the standard float suite.
    spec = importlib.util.spec_from_file_location("qi_float_vectors", ROOT / "tests/floats/run.py")
    if spec is None or spec.loader is None:
        raise VMError("Could not import the floating-point test generators")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    oracle = work / "oracle.dp"
    roundtrip = work / "roundtrip.dp"
    oracle.write_text(module.oracle_program(), encoding="ascii")
    roundtrip.write_text(module.roundtrip_program(), encoding="ascii")
    binary_spec = importlib.util.spec_from_file_location("qi_binary_vectors", ROOT / "tests/stdlib/binary_run.py")
    if binary_spec is None or binary_spec.loader is None:
        raise VMError("Could not import binary test generator")
    binary_module = importlib.util.module_from_spec(binary_spec)
    binary_spec.loader.exec_module(binary_module)
    binary_oracle = work / "binary_oracle.dp"
    binary_oracle.write_text(binary_module.oracle_program(), encoding="utf8")
    flate_spec = importlib.util.spec_from_file_location("qi_flate_vectors", ROOT / "tests/stdlib/flate_run.py")
    if flate_spec is None or flate_spec.loader is None:
        raise VMError("Could not import DEFLATE test generator")
    flate_module = importlib.util.module_from_spec(flate_spec)
    flate_spec.loader.exec_module(flate_module)
    flate_oracle = work / "flate_oracle.dp"
    flate_oracle.write_text(flate_module.guest_program(), encoding="utf8")
    gzip_spec = importlib.util.spec_from_file_location("qi_gzip_vectors", ROOT / "tests/stdlib/gzip_run.py")
    if gzip_spec is None or gzip_spec.loader is None:
        raise VMError("Could not import gzip test generator")
    gzip_module = importlib.util.module_from_spec(gzip_spec)
    gzip_spec.loader.exec_module(gzip_module)
    gzip_oracle = work / "gzip_oracle.dp"
    gzip_oracle.write_text(gzip_module.guest_program(), encoding="utf8")
    crc_spec = importlib.util.spec_from_file_location("qi_crc_vectors", ROOT / "tests/stdlib/crc32_run.py")
    if crc_spec is None or crc_spec.loader is None:
        raise VMError("Could not import CRC32 test generator")
    crc_module = importlib.util.module_from_spec(crc_spec)
    crc_spec.loader.exec_module(crc_module)
    crc_oracle = work / "crc_oracle.dp"
    crc_oracle.write_text(crc_module.oracle_program(), encoding="ascii")
    zip_spec = importlib.util.spec_from_file_location("qi_zip_vectors", ROOT / "tests/stdlib/zip_run.py")
    if zip_spec is None or zip_spec.loader is None:
        raise VMError("Could not import ZIP test generator")
    zip_module = importlib.util.module_from_spec(zip_spec)
    zip_spec.loader.exec_module(zip_module)
    zip_oracle = work / "zip_oracle.dp"
    zip_oracle.write_text(zip_module.guest_program(), encoding="utf8")
    tar_spec = importlib.util.spec_from_file_location("qi_tar_vectors", ROOT / "tests/stdlib/tar_run.py")
    if tar_spec is None or tar_spec.loader is None:
        raise VMError("Could not import TAR test generator")
    tar_module = importlib.util.module_from_spec(tar_spec)
    tar_spec.loader.exec_module(tar_module)
    tar_oracle = work / "tar_oracle.dp"
    tar_oracle.write_text(tar_module.guest_program(), encoding="utf8")
    path_spec = importlib.util.spec_from_file_location("qi_path_vectors", ROOT / "tests/stdlib/path_run.py")
    if path_spec is None or path_spec.loader is None:
        raise VMError("Could not import path test generator")
    path_module = importlib.util.module_from_spec(path_spec)
    path_spec.loader.exec_module(path_module)
    path_oracle = work / "path_oracle.dp"
    path_oracle.write_text(path_module.guest_program(), encoding="utf8")
    order_spec = importlib.util.spec_from_file_location("qi_str_order_vectors", ROOT / "tests/str_order/run.py")
    if order_spec is None or order_spec.loader is None:
        raise VMError("Could not import string order test generator")
    order_module = importlib.util.module_from_spec(order_spec)
    order_spec.loader.exec_module(order_module)
    order_oracle = work / "str_order_oracle.dp"
    order_oracle.write_text(order_module.guest_program(), encoding="utf8")
    return [
        ("file_handle", ROOT / "tests/stdlib/file_handle.dp", b"QI_FS_FILE_OK"),
        ("kv", ROOT / "tests/kv/features.dp", b"QI_KV_OK"),
        ("str_order_oracle", order_oracle, b"QI_STR_ORDER_OK"),
        ("core_closure", ROOT / "tests/core_closure/features.dp", b"QI_CORE_CLOSURE_OK"),
        ("path_oracle", path_oracle, b"QI_PATH_OK"),
        ("tar_oracle", tar_oracle, b"QI_TAR_VM_OK"),
        ("zip_oracle", zip_oracle, b"QI_ZIP_VM_OK"),
        ("bulk_extend", ROOT / "tests/extend/bulk.dp", b"QI_EXTEND_OK"),
        ("crc_oracle", crc_oracle, b"QI_CRC32_ORACLE_OK"),
        ("owner_view", ROOT / "tests/view/owner.dp", b"QI_OWNER_VIEW_OK"),
        ("u8_compound", ROOT / "tests/compound_assign/u8.dp", b"QI_U8_COMPOUND_OK"),
        ("gzip_oracle", gzip_oracle, b"QI_GZIP_VM_OK"),
        ("flate_oracle", flate_oracle, b"QI_FLATE_VM_OK"),
        ("binary_oracle", binary_oracle, b"DOPANT_BINARY_ORACLE_OK"),
        ("binary_errors", ROOT / "tests/stdlib/binary_errors.dp", b"DOPANT_BINARY_ERRORS_OK"),
        ("features", ROOT / "tests/floats/features.dp", b"native floats OK"),
        ("oracle", oracle, b"oracle OK"),
        ("roundtrip", roundtrip, b"roundtrip OK"),
        # M8 Step 1: genuine two-process loopback TCP on this kernel.
        ("m8_loopback", ROOT / "tests/m8/loopback_vm.dp", b"QI_M8_LOOPBACK_OK"),
        ("m8_primitives", ROOT / "tests/m8/net_primitives_vm.dp", b"QI_M8_SIGPIPE_SURVIVED"),
        ("m8_2process", ROOT / "tests/m8/net_vm_orchestrator.dp", b"QI_M8_2PROCESS_OK"),
        ("m8_api", ROOT / "tests/m8/net_api_smoke.dp", b"QI_M8_NET_API_SMOKE_OK"),
        ("stdlib_smoke", ROOT / "tests/stdlib/smoke.dp", b"QI_STDLIB_PROTOTYPE_OK"),
        ("generics_queue", ROOT / "tests/generics/queue.dp", b"QI_GENERIC_QUEUE_OK"),
        ("generics_nested", ROOT / "tests/generics/nested.dp", b"QI_GENERIC_NESTED_OK"),
        ("os_linux_vm", ROOT / "tests/stdlib/os_linux_vm.dp", b"QI_OS_LINUX_VM_OK"),
        ("io_stream", ROOT / "tests/stdlib/io_stream.dp", b"QI_IO_STREAM_OK"),
        ("strings_time", ROOT / "tests/stdlib/strings_time.dp", b"QI_STRINGS_TIME_OK"),
        ("fs_incremental", ROOT / "tests/stdlib/fs_incremental.dp", b"QI_FS_INCREMENTAL_OK"),
        ("fs_checked", ROOT / "tests/stdlib/checked_linux_vm.dp", b"QI_FS_LINUX_CHECKED_OK"),
        ("flag_vm", ROOT / "tests/stdlib/flag_vm.dp", b"QI_FLAG_VM_OK"),
        ("csv_vm", ROOT / "tests/stdlib/csv_vm.dp", b"QI_CSV_VM_OK"),
        ("base64_vm", ROOT / "tests/stdlib/base64_vm.dp", b"QI_BASE64_VM_OK"),
        ("json_vm", ROOT / "tests/stdlib/json_vm.dp", b"QI_JSON_VM_OK"),
        ("m9_std", ROOT / "tests/m9/smoke.dp", b"QI_M9_STDLIB_OK"),
        ("m9_2_native", ROOT / "tests/m9_2/native_smoke.dp", b"QI_M9_2_NATIVE_OK"),
        ("m9_2_vars", ROOT / "tests/m9_2/native_vars.dp", b"QI_M9_2_VARS_OK"),
        ("m9_2_cross", ROOT / "tests/m9_2/cross_pkg.dp", b"QI_M9_2_CROSS_OK"),
        ("m9_2_net", ROOT / "tests/m9_2/native_net.dp", b"QI_M9_2_NET_OK"),
        ("pre_post", ROOT / "tests/contracts/native_smoke.dp", b"QI_PRE_POST_NATIVE_OK"),
        ("map_pairs", ROOT / "tests/map_pairs/features.dp", b"QI_MAP_PAIRS_OK"),
        ("m10", ROOT / "tests/m10/smoke.dp", b"QI_M10_OK"),
        ("open_error", ROOT / "tests/open_error/open.dp", b"QI_OPEN_ERROR_OK"),
        ("first_class", ROOT / "tests/open_error/first_class.dp", b"QI_FIRST_CLASS_OK"),
        ("typed_match", ROOT / "tests/open_error/typed_match.dp", b"QI_TYPED_MATCH_OK"),
        ("err_stmt", ROOT / "tests/open_error/error_stmt.dp", b"QI_ERR_STATEMENT_OK"),
        ("fstrings", ROOT / "tests/fstrings/fstring_smoke.dp", b"FSTR_OK"),
        ("selective", ROOT / "tests/open_error/selective.dp", b"QI_SELECTIVE_TRY_OK"),
        ("dce", ROOT / "tests/dce/main.dp", b"QI_DCE_OK"),
    ]


def batch_runner_source(cases: list[tuple[str, Path, bytes]], token: str) -> str:
    """One Qi /test runs every independently compiled ELF, in order."""
    lines = ["# Generated by tests/linux_vm/run.py. Each case remains a separate ELF.",
             'import "std/os"',
             "fun main(): void {", "    let failed = 0"]
    for i, (name, _, _) in enumerate(cases):
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) is None:
            raise VMError(f"Unsafe batch case name: {name!r}")
        lines.extend([
            f'    println("QI_VM_CASE_START:{token}:{name}")',
            f'    let case_status_{i} = os.run_unchecked("/{name}")',
            f'    println("QI_VM_CASE_END:{token}:{name}:" + str(case_status_{i}))',
            f'    if case_status_{i} != 0 {{ failed = failed + 1 }}',
        ])
    lines.extend(["    if failed != 0 { exit(1) }", "}"])
    return "\n".join(lines) + "\n"


def check_batch_cases(log: bytes, token: str, cases: list[tuple[str, Path, bytes]],
                      log_folder: Path) -> list[str]:
    """Verify every case ran in order and extract each case's own serial trace.

    Separate /name ELF images are launched with os_run, not simulated in Python.
    A per-case marker is accepted only inside its own start/end boundaries.
    """
    text = log.decode("utf-8", errors="replace")
    failures: list[str] = []
    previous_end = -1
    for name, _, expected_output in cases:
        start_pattern = rf"(?m)^QI_VM_CASE_START:{re.escape(token)}:{re.escape(name)}\r?$"
        end_pattern = rf"(?m)^QI_VM_CASE_END:{re.escape(token)}:{re.escape(name)}:([-]?[0-9]+)\r?$"
        starts = list(re.finditer(start_pattern, text))
        ends = list(re.finditer(end_pattern, text))
        if len(starts) != 1 or len(ends) != 1:
            raise VMError(f"{name}: expected exactly one start and end marker in batch serial log")
        start, end = starts[0], ends[0]
        if not (previous_end < start.start() < end.start()):
            raise VMError(f"{name}: wrong case order or overlapping batch markers")
        previous_end = end.end()
        case_log = text[start.end():end.start()]
        (log_folder / f"linux-vm-{name}.log").write_text(case_log, encoding="utf-8")
        case_exit = int(end.group(1))
        if case_exit != 0 or expected_output not in case_log.encode("utf-8"):
            failures.append(f"{name} (exit={case_exit}, expected marker={expected_output!r})")
        else:
            print(f"PASS Linux VM {name}: guest exit 0; shared kernel", flush=True)
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=BUILD / ("dopant.exe" if os.name == "nt" else "dopant"))
    parser.add_argument("--kernel", help="Linux x86-64 kernel image (or DOPANT_LINUX_KERNEL)")
    parser.add_argument("--qemu", help="Path to qemu-system-x86_64 executable")
    parser.add_argument("--timeout", type=int, default=60, help="Maximum seconds per boot (default: 60)")
    parser.add_argument("--program", type=Path, help="Run one Qi source instead of the standard VM suite")
    parser.add_argument("--isolated", action="store_true",
                        help="Cold-boot each standard case separately instead of the faster shared-kernel batch")
    parser.add_argument("--expected-exit", type=int, default=0, help="Expected guest exit for --program")
    args = parser.parse_args()
    try:
        compiler = args.compiler.resolve()
        if not compiler.is_file():
            raise VMError(f"Qi compiler missing: {compiler}; first run python build.py")
        if args.timeout <= 0:
            raise VMError("--timeout must be positive")
        kernel = kernel_path(args.kernel)
        qemu = qemu_path(args.qemu)
        BUILD.mkdir(exist_ok=True)
        token = secrets.token_hex(12)
        with tempfile.TemporaryDirectory(prefix="qi-linux-vm-") as folder:
            work = Path(folder)
            init_source = work / "init.dp"
            init_source.write_text(

                (HERE / "init.dp").read_text(encoding="utf-8").replace("__RUN_TOKEN__", token),
                encoding="utf-8",
            )
            supervisor = work / "init.elf"
            build_elf(compiler, init_source, supervisor)
            if args.program:
                cases = [("custom", args.program.resolve(), None)]
            else:
                cases = standard_sources(work)
            if not args.program and not args.isolated:
                # Build all cases as independent ELF executables, but boot the
                # Linux kernel only once. /test runs them with os_run()/wait4.
                batch_source = work / "batch.dp"
                batch_source.write_text(batch_runner_source(cases, token), encoding="utf-8")
                extras = [(name, source) for name, source, _ in cases]
                # The two-process TCP case spawns these extra Linux ELF files.
                extras += [
                    ("server", ROOT / "tests/m8/net_server.dp"),
                    ("client", ROOT / "tests/m8/net_client.dp"),
                ]
                status, log = boot_case(
                    "batch", batch_source, compiler, supervisor, token,
                    qemu, kernel, args.timeout, work, extra_sources=extras,
                )
                failures = check_batch_cases(log, token, cases, BUILD)
                if status != (1 if failures else 0):
                    raise VMError(f"Unexpected batch guest exit {status}; case failures: {failures}")
                if failures:
                    raise VMError("Batch guest tests failed: " + ", ".join(failures)
                                  + f" (full log: {BUILD / 'linux-vm-batch.log'})")
            else:
                for name, source, expected_output in cases:
                    extras = None
                    if name == "m8_2process":
                        extras = [
                            ("server", ROOT / "tests/m8/net_server.dp"),
                            ("client", ROOT / "tests/m8/net_client.dp"),
                        ]
                    status, log = boot_case(
                        name, source, compiler, supervisor, token, qemu, kernel, args.timeout, work,
                        extra_sources=extras,
                    )
                    expected_exit = args.expected_exit if args.program else 0
                    if status != expected_exit:
                        raise VMError(f"{name}: guest exit {status}, expected {expected_exit}"
                                      f" (log: {BUILD / f'linux-vm-{name}.log'})")
                    if expected_output is not None and expected_output not in log:
                        raise VMError(f"{name}: expected stdout marker absent (log: {BUILD / f'linux-vm-{name}.log'})")
                    print(f"PASS Linux VM {name}: guest exit {status}; clean poweroff", flush=True)
            if not args.program:
                # Negative control: a failing child must return 7 rather than
                # look successful simply because QEMU powers off normally.
                failing = work / "nonzero.dp"
                failing.write_text('fun main(): void {\n    exit(7)\n}\n', encoding="ascii")
                status, _ = boot_case(
                    "nonzero", failing, compiler, supervisor, token, qemu, kernel, args.timeout, work,
                )
                if status != 7:
                    raise VMError(f"negative control failed: expected exit 7, saw {status}")
                print("PASS Linux VM negative control: guest exit 7 detected; clean poweroff", flush=True)
        print("LINUX VM TESTS PASSED (no PID 1 panic, no distro)")
        return 0
    except (VMError, OSError, subprocess.SubprocessError) as error:
        print(f"LINUX VM TESTS FAILED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
