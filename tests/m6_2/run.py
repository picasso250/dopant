#!/usr/bin/env python3
"""M6.2: Linux syscall escape hatch and OS primitive verification."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS))
from dopant_runner import compiler_path  # noqa: E402


HERE = Path(__file__).resolve().parent

DIAGS = [
    ("fun f(): i64 {\n    ret syscall()\n}\n", ["E0312"]),
    ("fun f(): i64 {\n    ret syscall(1, 2, 3, 4, 5, 6, 7, 8)\n}\n", ["E0312"]),
    ('fun f(): i64 {\n    ret syscall("bad")\n}\n', ["E0312"]),
    ('fun f(): i64 {\n    ret syscall(1, "bad")\n}\n', ["E0312"]),
    ("fun f(): i64 {\n    ret syscall(1, true)\n}\n", ["E0312"]),
    ("fun f(): void {\n    let g = syscall\n}\n", ["E0311"]),
    ("fun f(): i64 {\n    ret os_pid()\n}\n", ["E0311"]),
    ("fun f(): str {\n    ret host_os()\n}\n", ["E0311"]),
    ('fun f(): list[u8] {\n    ret read_file("x")\n}\n', ["E0311"]),
    ('fun f(): str {\n    ret str_new(0, 0)\n}\n', ["E0311"]),
    ('fun f(): str {\n    ret str_slice("ab", 0, 1)\n}\n', ["E0311"]),
]


def assert_image(data: bytes, target: str) -> None:
    if target == "windows":
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        optional = pe + 24
        assert data[pe:pe + 4] == b"PE\0\0"
        assert struct.unpack_from("<H", data, optional)[0] == 0x20B
    else:
        assert data[:6] == b"\x7fELF\x02\x01"
        phoff = struct.unpack_from("<Q", data, 32)[0]
        size, count = struct.unpack_from("<HH", data, 54)
        headers = [struct.unpack_from("<I", data, phoff + i * size)[0] for i in range(count)]
        assert 1 in headers and 2 not in headers and 3 not in headers


def host_target() -> str:
    return "linux" if sys.platform.startswith("linux") else "windows"


def main() -> None:
    compiler = compiler_path()
    host = host_target()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        work = Path(directory)
        # Build features.dp for both Windows and Linux (and inspect Linux asm).
        for target in ("windows", "linux"):
            exe = work / f"features-{target}"
            if target == "windows":
                exe = exe.with_suffix(".exe")
            cmd = [str(compiler), "build", "--target", target, "-o", str(exe)]
            asm_path = work / "features-linux.asm"
            if target == "linux":
                cmd.extend(["--asm", str(asm_path)])
            cmd.append(str(HERE / "features.dp"))
            subprocess.run(cmd, check=True, timeout=60)
            assert_image(exe.read_bytes(), target)
            if target == "linux":
                asm = asm_path.read_text(encoding="utf-8")
                assert "_rt_syscall:" in asm
                assert "mov r10, [rbp+48]" in asm
                assert "mov r8, [rbp+56]" in asm
                assert "mov r9, [rbp+64]" in asm
                assert "call _rt_syscall" in asm

        # Run features natively on host.
        probe_dir = work / "probe"
        probe_dir.mkdir()
        suffix = ".exe" if host == "windows" else ""
        features = work / f"features-{host}{suffix}"
        proc = subprocess.run([str(features), str(probe_dir)], capture_output=True, timeout=30)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        if host == "linux":
            assert proc.stdout == b"SYS_WRITE\nM6.2 OK\n", proc.stdout
        else:
            assert proc.stdout == b"M6.2 OK\n", proc.stdout

        # Verify win_trap.dp: traps cleanly on Windows, succeeds with pid on Linux.
        trap_exe = work / f"win_trap-{host}{suffix}"
        subprocess.run(
            [str(compiler), "build", "--target", host, "-o", str(trap_exe), str(HERE / "win_trap.dp")],
            check=True,
            timeout=60,
        )
        proc = subprocess.run([str(trap_exe)], capture_output=True, timeout=30)
        if host == "windows":
            assert proc.returncode == 1, (proc.returncode, proc.stdout, proc.stderr)
            assert proc.stderr == b"RUNTIME ERROR: syscall is only supported on linux\n", proc.stderr
        else:
            assert proc.returncode == 0, proc.stderr
            assert int(proc.stdout.strip()) > 0, proc.stdout

        # Verify os_run on host with a tiny child binary returning exit code 7.
        child_src = work / "child7.dp"
        child_src.write_text("fun main(): void {\n    exit(7)\n}\n", encoding="utf-8", newline="\n")
        child_exe = work / f"child7{suffix}"
        subprocess.run([str(compiler), "build", "-o", str(child_exe), str(child_src)], check=True, timeout=60)
        runner = work / "os_run_test.dp"
        runner.write_text(
            'import "std/os"\n'
            'fun main(): void {\n'
            '    let cli_args = os.args()\n'
            '    let rc = os.run_unchecked(cli_args[1])\n'
            '    assert(rc == 7, "os.run_unchecked child exit 7")\n'
            '    println("RUN OK")\n'
            '}\n',
            encoding="utf-8",
            newline="\n",
        )
        run_exe = work / f"os_run_test{suffix}"
        subprocess.run([str(compiler), "build", "-o", str(run_exe), str(runner)], check=True, timeout=60)
        proc = subprocess.run([str(run_exe), str(child_exe)], capture_output=True, timeout=30)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert b"RUN OK" in proc.stdout, proc.stdout

        # Diagnostics.
        diag_file = work / "diag.dp"
        for source, expected in DIAGS:
            diag_file.write_bytes(source.encode("utf-8"))
            proc = subprocess.run(
                [str(compiler), "check", "--error-format=json", str(diag_file)],
                capture_output=True,
                text=True,
                timeout=20,
            )
            assert proc.returncode == 1, (source, proc.returncode, proc.stdout, proc.stderr)
            codes = [item["code"] for item in json.loads(proc.stdout)]
            assert codes == expected, (source, codes, proc.stdout)

    print(f"PASS M6.2 syscall escape hatch, OS primitives, PE32+/ELF64 and {len(DIAGS)} diagnostic cases")


if __name__ == "__main__":
    main()
