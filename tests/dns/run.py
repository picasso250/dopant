#!/usr/bin/env python3
"""IPv4 resolver regression: deterministic fixtures; optional isolated Linux VM."""
import gzip
import importlib.util
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
HOST = "windows" if os.name == "nt" else "linux"

def call(*args):
    r = subprocess.run([str(QI), *map(str, args)], cwd=ROOT, capture_output=True, timeout=90)
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    return r.stdout

def vm_test(work, units, guest):
    spec = importlib.util.spec_from_file_location("qi_dns_vm", ROOT / "tests/linux_vm/run.py")
    vm = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = vm
    spec.loader.exec_module(vm)
    qemu, kernel = vm.qemu_path(None), vm.kernel_path(None)
    token = secrets.token_hex(8)
    init_src = work / "init.dp"
    # Execute the parser/config unit tests before the integration test.
    src = (ROOT / "tests/linux_vm/init.dp").read_text(encoding="utf8")
    launch = "os.run_unchecked"
    old = f'let status = {launch}("/test")'
    assert old in src
    src = src.replace(old, f'let status = {launch}("/units")\n    if status == 0 {{ status = {launch}("/test") }}')
    init_src.write_text(src.replace("__RUN_TOKEN__", token), encoding="utf8")
    init = work / "init"
    vm.build_elf(QI, init_src, init)
    entries = [
        ("dev", 0o40755, b"", 0, 0), ("dev/console", 0o20600, b"", 5, 1),
        ("init", 0o100755, init.read_bytes(), 0, 0),
        ("units", 0o100755, units.read_bytes(), 0, 0),
        ("test", 0o100755, guest.read_bytes(), 0, 0),
        ("etc", 0o40755, b"", 0, 0),
        ("etc/hosts", 0o100644, b"127.0.0.1 localhost\n192.0.2.10 local.test\n192.0.2.11 LOCAL.TEST\n", 0, 0),
        ("etc/resolv.conf", 0o120777, b"/run/resolv.conf", 0, 0),
        ("run", 0o40755, b"", 0, 0),
        ("run/resolv.conf", 0o100644, b"nameserver 127.0.0.1\n", 0, 0),
        ("TRAILER!!!", 0, b"", 0, 0),
    ]
    initrd = work / "dns.cpio.gz"
    initrd.write_bytes(gzip.compress(vm.cpio_newc(entries), mtime=0))
    cmd = [qemu, "-accel", "tcg", "-cpu", "max", "-m", "512M", "-nodefaults", "-display", "none", "-no-reboot",
           "-serial", "stdio", "-kernel", str(kernel), "-initrd", str(initrd),
           "-append", "console=ttyS0 quiet rdinit=/init panic=1 nokaslr random.trust_cpu=on"]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=75)
    log = p.stdout + p.stderr
    path = ROOT / "build/linux-vm-dns.log"
    path.write_bytes(log)
    assert vm.parse_guest_status(log, token, p.returncode, path) == 0, log[-5000:]
    assert b"4 passed, 0 failed" in log and b"QI_DNS_GUEST_OK" in log, log[-5000:]
    print("PASS QEMU Linux DNS: parser, /etc/hosts, symlinked resolv.conf, real UDP A query, timeout", flush=True)

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"build", prefix="qi-dns-", ignore_cleanup_errors=True) as td:
        work = Path(td)
        out = call("test", "std/net")
        assert (b"2 passed, 0 failed" if HOST == "windows" else b"4 passed, 0 failed") in out, out
        # Test TCP together with resolution through ordinary imported package.
        source = work / "integration.dp"
        source.write_text("""import "std/net"
fun main(): void {
    let l = net.listen("127.0.0.1", 0) ?? panic("listen")
    let ips = net.resolve_ipv4("localhost") ?? panic("localhost")
    let found = false
    for ip in ips { if ip == "127.0.0.1" { found = true } }
    assert(found)
    assert((l.local_port() ?? panic("port")) > 0)
    l.close() ?? panic("close")
    println("DNS_TCP_OK")
}
""", encoding="utf8")
        # Linux hosts are not guaranteed to have localhost, so only the
        # Windows system-resolver integration is mandatory on the native host.
        if HOST == "windows":
            exe = work / "integration.exe"
            call("build", "-o", exe, source)
            p = subprocess.run([str(exe)], capture_output=True, timeout=20)
            assert p.returncode == 0 and b"DNS_TCP_OK" in p.stdout, p
        units = work / "units"
        guest = work / "guest"
        call("test", "--target", "linux", "--emit-only", "-o", units, "std/net")
        call("build", "--target", "linux", "-o", guest, ROOT/"tests/dns/guest.dp")
        if HOST == "linux":
            exe = work/"units.exe"
            call("test", "--target", "windows", "--emit-only", "-o", exe, "std/net")
        print("PASS native IPv4 resolver unit tests; PE/ELF builds", flush=True)
        if "--linux-vm" in sys.argv:
            vm_test(work, units, guest)

if __name__ == "__main__":
    main()
