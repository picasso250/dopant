#!/usr/bin/env python3
"""Run the cross-built Qi compiler itself in a minimal native Linux VM."""
from pathlib import Path
import importlib.util
import secrets
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT/"build"/("dopant.exe" if sys.platform=="win32" else "dopant")

def main():
    spec = importlib.util.spec_from_file_location("qi_run_vm", ROOT/"tests/linux_vm/run.py")
    vm = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = vm
    spec.loader.exec_module(vm)
    kernel, qemu = vm.kernel_path(None), vm.qemu_path(None)
    token = secrets.token_hex(8)
    with tempfile.TemporaryDirectory(dir=ROOT/"build", prefix="qi-run-vm-", ignore_cleanup_errors=True) as td:
        w = Path(td)
        compiler = w/"dopant"
        result = subprocess.run([str(QI),"build","--target","linux","-o",str(compiler),"src"],
                                cwd=ROOT,capture_output=True,text=True,timeout=90)
        assert result.returncode == 0, (result.stdout,result.stderr)
        init_src=w/"init.dp"
        init_src.write_text((ROOT/"tests/linux_vm/init.dp").read_text(encoding="utf8").replace("__RUN_TOKEN__",token),encoding="utf8")
        init=w/"init"
        vm.build_elf(QI,init_src,init)
        driver_src=w/"driver.dp"
        driver_src.write_text(r'''import "std/process"
import "std/fs"
import "std/strings"
fun get32(b: list[u8], at: i64): i64 {
    let value = 0
    for i in 0..4 { value |= i64(b[at+i]) << (i*8) }
    ret value
}
fun main(): void {
    let pipe = list_fill(8, u8(0))
    assert(syscall(22, pipe.data) == 0)
    let r = get32(pipe, 0)
    let w = get32(pipe, 4)
    let data = bytes("pipe-input")
    assert(syscall(1, w, data.data, data.len) == data.len)
    assert(syscall(3, w) == 0)
    assert(syscall(33, r, 0) == 0)
    syscall(3, r)
    let rc = process.run("/dopant", list[str]{ "run", "/main.dp", "--", "hello world", "", "a\"b", "trail\\", "中文", "--", "-o" }) ?? panic("run launch")
    assert(rc == 37, "child exit")
    for name in fs.list_names("/") ?? panic("list root") {
        assert(!strings.starts_with(name, ".dopant_run_"), "temporary executable left")
    }
    println("QI_RUN_LINUX_OK")
}
''',encoding="utf8")
        driver=w/"test"
        vm.build_elf(QI,driver_src,driver)
        source=r'''import "std/os"
fun main(): void {
    let a = os.args()
    assert(a.len == 8, "argc")
    assert(a[1] == "hello world")
    assert(a[2] == "")
    assert(a[3] == "a\"b")
    assert(a[4] == "trail\\")
    assert(a[5] == "中文")
    assert(a[6] == "--")
    assert(a[7] == "-o")
    let input = os.read_stdin_all() ?? panic("stdin")
    assert(str(view(input)) == "pipe-input")
    assert((os.cwd() ?? panic("cwd")) == "/")
    println("RUN_CHILD_STDOUT")
    eprintln("RUN_CHILD_STDERR")
    exit(37)
}
'''.encode("utf8")
        import gzip
        entries=[("dev",0o40755,b"",0,0),("dev/console",0o20600,b"",5,1),
                 ("init",0o100755,init.read_bytes(),0,0),("test",0o100755,driver.read_bytes(),0,0),
                 ("dopant",0o100755,compiler.read_bytes(),0,0),("main.dp",0o100644,source,0,0),
                 ("std",0o40755,b"",0,0),("std/os",0o40755,b"",0,0)]
        for f in sorted((ROOT/"std/os").glob("*.dp")):
            entries.append(("std/os/"+f.name,0o100644,f.read_bytes(),0,0))
        entries.append(("TRAILER!!!",0,b"",0,0))
        initrd=w/"run.cpio.gz"
        initrd.write_bytes(gzip.compress(vm.cpio_newc(entries),mtime=0))
        command=[qemu,"-accel","tcg","-m","512M","-nodefaults","-display","none","-no-reboot",
                 "-serial","stdio","-kernel",str(kernel),"-initrd",str(initrd),
                 "-append","console=ttyS0 quiet rdinit=/init panic=1 nokaslr"]
        result=subprocess.run(command,capture_output=True,timeout=75,cwd=ROOT)
        log=result.stdout+result.stderr
        logfile=ROOT/"build/linux-vm-qi-run.log"
        logfile.write_bytes(log)
        assert vm.parse_guest_status(log,token,result.returncode,logfile)==0,log[-4000:]
        for marker in (b"QI_RUN_LINUX_OK",b"RUN_CHILD_STDOUT",b"RUN_CHILD_STDERR"):
            assert marker in log,log[-4000:]
        print("PASS native QEMU Linux dopant run: compiler, exact argv, pipe stdin, stdout/stderr, cwd, exit status, cleanup",flush=True)

if __name__=="__main__":
    main()
