# Minimal native Linux VM test harness

The Windows-hosted Qi compiler produces a static Linux ELF64 with no libc.
This harness runs the ELF against an **actual Linux x86-64 kernel**, not a
header check or an emulated test result. It does not install Ubuntu, Docker,
BusyBox or a disk image.

## Run

From the repository root:

```powershell
python build.py
python test.py --linux-vm
# Or only run the Linux checks after building Qi:
python tests/linux_vm/run.py
```

Requires Python 3.10+, `qemu-system-x86_64` on PATH, and a bootable Linux
x86-64 kernel. On Windows, the runner automatically looks for
`C:\Program Files\WSL\tools\kernel` (WSL's kernel); otherwise provide
`--kernel PATH` or set the `DOPANT_LINUX_KERNEL` environment variable.
This option is **not** enabled by default; plain `python test.py` still runs
without QEMU or a Linux kernel. The host-only protocol unit tests always run.

To run your own Qi source:

```powershell
python tests/linux_vm/run.py --program examples/00_hello_world.dp
# M10: checked integer division by zero exits 1 with source location:
python tests/linux_vm/run.py --program tests/m10/divzero.dp --expected-exit 1
# Deliberately failing guest, with the expected return code:
python tests/linux_vm/run.py --program path/to/exit_7.dp --expected-exit 7
# On a nonstandard installation:
python tests/linux_vm/run.py --kernel C:\path\to\bzImage --qemu C:\path\to\qemu-system-x86_64.exe
```

## Fast batch mode and cold-boot isolation

The default **standard suite uses two Linux kernel boots**, not one per test:

1. Build all twenty-one tests as independent Qi Linux ELF binaries and place them
   beside a generated Qi `/test` runner inside one initramfs. The runner
   executes `/features`, `/oracle`, `/roundtrip`, `/m8_loopback`,
   `/m8_primitives`, `/m8_2process`, `/m8_api`, `/stdlib_smoke`, `/m9_std`, `/m9_2_native`, `/m9_2_vars`, `/m9_2_cross`, `/m9_2_net`, `/pre_post`, `/map_pairs`, `/m10`, `/open_error`, `/first_class`, `/err_stmt`, `/fstrings`, and `/selective` in order.
   Each child is a distinct process, with an independently checked exit code
   and unique output marker. The orchestrator prints tagged start/end markers
   so stdout cannot accidentally be attributed to a different test.
2. Cold-boot **once more** for the deliberately failing exit-7 case, to ensure
   the PID 1 supervisor and host really report a nonzero child status.

The full combined serial trace is `build/linux-vm-batch.log`. Per-case
`build/linux-vm-<case>.log` files are *extracted sections* of that trace,
not separate boot logs. This saves repeated QEMU kernel startup time while
keeping actual Linux syscalls and separate Qi ELF processes.

To diagnose shared state, order dependencies, or cold-boot-specific bugs:

```powershell
python tests/linux_vm/run.py --isolated
```

That restores **twenty-two boots** (one for each of twenty-one independent
kernel lifetimes plus the negative control). Custom `--program` runs still
boot a single isolated Linux guest. Standard batch and isolated cases both
use the same 60-second *per-boot* timeout, without silently skipping tests.

## Why a supervisor?

The previous ad-hoc `build/fp_vm.py` launched the test executable as PID 1.
Linux deliberately panics when PID 1 exits, even with status zero. The old
script treated `Kernel panic ... exitcode=0` as a success marker.

This tracked tool compiles [`init.dp`](init.dp) as PID 1. It runs the test as
`/test`, reports the child's real exit code using a per-run random token,
then calls `SYS_reboot(LINUX_REBOOT_CMD_POWER_OFF)`. It never exits by itself.
The host requires **all** of: QEMU exit status 0, exactly one matching
exit-code record, `reboot: Power down`, no `Kernel panic`, and no failed
shutdown report. A child with exit code 7 still causes a normal VM poweroff,
but the test runner correctly reports failure unless `--expected-exit 7` was
explicitly requested. A negative-control test checks this on every full run.

The temporary initramfs uses Python's built-in CPIO/gzip creation and contains
`/init`, `/test`, `/dev/console`, plus any additional independent executable
files required by the selected test suite. No shell, dynamic linker, disk
or root privileges on the host are needed. Each boot has a 60-second timeout
(configurable with `--timeout`). The complete serial logs are saved under
`build/linux-vm-batch.log` (default standard suite),
`build/linux-vm-nonzero.log` (negative control), or
`build/linux-vm-custom.log` (custom source); `--isolated` writes separate
complete per-case boot logs.

For fast checks of the result protocol without booting a VM:

```powershell
python tests/linux_vm/test_runner.py
```
