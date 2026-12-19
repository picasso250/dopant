"""No elevation: validate the ETW decoder and native Win64 header offsets."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
COMPILER = Path(os.environ["DOPANT_TEST_COMPILER"])
EXPERIMENT = ROOT / "experiments" / "lazyguard_etw"

# Frozen independent x64 Windows header oracle (layout.c), not generated
# from the Qi declarations. The optional native C probe rechecks these.
EXPECTED = """EVENT_TRACE_LOGFILEW size=448
EVENT_TRACE_LOGFILEW.LoggerName=8
EVENT_TRACE_LOGFILEW.ProcessTraceMode=28
EVENT_TRACE_LOGFILEW.EventRecordCallback=424
EVENT_TRACE_LOGFILEW.Context=440
EVENT_TRACE_LOGFILEW.EventsLost=416
EVENT_TRACE_LOGFILEW.BufferCallback=400
EVENT_TRACE_LOGFILEW.CurrentEvent=32
EVENT_TRACE_LOGFILEW.LogfileHeader=120
EVENT_RECORD size=112
EVENT_RECORD.EventHeader.ProcessId=12
EVENT_RECORD.EventHeader.TimeStamp=16
EVENT_RECORD.EventHeader.ProviderId=24
EVENT_RECORD.EventHeader.EventDescriptor.Id=40
EVENT_RECORD.EventHeader.EventDescriptor.Version=42
EVENT_RECORD.UserDataLength=86
EVENT_RECORD.UserData=96
EVENT_RECORD.UserContext=104"""

def checked(*args):
    p = subprocess.run([str(a) for a in args], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf8", errors="replace", timeout=60)
    assert p.returncode == 0, (args,p.stdout,p.stderr)
    return p.stdout.strip()

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as directory:
        folder = Path(directory)
        exe = folder/"listener.exe"
        checked(COMPILER,"build","--target","windows","-o",exe,EXPERIMENT/"listener.dp")
        assert exe.read_bytes()[:2] == b"MZ"
        if sys.platform != "win32":
            print("PASS LazyGuard ETW Windows cross-build; native decoder and ABI execution require Windows")
            return
        assert checked(exe,"--self-test") == "QI_ETW_DECODER_OK"
        actual = checked(exe,"--layout")
        assert actual == EXPECTED, actual
        gcc = shutil.which("gcc")
        if gcc:
            # A non-MinGW GCC on Windows is not an independent Windows ABI oracle.
            target = checked(gcc, "-dumpmachine")
            if "mingw" in target:
                c = folder/"layout.exe"
                checked(gcc,"-std=c11","-o",c,EXPERIMENT/"layout.c")
                observed=set(checked(c).splitlines())
                assert set(actual.splitlines()) <= observed, observed
                print("PASS LazyGuard: 18 actual C header comparisons, synthetic decoder, bounded canary")
                return
        print("PASS LazyGuard: 18 frozen Windows ABI checks, synthetic decoder, bounded canary; no MinGW header probe")

if __name__ == "__main__":
    main()
