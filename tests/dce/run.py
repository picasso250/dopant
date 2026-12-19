#!/usr/bin/env python3
"""DCE must remove unreachable cycles/closures and retain all symbolic roots."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant")))
SOURCE = Path(__file__).with_name("main.dp")
DEAD = (b"QI_DCE_DEAD_CYCLE_A", b"QI_DCE_DEAD_CYCLE_B", b"QI_DCE_DEAD_CLOSURE")
LIVE = (b"QI_DCE_DIRECT_LEAF", b"QI_DCE_INDIRECT", b"QI_DCE_LIVE_CLOSURE", b"QI_DCE_ADDRESS_ONLY", b"QI_DCE_ASM_TARGET", b"QI_DCE_ASM_DATA_TARGET", b"QI_DCE_OK")
DEAD_VIEW = (777001).to_bytes(8, "little")
LIVE_VIEW = (888001).to_bytes(8, "little")

with tempfile.TemporaryDirectory(prefix="qi-dce-") as td:
    for target in ("windows", "linux"):
        outputs = []
        for legacy in (False, True):
            out = Path(td) / (target + str(legacy) + (".exe" if target == "windows" else ""))
            cmd = [str(QI), "build", "--target", target, "-o", str(out), str(SOURCE)]
            if legacy:
                cmd.insert(2, "--legacy-asm")
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            assert r.returncode == 0, (r.stdout, r.stderr)
            data = out.read_bytes()
            assert all(x not in data for x in DEAD), (target, legacy, "dead marker retained")
            assert all(x in data for x in LIVE), (target, legacy, "live marker missing")
            assert DEAD_VIEW not in data, (target, legacy, "dead local view table retained")
            assert LIVE_VIEW in data, (target, legacy, "live local view table missing")
            outputs.append(data)
            if target == ("windows" if os.name == "nt" else "linux"):
                r = subprocess.run([str(out)], capture_output=True, timeout=10)
                assert r.returncode == 0 and b"QI_DCE_OK" in r.stdout, r
        assert outputs[0] == outputs[1], target
    # Dead functions must still be typechecked before link-time elimination.
    invalid = Path(td) / "invalid.dp"
    invalid.write_text("fun dead(): i64 { ret missing() }\nfun main(): void {}\n", encoding="utf8")
    r = subprocess.run([str(QI), "build", "-o", str(Path(td) / "invalid"), str(invalid)], cwd=ROOT, capture_output=True, timeout=30)
    assert r.returncode != 0 and b"missing" in r.stdout + r.stderr, r
print("PASS DCE: unreachable cycles/closures/local view tables removed; direct/indirect calls, raw addresses, native ASM references retained; PE/ELF parity; dead code still checked")
