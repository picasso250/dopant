"""Cross-platform build plus deterministic Python datetime differential oracle."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]
SRC = Path(__file__).with_name("strings_time.dp")


def main():
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    rng = random.Random(607)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    rows = []
    for _ in range(320):
        ms = rng.randrange(-62135596800000 + 86400000, 253402300800000 - 86400000)
        dt = epoch + timedelta(milliseconds=ms)
        shift = rng.randrange(-1439, 1440)
        local = dt.astimezone(timezone(timedelta(minutes=shift)))
        text = local.isoformat(timespec="milliseconds")
        canonical = dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        rows.append(f'    assert((time.parse_rfc3339("{text}") ?? panic("parse")) == {ms})')
        rows.append(f'    assert((time.format_rfc3339({ms}) ?? panic("format")) == "{canonical}")')
    with tempfile.TemporaryDirectory(dir=ROOT / "build", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        oracle = folder / "oracle.dp"
        oracle.write_text('import "std/time"\nfun main(): void {\n' + '\n'.join(rows) + '\n    println("QI_TIME_ORACLE_OK")\n}\n', encoding="utf8")
        for source, expected in ((SRC, b"QI_STRINGS_TIME_OK"), (oracle, b"QI_TIME_ORACLE_OK")):
            for target in ("windows", "linux"):
                binary = folder / (source.stem + (".exe" if target == "windows" else "-linux"))
                proc = subprocess.run([str(compiler), "build", "--target", target, "-o", str(binary), str(source)], cwd=ROOT, capture_output=True, timeout=60)
                assert proc.returncode == 0, (target, proc.stdout, proc.stderr)
                if target == host:
                    run = subprocess.run([str(binary)], cwd=ROOT, capture_output=True, timeout=30)
                    assert run.returncode == 0 and run.stdout.strip() == expected, (run.returncode, run.stdout, run.stderr)
    print("PASS strings/time: native edge cases; 320 independent datetime parse+format vectors; PE/ELF builds")


if __name__ == "__main__":
    main()
