"""Independent exact reference vectors for strict UTF-8, PRNG and clock conversion."""
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant")
NL = chr(10)

def run(work, *args):
    result = subprocess.run([str(QI), *map(str, args)], cwd=work, capture_output=True,
                            text=True, encoding="utf8", timeout=90)
    assert result.returncode == 0, (result.stdout[-4000:], result.stderr)
    return result.stdout

def utf8_oracle(work, rng):
    # Exhaust every one- and two-byte input, then sampled longer strings
    # and valid scalars, including boundary values and noncharacters.
    samples = [b""] + [bytes([b]) for b in range(256)]
    samples += [i.to_bytes(2, "big") for i in range(65536)]
    samples += [bytes(rng.randrange(256) for _ in range(rng.randrange(3, 9))) for _ in range(2048)]
    scalars = [0, 127, 128, 2047, 2048, 55295, 57344, 65279, 65533, 65535, 65536, 1114111]
    scalars += [x for x in (rng.randrange(0x110000) for _ in range(1024)) if not 0xd800 <= x <= 0xdfff]
    samples += [chr(x).encode("utf8") for x in scalars]
    # Record: length, expected scalar count (+1; 0 means invalid),
    # followed by 8 padded raw bytes.
    records = bytearray()
    for data in samples:
        try:
            count = len(data.decode("utf8")) + 1
        except UnicodeDecodeError:
            count = 0
        records += bytes([len(data), count]) + data.ljust(8, bytes([0]))
    (work / "utf8.bin").write_bytes(records)
    (work / "scalars.bin").write_bytes(b"".join(struct.pack("<qB4s", x, len(chr(x).encode("utf8")), chr(x).encode("utf8")) for x in scalars))
    src = work / "utf8_oracle.dp"
    src.write_text("""import "std/encoding/utf8"
import "std/encoding/binary"
fun main() {
    let data = view(embed("utf8.bin"))
    for i in 0..(data.len / 10) {
        let at = i * 10
        let n = i64(data[at])
        let expected = i64(data[at + 1])
        let text = str(data[at + 2..at + 2 + n])
        assert(utf8.valid(text) == (expected != 0), str(i))
        match utf8.count(text) {
            ok(v) => assert(expected == v + 1, str(i))
            err(_) => assert(expected == 0, str(i))
        }
        if expected > 0 {
            let pos = 0
            let actual = 0
            let output: list[u8] = list[u8]{}
            for pos < text.len {
                let r = utf8.decode(text, pos) ?? panic("decode")
                assert(utf8.sequence_width(text, pos) == r.width)
                utf8.append(output, r.value) ?? panic("append")
                pos += r.width
                actual += 1
            }
            assert(actual == expected - 1)
            assert(str(view(output)) == text)
        }
    }
    let values = view(embed("scalars.bin"))
    for i in 0..(values.len / 13) {
        let at = i * 13
        let cp = binary.read_i64_le(values, at) ?? panic("scalar")
        let n = i64(values[at + 8])
        let expected = str(values[at + 9..at + 9 + n])
        let text = utf8.encode(cp) ?? panic("encode")
        assert(text == expected)
        let r = utf8.decode(expected, 0) ?? panic("decode")
        assert(r.value == cp && r.width == n)
    }
    println("UTF8_ORACLE_OK")
}
""", encoding="utf8")
    assert run(work, "run", src).strip() == "UTF8_ORACLE_OK"
    print(f"PASS UTF-8: {len(samples)} Python validity/count vectors and {len(scalars)} scalar vectors")

def random_oracle(work, rng):
    modulus = 2147483647
    size = modulus - 1
    seeds = [-(1 << 63), -size, -1, 0, 1, size, (1 << 63) - 1, 739806647]
    seeds += [rng.randrange(-(1 << 63), 1 << 63) for _ in range(128)]
    lines = ['import "std/random"', 'fun main() {']
    for i, seed in enumerate(seeds):
        s = seed % size or 1
        lines.append(f"    let g{i} = random.new({seed})")
        for _ in range(12):
            s = s * 16807 % modulus
            lines.append(f"    assert(g{i}.next_i64() == {s})")
        for n in (1, 2, 4, 7, 1000, size // 2 + 1, size - 1, size):
            limit = size - size % n
            while True:
                s = s * 16807 % modulus
                if s - 1 < limit:
                    break
            lines.append(f'    assert((g{i}.intn({n}) ?? panic("intn")) == {(s - 1) % n})')
    lines.extend(['    println("RANDOM_ORACLE_OK")', '}'])
    src = work / "random_oracle.dp"
    src.write_text(NL.join(lines) + NL, encoding="utf8")
    assert run(work, "run", src).strip() == "RANDOM_ORACLE_OK"
    print(f"PASS Park-Miller: {len(seeds)} seeds, {len(seeds) * 20} exact reference outputs")

def time_oracle(work, rng):
    max_i64 = 2**63 - 1
    maxf = max_i64 // 3
    frequencies = (1, 2, 3, 7, 10, 1000, 10**7, 10**9, max_i64 // 10**9, max_i64 // 10**9 + 1, maxf)
    pairs = [(t, f) for f in frequencies for t in (0, 1, f-1, f, f+1, max_i64)]
    pairs += [(rng.randrange(max_i64 + 1), rng.randrange(1, maxf + 1)) for _ in range(1200)]
    pairs += [(rng.randrange(max_i64 + 1), rng.randrange(1, 10**9+1)) for _ in range(600)]
    pkg = work / "time"
    shutil.copytree(ROOT / "std/time", pkg)
    (pkg / "vectors.bin").write_bytes(b"".join(struct.pack("<qqq", t, f, t * 10**9 // f if t * 10**9 // f <= max_i64 else -1) for t, f in pairs))
    (pkg / "oracle_test.dp").write_text("""import "std/encoding/binary"
test "exact Python clock conversion oracle" {
    let data = view(embed("vectors.bin"))
    for i in 0..(data.len / 24) {
        let t = binary.read_i64_le(data, i * 24) ?? panic("ticks")
        let f = binary.read_i64_le(data, i * 24 + 8) ?? panic("frequency")
        let e = binary.read_i64_le(data, i * 24 + 16) ?? panic("expected")
        match ticks_to_ns(t, f) {
            ok(v) => assert(v == e, str(i))
            err(x: Error) => assert(e == -1 && x == Error.Overflow, str(i))
            err(x) => panic(str(x))
        }
    }
}
""", encoding="utf8")
    out = run(work, "test", pkg, "--filter", "exact Python clock conversion oracle")
    assert "1 passed, 0 failed" in out, out
    print(f"PASS monotonic conversion: {len(pairs)} exact Python integer vectors")

def main():
    rng = random.Random(20261209)
    with tempfile.TemporaryDirectory(prefix="qi-text-random-time-") as tmp:
        work = Path(tmp)
        utf8_oracle(work, rng)
        random_oracle(work, rng)
        time_oracle(work, rng)

if __name__ == "__main__":
    main()
