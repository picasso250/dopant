#!/usr/bin/env python3
"""Deterministic compiler checks; --ci skips bootstrap checks already run by CI."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
QI = ROOT / "build" / ("dopant.exe" if sys.platform.startswith("win") else "dopant")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ci", action="store_true",
                        help="Skip bootstrap checks; CI runs them separately")
    args = parser.parse_args()
    result = subprocess.run(
        [str(QI), "lint", "--exact-only", "--error-format=json", "src"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf8", timeout=60,
    )
    # Lint is advisory for users. The compiler repository explicitly
    # requires a clean exact-clone report; near-clone lint stays advisory.
    if result.returncode != 0 or json.loads(result.stdout) != []:
        print(result.stdout, result.stderr, file=sys.stderr)
        return 1
    print("PASS compiler exact-clone lint gate", flush=True)

    checks = [("measure.py", ["--dopant-only"]), ("test_verifier.py", [])]
    if not args.ci:
        checks += [("test_bootstrap.py", []), ("test_source_bootstrap.py", [])]
    checks += [
        ("test_line_counts.py", []),
        ("test_asm_only.py", []),
        ("test_structured_asm.py", []),
        ("../agent_bench/test_harness.py", []),
    ]
    for program, flags in checks:
        subprocess.run([sys.executable, str(HERE / program), *flags],
                       cwd=ROOT, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
