"""Public API end-to-end tests in an isolated temporary working directory."""
from pathlib import Path
import base64
import hashlib
import hmac
import math
import random
import struct
import subprocess
import urllib.parse
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant")
with tempfile.TemporaryDirectory(prefix="qi-stdlib-extra-") as tmp:
    work = Path(tmp)
    for name, count in [("fs", 5), ("hex", 2), ("math", 3), ("url", 2), ("rand", 1), ("utf8", 3)]:
        src = Path(__file__).with_name(name + "_test.dp")
        p = subprocess.run([str(QI), "test", str(src)], cwd=work, capture_output=True, text=True, encoding="utf8", timeout=60)
        assert p.returncode == 0 and f"{count} passed, 0 failed" in p.stdout, (p.stdout, p.stderr)
        print(p.stdout)
        for target in ("windows", "linux"):
            p = subprocess.run([str(QI), "test", "--target", target, "--emit-only", "-o", str(work / ("test-" + target)), str(src)], cwd=work, capture_output=True, text=True, encoding="utf8", timeout=60)
            assert p.returncode == 0, (p.stdout, p.stderr)
    rng = random.Random(20261209)
    # Positive finite binary64 bit patterns, including exponent boundaries.
    values = [0, 1, 2, (1 << 52) - 1, 1 << 52, 0x7fefffffffffffff, 13510798882111487]
    for exponent in range(1, 2047):
        values.append((exponent << 52) | rng.getrandbits(52))
    values.extend(rng.randrange(0x7ff0000000000000) for _ in range(2048))
    def as_float(bits):
        return struct.unpack(">d", struct.pack(">Q", bits))[0]
    def bits(value):
        return struct.unpack(">Q", struct.pack(">d", value))[0]
    reference = [bits(math.sqrt(as_float(v))) for v in values]
    raw = bytes(range(256))
    path_ref = urllib.parse.quote_from_bytes(raw, safe="$&+:=@")
    query_ref = urllib.parse.quote_from_bytes(raw, safe="").replace("%20", "+")
    (work / "oracle.bin").write_bytes(b"".join(struct.pack("<QQ", v, r) for v, r in zip(values, reference)))
    probe = work / "oracle.dp"
    probe.write_text(
        'import "std/math"' + chr(10) + 'import "std/net/url"' + chr(10) + 'import "std/encoding/binary"' + chr(10)
        + 'fun main() {' + chr(10)
        + 'let data = view(embed("oracle.bin"))' + chr(10)
        + 'for i in 0..(data.len / 16) {' + chr(10)
        + 'let v = binary.read_i64_le(data, i * 16) ?? panic("vector")' + chr(10)
        + 'let expected = binary.read_i64_le(data, i * 16 + 8) ?? panic("reference")' + chr(10)
        + 'assert(f64_bits(math.sqrt(f64_from_bits(v))) == expected)' + chr(10)
        + '}' + chr(10)
        + 'let raw: list[u8] = list[u8]{}' + chr(10)
        + 'for i in 0..256 { push(raw, u8(i)) }' + chr(10)
        + 'assert(url.path_escape(str(view(raw))) == "' + path_ref + '")' + chr(10)
        + 'assert(url.query_escape(str(view(raw))) == "' + query_ref + '")' + chr(10)
        + 'println("oracle OK")' + chr(10) + '}' + chr(10),
        encoding="utf8")
    result = subprocess.run([str(QI), "run", str(probe)], cwd=work, capture_output=True, text=True, encoding="utf8", timeout=60)
    assert result.returncode == 0 and result.stdout.strip() == "oracle OK", (result.stdout, result.stderr)
    print(f"PASS {len(values)} binary64 sqrt oracle vectors and all 256 URL escape bytes")
    print("PASS public APIs, both target builds")

    # Cross-module independent HMAC and all four Base64 mode oracles.
    rng = random.Random(20261209)
    def rb(n):
        return bytes(rng.randrange(256) for _ in range(n))
    keys = (0, 1, 20, 31, 32, 63, 64, 65, 127, 128, 129, 131, 256)
    sizes = (0, 1, 55, 56, 63, 64, 65, 127, 128, 129, 257)
    cases = [(rb(k), rb(m)) for k in keys for m in sizes]
    cases += [(rb(rng.randrange(257)), rb(rng.randrange(600))) for _ in range(100)]
    lines = ['import "std/crypto/hmac"', 'import "std/encoding/hex"', 'import "std/encoding/base64"', 'fun main() {']
    for i, (key, msg) in enumerate(cases):
        expected = hmac.new(key, msg, hashlib.sha256).hexdigest()
        lines.extend([
            f'    let k{i} = hex.decode("{key.hex()}") ?? panic("key")',
            f'    let m{i} = hex.decode("{msg.hex()}") ?? panic("message")',
            f'    assert(hmac.hex_digest(view(k{i}), view(m{i})) == "{expected}", "HMAC hex {i}")',
            f'    assert(hex.encode(view(hmac.digest(view(k{i}), view(m{i})))) == "{expected}", "HMAC raw {i}")',
        ])
    payloads = [rb(n) for n in range(130)] + [rb(rng.randrange(500)) for _ in range(100)] + [bytes(range(256))]
    for i, data in enumerate(payloads):
        lines.append(f'    let d{i} = hex.decode("{data.hex()}") ?? panic("data")')
        standard = base64.b64encode(data).decode("ascii")
        urlsafe = base64.urlsafe_b64encode(data).decode("ascii")
        for suffix, encoded in (("", standard), ("_url", urlsafe), ("_raw", standard.rstrip("=")), ("_raw_url", urlsafe.rstrip("="))):
            lines.extend([
                f'    assert(base64.encode{suffix}(view(d{i})) == "{encoded}", "encode {i}{suffix}")',
                f'    assert(hex.encode(view(base64.decode{suffix}("{encoded}") ?? panic("decode"))) == "{data.hex()}", "decode {i}{suffix}")',
            ])
    lines.extend(['    println("crypto oracle OK")', '}'])
    probe = work / "crypto_oracle.dp"
    probe.write_text(chr(10).join(lines) + chr(10), encoding="utf8")
    result = subprocess.run([str(QI), "run", str(probe)], cwd=work, capture_output=True, text=True, encoding="utf8", timeout=60)
    assert result.returncode == 0 and result.stdout.strip() == "crypto oracle OK", (result.stdout, result.stderr)
    print(f"PASS {len(cases)} HMAC and {len(payloads)} x 4 Base64 independent oracle cases")

# Independent UTF-8, PRNG and exact monotonic conversion vectors.
from text_random_time import main as text_random_time_oracle
text_random_time_oracle()
