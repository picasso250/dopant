"""Cross-check native Qi SHA-256 against Python hashlib, including random binary input."""
import hashlib
import os
import pathlib
import random
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
QI = pathlib.Path(os.environ.get("DOPANT_BIN", str(ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant"))))
SRC = pathlib.Path(__file__).with_name("sha256_file.dp")

def main():
    if not QI.exists():
        raise SystemExit(f"Build Qi first: missing {QI}")
    subprocess.run([str(QI), "test", str(ROOT / "std" / "crypto" / "sha256")],
                   cwd=ROOT, check=True)
    rnd = random.Random(20261205)
    sizes = [0, 1, 3, 55, 56, 57, 63, 64, 65, 119, 120, 127, 128, 255,
             512, 1024, 4096, 65536, 262144]
    sizes += [rnd.randrange(0, 5000) for _ in range(30)]
    with tempfile.TemporaryDirectory() as tmp:
        folder = pathlib.Path(tmp)
        binary = folder / ("sha256_file.exe" if sys.platform == "win32" else "sha256_file")
        subprocess.run([str(QI), "build", "--std-root", str(ROOT / "std"), "-o", str(binary), str(SRC)],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        path = folder / "input.bin"
        start = time.perf_counter()
        for i, size in enumerate(sizes):
            data = bytes(rnd.getrandbits(8) for _ in range(size))
            path.write_bytes(data)
            got = subprocess.check_output([str(binary), str(path)], cwd=ROOT, text=True).strip()
            expected = hashlib.sha256(data).hexdigest()
            if got != expected:
                raise AssertionError(f"case {i} size {size}: expected {expected}, got {got}")
        elapsed = time.perf_counter() - start
        print(f"hashlib oracle: {len(sizes)} cases passed ({elapsed:.3f}s, includes process startup)")
        path.write_bytes(b"a" * 1_000_000)
        assert subprocess.check_output([str(binary), str(path)], cwd=ROOT, text=True).strip() == "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
        print("NIST million-a vector passed")
        for size in (1 << 20, 4 << 20):
            data = bytes((i % 251 for i in range(size)))
            path.write_bytes(data)
            t0 = time.perf_counter()
            got = subprocess.check_output([str(binary), str(path)], cwd=ROOT, text=True).strip()
            dt = time.perf_counter() - t0
            assert got == hashlib.sha256(data).hexdigest()
            print(f"size={size} bytes; Qi {dt:.3f}s; throughput={size / (1 << 20) / dt:.2f} MiB/s (includes startup)")

if __name__ == "__main__":
    main()
