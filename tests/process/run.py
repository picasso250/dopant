#!/usr/bin/env python3
"""Native one-shot subprocess spawn/nonblocking wait/kill/close contract."""
from pathlib import Path
import importlib.util
import os
import secrets
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
SUITE = Path(__file__).resolve().parent


def build(target, source, out):
    result = subprocess.run(
        [str(COMPILER), "build", "--target", target, "-o", str(out), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=45,
    )
    assert result.returncode == 0 and out.exists(), (source, target, result.stdout, result.stderr)
    assert out.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")


def linux_vm_test(work: Path):
    """Execute the same Qi parent/child process contract inside a real QEMU Linux VM."""
    runner_path = ROOT / "tests" / "linux_vm" / "run.py"
    spec = importlib.util.spec_from_file_location("qi_process_vm_runner", runner_path)
    assert spec and spec.loader
    vm = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = vm
    spec.loader.exec_module(vm)
    kernel = vm.kernel_path(None)
    qemu = vm.qemu_path(None)
    token = secrets.token_hex(8)
    init_source = work / "init.dp"
    init_source.write_text(
        (ROOT / "tests/linux_vm/init.dp").read_text(encoding="utf-8").replace(
            "__RUN_TOKEN__", token), encoding="utf-8")
    init_elf = work / "init.elf"
    build("linux", init_source, init_elf)
    exit_code, log = vm.boot_case(
        "process_poll", SUITE / "parent.dp", COMPILER, init_elf,
        token, qemu, kernel, 70, work,
        extra_sources=[("child", SUITE / "child.dp")])
    assert exit_code == 0, log[-3500:]
    assert b"PROCESS_NATIVE_OK" in log, log[-3500:]
    print("PASS std/process native Linux QEMU: fork/execve, wait4(WNOHANG), kill, reaping, argv", flush=True)

    fd_code, fd_log = vm.boot_case(
        "socket_cloexec", SUITE / "net_cloexec_linux.dp", COMPILER, init_elf,
        token, qemu, kernel, 70, work,
        extra_sources=[("fdprobe", SUITE / "net_cloexec_child_linux.dp")])
    assert fd_code == 0, fd_log[-3500:]
    assert b"QI_PROCESS_SOCK_CLOEXEC_OK" in fd_log, fd_log[-3500:]
    assert b"QI_PROCESS_CHILD_NO_SOCKET_OK" in fd_log, fd_log[-3500:]
    print("PASS Linux QEMU TCP socket/listener/accepted fd CLOEXEC across execve", flush=True)


def main():
    assert COMPILER.exists(), f"compiler missing: {COMPILER}"
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="qi-process-",
                                     ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        for target in ("windows", "linux"):
            exe = ".exe" if target == "windows" else ""
            child = root / ("child-" + target + exe)
            parent = root / ("parent-" + target + exe)
            build(target, SUITE / "child.dp", child)
            build(target, SUITE / "parent.dp", parent)
            if (os.name == "nt" and target == "windows") or (os.name != "nt" and target == "linux"):
                proc = subprocess.run([str(parent), str(child)], capture_output=True,
                                      text=True, cwd=ROOT, timeout=15)
                assert proc.returncode == 0 and "PROCESS_NATIVE_OK" in proc.stdout, (
                    target, proc.returncode, proc.stdout, proc.stderr)
                assert not proc.stderr, proc.stderr
                print(f"PASS std/process native {target}: spawn, argv, poll, exit, kill, close, invalid arguments", flush=True)
        print("PASS std/process cross-target PE32+ and ELF64 builds", flush=True)
        if "--linux-vm" in sys.argv[1:]:
            linux_vm_test(root)


if __name__ == "__main__":
    main()
