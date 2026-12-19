#!/usr/bin/env python3
"""Native Qi platform-explicit process capture tests + optional Linux QEMU test."""
from __future__ import annotations
import importlib.util
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SELF = Path(__file__).resolve().parent
COMPILER = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")

def compile_qi(source: Path, dest: Path, target: str) -> None:
    result = subprocess.run(
        [str(COMPILER), "build", "--target", target, "-o", str(dest), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=40)
    if result.returncode or not dest.exists():
        raise AssertionError(f"{source}: {result.stdout}\n{result.stderr}")

def native_test(temp: Path, target: str) -> None:
    child = temp / ("capture child.exe" if target == "windows" else "capture-child")
    parent = temp / ("capture parent.exe" if target == "windows" else "capture-parent")
    compile_qi(SELF / "child.dp", child, target)
    source = SELF / ("parent_windows.dp" if target == "windows" else "parent_linux.dp")
    compile_qi(source, parent, target)
    if target == "windows" and os.name == "nt":
        raw_compiled = temp / "raw child.exe"
        compile_qi(SELF / "raw_child_windows.dp", raw_compiled, target)
        # Test Unicode execution separately from Qi's executable-output naming.
        raw_child = temp / "raw 🪴 UTF8.exe"
        shutil.copy2(raw_compiled, raw_child)
        proc = subprocess.run([str(parent), str(child), str(raw_child)], cwd=ROOT,
                              capture_output=True, timeout=20)
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        assert b"OS_CAPTURE_WINDOWS_OK" in proc.stdout, (proc.stdout, proc.stderr)
        print("PASS native Windows Qi child: raw command line / stdout / status / output limit / timeout", flush=True)
    elif target == "linux" and sys.platform.startswith("linux"):
        proc = subprocess.run([str(parent), str(child)], cwd=ROOT,
                              capture_output=True, timeout=20)
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        assert b"OS_CAPTURE_LINUX_OK" in proc.stdout, (proc.stdout, proc.stderr)
        print("PASS native Linux Qi child: exact argv / stdout / status / output limit / timeout", flush=True)

def vm_test(temp: Path) -> None:
    module_file = ROOT / "tests" / "linux_vm" / "run.py"
    spec = importlib.util.spec_from_file_location("qi_linux_vm_runner", module_file)
    assert spec and spec.loader
    vm = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = vm
    spec.loader.exec_module(vm)
    kernel = vm.kernel_path(None)
    qemu = vm.qemu_path(None)
    token = secrets.token_hex(8)
    init_src = temp / "init.dp"
    init_src.write_text((ROOT / "tests/linux_vm/init.dp").read_text(encoding="utf-8").replace("__RUN_TOKEN__", token),encoding="utf-8")
    init_elf = temp / "init.elf"
    compile_qi(init_src, init_elf, "linux")
    code, log = vm.boot_case("os-capture", SELF / "parent_linux.dp", COMPILER, init_elf,
                            token, qemu, kernel, 70, temp,
                            extra_sources=[("child", SELF / "child.dp")])
    assert code == 0, (code,log[-2000:])
    assert b"OS_CAPTURE_LINUX_OK" in log, log[-3000:]
    print("PASS Linux QEMU: fork/execve + argv + inherited environment + stdout / timeout / cap / exit",flush=True)

def main() -> None:
    linux_vm = "--linux-vm" in sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="qi-os-capture-") as d:
        temp = Path(d)
        native_test(temp, "windows")
        native_test(temp, "linux")
        if linux_vm:
            vm_test(temp)
    print("PASS explicit std/os capture_command_line (Windows) + capture_argv (Linux)",flush=True)

if __name__ == "__main__":
    main()
