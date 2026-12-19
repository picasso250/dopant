"""Independent Python Unicode oracle and native FFI width checks."""
from pathlib import Path
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path

ROOT = Path(__file__).resolve().parents[2]

def array(data):
    if not data:
        return "list[u8]{}"
    return "list[u8]{ " + ", ".join(map(str, data)) + " }"

def program():
    rng = random.Random(1616)
    chars = [0, 1, 127, 128, 2047, 2048, 0xd7ff, 0xe000, 0xfeff, 0xffff, 0x10000, 0x10ffff]
    samples = ["", "Hello", "中文", "🚀", "\0", "\ufeff", "".join(map(chr, chars))]
    for _ in range(64):
        samples.append("".join(chr(n) for n in (rng.randrange(0x110000) for _ in range(rng.randrange(1, 24))) if not 0xd800 <= n <= 0xdfff))
    rows = ['import "std/ffi"', 'import "std/encoding/utf16"']
    names = []
    for i, s in enumerate(samples):
        name = f"vector_{i}"
        names.append(name)
        rows += [f"fun {name}(): void {{",
                 f"    let raw: list[u8] = {array(s.encode('utf-8'))}",
                 "    let text = str(raw[..])"]
        for order in ('le', 'be'):
            rows += [f"    let expected_{order}: list[u8] = {array(s.encode('utf-16-'+order))}",
                     f'    let encoded_{order} = utf16.encode_{order}(text) ?? panic("encode")',
                     f"    assert(encoded_{order}.len == expected_{order}.len)",
                     f"    for j in 0..encoded_{order}.len {{ assert(encoded_{order}[j] == expected_{order}[j]) }}",
                     f'    assert((utf16.decode_{order}(expected_{order}[..]) ?? panic("decode")) == text)']
        if "\0" not in s:
            rows += ['    let wide = ffi.wstr(text) ?? panic("wstr")',
                     "    assert(wide.len == expected_le.len + 2)",
                     "    for j in 0..expected_le.len { assert(wide[j] == expected_le[j]) }",
                     "    assert(wide[wide.len - 1] == u8(0) && wide[wide.len - 2] == u8(0))"]
        else:
            rows += ['    match ffi.wstr(text) { ok(_) => panic("accepted NUL") err(_) => {} }']
        rows += ["}"]
    invalid8 = [b'\x80', b'\xc0\x80', b'\xc2', b'\xc2A', b'\xe0\x80\x80', b'\xed\xa0\x80', b'\xf0\x80\x80\x80', b'\xf4\x90\x80\x80', b'\xf5\x80\x80\x80', b'A\xff']
    invalid16 = [b'\x00', b'\x00\xd8', b'\x00\xdc', b'\x00\xd8A\x00', b'\x00\xd8\x00\xd8', b'A\x00\x00\xdc']
    rows += ["fun invalid(): void {"]
    for i, b in enumerate(invalid8):
        rows += [f"    let a{i}: list[u8] = {array(b)}",
                 f'    match utf16.encode_le(str(a{i}[..])) {{ ok(_) => panic("bad UTF8") err(_) => {{}} }}',
                 f'    match utf16.encode_be(str(a{i}[..])) {{ ok(_) => panic("bad UTF8") err(_) => {{}} }}',
                 f'    match ffi.wstr(str(a{i}[..])) {{ ok(_) => panic("bad wstr") err(_) => {{}} }}']
    for i, b in enumerate(invalid16):
        be = b''.join(b[j:j+2][::-1] for j in range(0,len(b),2))
        for order, data in [('le',b),('be',be)]:
            rows += [f"    let b{i}{order}: list[u8] = {array(data)}",
                     f'    match utf16.decode_{order}(b{i}{order}[..]) {{ ok(_) => panic("bad UTF16") err(_) => {{}} }}']
    rows += ["}", "fun main(): void {", *["    "+name+"()" for name in names], "    invalid()", '    println("QI_UTF16_ORACLE_OK")', "}"]
    return "\n".join(rows) + "\n"

def main():
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        source = folder/"utf16_oracle.dp"
        source.write_text(program(), encoding="utf-8")
        for src, marker in [(source,b"QI_UTF16_ORACLE_OK"), (Path(__file__).with_name("ffi_memory.dp"),b"QI_FFI_MEMORY_OK")]:
            for target in ("windows","linux"):
                exe = folder/(src.stem+(".exe" if target=="windows" else "-linux"))
                p = subprocess.run([str(compiler),"build","--target",target,"-o",str(exe),str(src)], cwd=ROOT, capture_output=True, timeout=60)
                assert p.returncode == 0, (p.stdout,p.stderr)
                if host==target:
                    p = subprocess.run([str(exe)], cwd=ROOT, capture_output=True, timeout=30)
                    assert p.returncode==0 and p.stdout.strip()==marker, (p.returncode,p.stdout,p.stderr)
    print("PASS ffi/utf16: native memory widths, unaligned/canary/truncation; 71 Python Unicode vectors, malformed UTF-8/16, wide NUL; PE/ELF")

if __name__=="__main__":
    main()