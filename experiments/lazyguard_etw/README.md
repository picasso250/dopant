# LazyGuard: native ETW proof of concept (Windows x64)

This is a read-only process lifecycle event consumer, not an antivirus or
a driver. It subscribes to an existing ETW session via OpenTraceW,
ProcessTrace and CloseTrace, using Qi's native Win64 function pointer.
The process provider is Microsoft-Windows-Kernel-Process (keyword 0x10).
Only event ID 1/2, PID, parent PID and event version are recorded. No
command lines, executable contents, network data, hooks or enforcement.

Build with the existing compiler:
    build/dopant.exe build --target windows -o build/lazyguard-etw.exe experiments/lazyguard_etw/listener.dp

Ordinary-user decoder test:
    build/lazyguard-etw.exe --self-test

For ABI verification, layout.c can be built with an x64 Windows C compiler;
it prints the Windows header structure sizes/offsets used by the listener.
The C file is a development oracle only; the listener uses Qi and the
standard library's native memory helpers, with no linked C/C++ or .NET dependency.
The local provider manifest was inspected with Get-WinEvent -ListProvider.
Supported process-start versions: 0 through 3; stop versions: 0 through 2.
Unknown/truncated layouts are counted, not guessed. Start events include
the designated parent PID, which is not necessarily the creating process.

The callback performs bounded scalar operations and uses a 512-row
fixed-capacity ring plus cumulative counters. Once full, it overwrites
the oldest row and increments the overwrite counter; this is deliberate
history eviction, not ETW loss. It does not allocate, print, block or
access files inside the callback. It emits READY at startup and the
counters and retained rows in arrival order at shutdown. The controller
owns the session lifetime. This is an observation-only probe, not a
complete live reporting daemon.

For actual kernel-event verification, launch smoke.ps1 in an elevated
PowerShell with -ResultDir pointing to a newly created directory. It starts
a uniquely named realtime session with logman, launches five harmless cmd
children, verifies their starts/stops and parent IDs, and stops the
session in finally. It does not alter other sessions, install drivers,
create startup entries or modify security settings. A cancel.flag in the
result directory suppresses the smoke run. This first version uses the
Windows logman controller rather than implementing session creation in Qi.

Current validation: x64 layout probe and synthetic decoder test passed
(all supported versions, invalid provider, truncated/unknown payloads,
buffer overflow). On 2026-12-07, the elevated real-time smoke test passed:
all five test child process starts and stops were received, each start
had the expected parent PID, and the listener exited successfully after
the controller stopped its session. The listener reported 28 events,
15 starts, 13 stops, zero rejected layouts and zero local buffer overflows.
ETW lost-event accounting and sustained performance remain unmeasured.

## Natural layout integration

The listener now uses scalar-only natural-layout mirrors of EVENT_RECORD
and the prefix/tail of EVENT_TRACE_LOGFILEW. Every accessed header field
uses sizeof/offsetof rather than a hand-computed byte index. Two embedded
aggregate sizes (EVENT_TRACE = 88 and TRACE_LOGFILE_HEADER = 280 bytes)
remain explicit; no new inline aggregate syntax is required; the foreign
event is borrowed through the typed callback parameter, with no GC ownership.
The process provider's versioned payload offsets remain explicit schema
facts. ProcessRow is 16 bytes rather than 32; the bounded context is 8240
rather than 16432 bytes. No callback allocation or GC change is required.

Run the normal-user decoder self-test and --layout, or the automated
tests/lazyguard_etw/run.py suite (Windows native execution, optional MinGW
header oracle, Windows cross-build on Linux). The synthetic input is now a
Qi EventRecord object with natural layout, including a high unsigned PID
and an end-of-buffer canary. The earlier elevated smoke result refers to
the old version; the updated consumer needs a fresh elevated smoke run.


## Sustained observation and resource measurement

After building the listener, run in elevated PowerShell:

    $dir = Join-Path (Get-Location) ('build/observe-' + (Get-Date -Format yyyyMMdd-HHmmss))
    New-Item -ItemType Directory $dir
    pwsh -NoProfile -File experiments/lazyguard_etw/observe.ps1 -ResultDir $dir -DurationSeconds 30

Duration can be 10–86400 seconds. The harness owns a unique real-time
session, samples the consumer's CPU time, working set, private bytes and
GetProcessIoCounters every five seconds in memory, and verifies five
controlled child processes near each end of the window (the initial
children are checked when none of the ring history has been overwritten).
The session is stopped using ControlTraceW, which returns final
EventsLost and RealTimeBuffersLost. The native x64 property offsets are
checked against layout.c. The harness's PowerShell/.NET code is test
infrastructure only, not a dependency of the Qi listener. Write
cancel.flag to the result directory to request early cleanup. No
persistent ETW file, driver, service or startup entry is created.

The result.json and listener stdout/stderr are written to the result
directory; steady-state process IO counters exclude READY and final
report output. These are process-level logical IO counters, not physical
SSD writes. CPU and memory measurements are for the Qi listener only;
kernel ETW and PowerShell controller overhead are not included.

2026-12-07, Windows x64, 30.066 seconds: 59 events (32 starts, 27 stops),
zero unsupported layouts, zero ring overwrites, zero ETW events or
real-time buffers lost, all ten controlled children verified, clean exit.
The 34816-byte consumer had maximum sampled working set 5885952 bytes
(5.61 MiB), maximum sampled private bytes 3395584 (3.24 MiB), and zero
measured CPU-time, read/write-byte and read/write-operation deltas over
30.053 seconds. CPU time is subject to Windows accounting resolution.
These results are a short live baseline, not a multi-hour endurance or
high-rate throughput guarantee. Ring eviction and bounded memory are
also exercised by the synthetic decoder self-test.

The callback now accepts EventRecord directly through ptr(record) and uses
ordinary field accesses for its scalar header fields. No GC registration,
copy or cast is performed. The raw payload and ring still use ffi memory
helpers. EVENT_RECORD is borrowed only for the duration of the callback.
