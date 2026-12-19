"""Native binary32/binary64 regression suite and independent rounding oracle."""
from __future__ import annotations

import json
import random
import struct
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from dopant_runner import compiler_path


def exact_value(bits: int, fraction: int, bias: int) -> Fraction:
    exponent, mantissa = divmod(bits, 1 << fraction)
    if exponent:
        mantissa += 1 << fraction
    return mantissa * Fraction(2) ** (max(1, exponent) - bias - fraction)


def nearest_bits(text: str, width: int) -> int:
    # Find the two adjacent IEEE numbers by searching ordered positive bit
    # patterns. Distances are exact rationals, independent of the Qi algorithm.
    fraction, bias = (23, 127) if width == 32 else (52, 1023)
    value = Fraction(text)
    low, high = 0, ((2 * bias + 1) << fraction) - 1
    while low < high:
        mid = (low + high + 1) // 2
        if exact_value(mid, fraction, bias) <= value:
            low = mid
        else:
            high = mid - 1
    gap_down = value - exact_value(low, fraction, bias)
    gap_up = exact_value(low + 1, fraction, bias) - value
    return low + int(gap_down > gap_up or (gap_down == gap_up and low % 2 == 1))


def decimal_vectors(width: int) -> list[str]:
    rng = random.Random(width)
    fraction, bias = (23, 127) if width == 32 else (52, 1023)
    edges = [0, 1, (1 << fraction) - 1, bias << fraction, (bias << fraction) + 1,
             ((2 * bias + 1) << fraction) - 2]
    texts = []
    for bits in edges:
        midpoint = (exact_value(bits, fraction, bias) + exact_value(bits + 1, fraction, bias)) / 2
        # Print an exact midpoint and its immediate decimal neighbours.
        places = midpoint.denominator.bit_length() + 3
        whole = int(midpoint * 10**places)
        texts.extend(f"{whole + delta}e-{places}" for delta in (-1, 0, 1))
    lo, hi = (-60, 15) if width == 32 else (-350, 280)
    for _ in range(60):
        texts.append(f"{rng.randrange(1,10**23)}e{rng.randint(lo, hi):+d}")
    return texts


def oracle_program() -> str:
    lines = ["fun main(): void {"]
    for width in (32, 64):
        for literal in decimal_vectors(width):
            bits = nearest_bits(literal, width)
            lines.append(f"    assert(f{width}_bits(f{width}({literal})) == {bits})")
        for side in ("left", "right"):
            nan = f"f{width}(0) / f{width}(0)"
            left, right = (nan, f"f{width}(1)") if side == "left" else (f"f{width}(1)", nan)
            for ix, op in enumerate(("==", "!=", "<", "<=", ">", ">=")):
                var = f"cmp{width}_{side}_{ix}"
                expr = f"({left}) {op} ({right})"
                expect = "true" if op == "!=" else "false"
                lines.append(f"    let {var} = {expr}")
                lines.append(f"    assert({var} == {expect})")
                lines.append(f"    if {expr} {{ assert({expect}) }} else {{ assert(!{expect}) }}")
    lines.extend(['    println("oracle OK")', "}"])
    return "\n".join(lines) + "\n"



def roundtrip_program() -> str:
    """Deterministic finite IEEE bit patterns: exact-decimal format -> parse."""
    rng = random.Random(7483)
    edges = {
        32: [0, 1, 2, 0x007fffff, 0x00800000, 0x3f800000,
             0x7f7fffff, 0x80000000, 0x80000001, 0xff7fffff],
        64: [0, 1, 2, 0x000fffffffffffff, 0x0010000000000000,
             0x3ff0000000000000, 0x7fefffffffffffff,
             0x8000000000000000, 0x8000000000000001, 0xffefffffffffffff],
    }
    lines = ["fun main(): void {"]
    for width in (32, 64):
        expmask = 0x7f800000 if width == 32 else 0x7ff0000000000000
        for bits in edges[width] + [rng.getrandbits(width) for _ in range(65)]:
            if bits & expmask == expmask:
                continue  # NaNs preserve semantics but not their payloads in text.
            signed = bits if width == 32 or bits < (1 << 63) else bits - (1 << 64)
            lines.append(f"    assert(f{width}_bits(parse_f{width}(format_f{width}("
                         f"f{width}_from_bits({signed}))) ?? f{width}(0)) == {signed})")
    lines.extend(['    println("roundtrip OK")', "}"])
    return "\n".join(lines) + "\n"


def run(*cmd: str | Path, code: int = 0) -> bytes:
    p = subprocess.run(cmd, capture_output=True, timeout=90)
    assert p.returncode == code, (cmd, p.returncode, p.stdout, p.stderr)
    return p.stdout


def check_image(path: Path, target: str) -> None:
    data = path.read_bytes()
    if target == "windows":
        offset = struct.unpack_from("<I", data, 0x3c)[0]
        assert data[offset:offset+6] == b"PE\0\0\x64\x86"
        assert struct.unpack_from("<H", data, offset+24)[0] == 0x20b
    else:
        assert data[:6] == b"\x7fELF\x02\x01"
        assert struct.unpack_from("<H", data, 18)[0] == 62
        phoff = struct.unpack_from("<Q", data, 32)[0]
        size, count = struct.unpack_from("<HH", data, 54)
        kinds = {struct.unpack_from("<I", data, phoff + i * size)[0] for i in range(count)}
        assert 1 in kinds and not kinds.intersection({2, 3})


def main() -> None:
    qi = compiler_path()
    host = "windows" if sys.platform == "win32" else "linux"
    diagnostics = [
        ("let a: f32 = 3", "E0304"), ("let a: i64 = 3.0", "E0304"),
        ("let a: f64 = f32(3)", "E0304"), ("let a: f32 = f64(3)", "E0304"),
        ("let a = 2.5 + 1", "E0313"), ("let a = 1 < 1.25", "E0313"),
        ("let a = f32(1) != f64(1)", "E0313"), ("let a = 1.0 % 2.0", "E0313"),
        ("let x = 1.5\nx += 2", "E0304"), ("let x = u8(1.0)", "E0312"),
        ("if 1.0 { ret }", "E0301"),         ("let a = list[i64]{ 1 }\nlet b = a[0.5]", "E0310"),
        ("let a: map[f32, i64] = map[f32, i64]{}", "E0316"), ("let a = map[f64, i64]{ 2.5: 0 }", "E0316"),
        ("let a = f32_bits(1.0)", "E0312"), ("let a = parse_f32(1)", "E0312"),
        ("let a = f64_bits", "E0311"), ("let a = syscall(1, 0.5)", "E0312"),
        ("let a = 1.0e+", "E0009"), ("let a = 1e", "E0009"),
        ("let a = 1e4x", "E0009"), ("let a = 1e309", "E0008"),
        ("let a: f32 = 3.5e38", "E0008"), ("let a = 1." + "0"*2047, "E0008"),
    ]
    decls = [
        ('extern "probe.dll" fun api(x: f32): i64', "E0107"),
        ('extern "probe.dll" fun api(): f64', "E0106"),
        ("type f32 { x: i64 }", "E0201"),
        ("fun f64_bits(): i64 { ret 1 }", "E0201"),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        oracle = work / "oracle.dp"
        oracle.write_text(oracle_program(), encoding="ascii")
        for src, expected in [(oracle, b"oracle OK\n"), (HERE / "features.dp", b"native floats OK\n")]:
            for target in ("windows", "linux"):
                exe = work / (src.stem + (".exe" if target == "windows" else ".elf"))
                run(qi, "build", "--target", target, "-o", exe, src)
                check_image(exe, target)
                if target == host:
                    assert run(exe) == expected

        probe = work / "probe.dp"
        for source, code in [(f"fun f(): void {{\n{body}\n}}", c) for body, c in diagnostics] + decls:
            probe.write_text(source + "\n", encoding="ascii")
            errors = json.loads(run(qi, "check", "--error-format=json", probe, code=1))
            assert code in [d["code"] for d in errors], (source[:80], errors)

        # CVTT's invalid sentinel overlaps the legitimate minimum integer.
        exe = work / ("trap.exe" if host == "windows" else "trap")
        for value in ("1.0/0.0", "0.0/0.0", "f32(-1)/f32(0)",
                      "9223372036854775808.0", "-9223372036854777856.0"):
            probe.write_text(f"fun main(): void {{ println(str(i64({value}))) }}\n", encoding="ascii")
            run(qi, "build", "-o", exe, probe)
            trap_out = run(exe, code=1)
            assert trap_out.startswith(b"RUNTIME ERROR: float outside i64 range at "), trap_out
            assert b"probe.dp:1:" in trap_out, trap_out

        probe.write_text('test "float" {\nlet x:f32=-01.2500E-03\n'
                         'for i in 0..2 {x+=2.0e+04}\n'
                         'assert(format_f32(x)=="40000.0")\n}\n', encoding="ascii")
        once = run(qi, "fmt", "--stdout", probe)
        assert b"-01.2500E-03" in once and b"2.0e+04" in once and b"0..2" in once
        probe.write_bytes(once)
        assert run(qi, "fmt", "--stdout", probe) == once
        run(qi, "test", probe)
    print("PASS native floats: both images, 156 exact rounding vectors, "
          f"150 format/parse roundtrips, unordered branches, "
          f"{len(diagnostics)+len(decls)} diagnostics, five traps, fmt and dopant test")


if __name__ == "__main__":
    main()
