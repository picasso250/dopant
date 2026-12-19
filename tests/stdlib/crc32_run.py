# Independent seeded CRC32 oracle; reused by the Linux VM.
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]


def oracle_program():
    rng = random.Random(1952)
    rows = ['import "std/hash/crc32"', 'import "std/encoding/base64"',
            'fun verify(encoded: str, seed: i64, expected: i64, split: i64): void {',
            '    let raw = base64.decode(encoded) ?? panic("fixture")',
            '    let data = view(raw)',
            '    assert(crc32.update(seed, data) == expected)',
            '    assert(crc32.update(crc32.update(seed, data[..split]), data[split..]) == expected)',
            '}', 'fun main(): void {']
    import base64
    for n in [0,1,2,7,8,15,16,31,32,63,64,255,256,1024,4096] + [rng.randrange(1024) for _ in range(64)]:
        raw = rng.randbytes(n)
        seed = rng.randrange(1 << 32)
        enc = base64.b64encode(raw).decode()
        rows.append(f'    verify("{enc}", {seed}, {zlib.crc32(raw, seed)}, {rng.randrange(n+1)})')
    rows += ['    println("QI_CRC32_ORACLE_OK")', '}']
    return chr(10).join(rows) + chr(10)


def main():
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT / "build", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        source = folder / "crc_oracle.dp"
        source.write_text(oracle_program(), encoding="ascii")
        for target in ("windows", "linux"):
            image = folder / ("crc.exe" if target == "windows" else "crc")
            build = subprocess.run([str(compiler), "build", "--target", target, "-o", str(image), str(source)],
                                   cwd=ROOT, capture_output=True, timeout=60)
            assert build.returncode == 0, (build.stdout, build.stderr)
            if target == host:
                run = subprocess.run([str(image)], capture_output=True, timeout=30)
                assert run.returncode == 0 and run.stdout.strip() == b"QI_CRC32_ORACLE_OK", (run.stdout, run.stderr)
        unit = subprocess.run([str(compiler), "test", "std/hash/crc32"], cwd=ROOT, capture_output=True, timeout=30)
        assert unit.returncode == 0, (unit.stdout, unit.stderr)
    print("PASS CRC32: 79 independent zlib seeded vectors and split updates; all 256 table entries verified")


if __name__ == "__main__":
    main()
