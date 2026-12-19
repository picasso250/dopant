# Independent Python integer byte-order oracle, shared by host and QEMU tests.
from pathlib import Path
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path

ROOT = Path(__file__).resolve().parents[2]


def oracle_program() -> str:
    rng = random.Random(607)
    rows = ['import "std/encoding/binary"']
    names = []
    for order, endian in [('le', 'little'), ('be', 'big')]:
        for kind, width, signed in [('u16', 2, False), ('u32', 4, False), ('i64', 8, True)]:
            lo = -(1 << 63) if signed else 0
            hi = (1 << (width * 8 - int(signed))) - 1
            values = [lo, hi, 0, 1, 255, 256, hi - 1] + [rng.randint(lo, hi) for _ in range(25)]
            for value in values:
                name = f"vector_{len(names)}"
                names.append(name)
                literal = str(value) if value != -(1 << 63) else "(-9223372036854775807 - 1)"
                expected = ", ".join(map(str, value.to_bytes(width, endian, signed=signed)))
                suffix = "" if signed else ' ?? panic("append")'
                rows += [f"fun {name}(): void {{",
                         f"    let expected: list[u8] = list[u8]{{ {expected} }}",
                         "    let out: list[u8] = list[u8]{ 99 }",
                         f"    binary.append_{kind}_{order}(out, {literal}){suffix}",
                         f"    assert(out.len == {width + 1} && out[0] == u8(99))",
                         f"    for i in 0..{width} {{ assert(out[i + 1] == expected[i]) }}",
                         f'    assert((binary.read_{kind}_{order}(out[..], 1) ?? panic("read")) == {literal})',
                         f"    let buf = list_fill({width + 2}, u8(77))",
                         f'    binary.put_{kind}_{order}(buf, 1, {literal}) ?? panic("put")',
                         f"    assert(buf.len == {width + 2} && buf[0] == u8(77) && buf[{width + 1}] == u8(77))",
                         f"    for i in 0..{width} {{ assert(buf[i + 1] == expected[i]) }}", "}"]
    rows += ["fun main(): void {", *["    " + n + "()" for n in names],
             '    println("DOPANT_BINARY_ORACLE_OK")', "}"]
    return chr(10).join(rows) + chr(10)


def main():
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT / "build", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        oracle = folder / "oracle.dp"
        oracle.write_text(oracle_program(), encoding="utf8")
        for source, marker in [(Path(__file__).with_name("binary_errors.dp"), b"DOPANT_BINARY_ERRORS_OK"),
                               (oracle, b"DOPANT_BINARY_ORACLE_OK")]:
            for target in ("windows", "linux"):
                exe = folder / (source.stem + (".exe" if target == "windows" else "-linux"))
                result = subprocess.run([str(compiler), "build", "--target", target,
                                         "-o", str(exe), str(source)], cwd=ROOT,
                                        capture_output=True, timeout=60)
                assert result.returncode == 0, (result.stdout, result.stderr)
                if target == host:
                    run = subprocess.run([str(exe)], cwd=ROOT, capture_output=True, timeout=30)
                    assert run.returncode == 0 and run.stdout.strip() == marker, (run.stdout, run.stderr)
    print("PASS binary: 192 independent Python byte-order vectors; read/put/append; bounds/range; PE/ELF")


if __name__ == "__main__":
    main()
