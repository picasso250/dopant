#!/usr/bin/env python3
"""Reproducible runtime/diagnostics comparison; no Qi compiler modifications."""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COMPILER = ROOT / "build" / ("dopant" if sys.platform.startswith("linux") else "dopant.exe")

DIAG_CASES = {
    "cross_error_question": ("""enum FsError {\n    Missing\n}\nenum NetError {\n    Refused\n}\nfun a(): result[i64, FsError] { ret err(FsError.Missing) }\nfun b(): result[i64, NetError] {\n    let v = a()?\n    ret ok(v)\n}\n""", "E0406"),
    "typed_enum_typo": ("""enum FsError {\n    NotFound\n}\nfun main(): void { let e = FsError.NotFonud }\n""", "E0309"),
    "incomplete_match": ("""enum FsError {\n    Missing\n    Denied\n}\nfun f(e: FsError): i64 {\n    ret match e {\n        FsError.Missing => 1\n    }\n}\n""", "E0401"),
    "proposed_not_implemented": ("fun load(): !i64 {\n    err 1\n}\n", "E0103"),
}


def run(command: list[str], timeout: int = 65) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=timeout)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--linux-vm", action="store_true", help="Also run actual compiled Qi programs under Linux QEMU")
    args = parser.parse_args()
    assert COMPILER.is_file(), f"missing compiler: {COMPILER}"
    host = "linux" if sys.platform.startswith("linux") else "windows"
    with tempfile.TemporaryDirectory(prefix="qi-error-effects-", ignore_cleanup_errors=True) as temporary:
        temp = Path(temporary)
        for name, marker in (("typed", "TYPED_RESULT_OK"), ("unified", "UNIFIED_RESULT_OK")):
            source = HERE / f"{name}.dp"
            for target in ("windows", "linux"):
                ext = ".exe" if target == "windows" else ""
                binary = temp / f"{name}-{target}{ext}"
                built = run([str(COMPILER), "build", "--target", target, "-o", str(binary), str(source)])
                assert built.returncode == 0, f"{name} {target} build failed:\n{built.stdout}{built.stderr}"
                header = binary.read_bytes()[:4]
                assert header[:2] == (b"MZ" if target == "windows" else b"\x7fE")
                print(f"PASS {name} {target} image")
                if target == host:
                    executed = run([str(binary)])
                    assert executed.returncode == 0 and executed.stdout.strip() == marker, (executed.stdout, executed.stderr)
                    print(f"PASS {name} host execution: {marker}")
            if args.linux_vm:
                vm = run([sys.executable, str(ROOT / "tests/linux_vm/run.py"), "--compiler", str(COMPILER),
                          "--program", str(source), "--timeout", "65"], timeout=85)
                assert vm.returncode == 0, vm.stdout + vm.stderr
                log = (ROOT / "build/linux-vm-custom.log").read_text(encoding="utf-8", errors="replace")
                assert marker in log, f"QEMU did not print expected {marker}"
                print(f"PASS {name} native Linux QEMU execution: {marker}")
        diag_file = temp / "diagnostic.dp"
        for name, (src, code) in DIAG_CASES.items():
            diag_file.write_text(src, encoding="utf-8")
            checked = run([str(COMPILER), "check", str(diag_file)])
            assert checked.returncode != 0 and f"error[{code}]" in checked.stdout, (name, checked.stdout)
            print(f"PASS {name}: compiler reports {code}")

    inference = run([sys.executable, str(HERE / "effect_sets.py")])
    assert inference.returncode == 0, inference.stderr
    print(inference.stdout.strip())
    print("ALL ERROR HANDLING EXPERIMENTS PASSED (inferred effects: abstract model only)")


if __name__ == "__main__":
    main()
