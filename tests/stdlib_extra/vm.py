"""Optional Linux guest integration: actual CSPRNG, temp permissions and cleanup."""
import importlib.util
from pathlib import Path
import secrets
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant")
spec = importlib.util.spec_from_file_location("qi_linux_vm_runner", ROOT / "tests/linux_vm/run.py")
assert spec and spec.loader
vm = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = vm
spec.loader.exec_module(vm)
with tempfile.TemporaryDirectory(prefix="qi-rand-fs-vm-") as d:
    work = Path(d)
    token = secrets.token_hex(8)
    init = work / "init.dp"
    init.write_text((ROOT / "tests/linux_vm/init.dp").read_text(encoding="utf8").replace("__RUN_TOKEN__", token), encoding="utf8")
    supervisor = work / "init.elf"
    vm.build_elf(QI, init, supervisor)
    code, log = vm.boot_case("rand-fs", Path(__file__).with_name("rand_fs_linux.dp"), QI, supervisor,
                             token, vm.qemu_path(None), vm.kernel_path(None), 100, work)
    assert code == 0 and b"RAND_FS_LINUX_OK" in log and b"MONOTONIC_LINUX_OK" in log, (code, log[-3000:])
    print("PASS Linux QEMU: 40 MiB getrandom, mode 0600/0700, exclusive creation, nonrecursive removal, monotonic clock")
