# Independent Python gzip/zlib interoperability and RFC 1952 header tests.
from pathlib import Path
import base64
import gzip
import random
import subprocess
from contextlib import ExitStack
from batch_client import BatchClient
import sys
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]


def custom(data, flags):
    header = bytearray([31,139,8,flags,1,2,3,4,0,3])
    if flags & 4:
        extra = bytes([65,66,3,0,1,0,255])
        header += len(extra).to_bytes(2,"little") + extra
    if flags & 8:
        header += b"filename.bin" + bytes([0])
    if flags & 16:
        header += b"comment" + bytes([0])
    if flags & 2:
        header += (zlib.crc32(header)&65535).to_bytes(2,"little")
    return bytes(header)+gzip.compress(data,mtime=0)[10:]


def corpus():
    rng=random.Random(1952)
    data=[b"",b"a",bytes(range(256)),b"abc"*10000,b"x"*200000,
          rng.randbytes(70000),bytes(range(256))*300]
    for i in range(32):
        n=rng.randrange(0,4000)
        alphabet=rng.choice([2,16,256])
        data.append(bytes(rng.randrange(alphabet) for _ in range(n)))
    return data


def guest_program():
    lines=['import "std/compress/gzip"','import "std/encoding/base64"',
           'fun verify(encoded: str, expected: str): void {',
           '    let data = base64.decode(encoded) ?? panic("input")',
           '    let want = base64.decode(expected) ?? panic("expected")',
           '    let out = gzip.decompress(data[..], want.len) ?? panic("decode")',
           '    assert(base64.encode(view(out)) == expected)',
           '    let packed = gzip.compress(want[..])',
           '    let back = gzip.decompress(packed[..], want.len) ?? panic("roundtrip")',
           '    assert(base64.encode(view(back)) == expected)', '}',
           'fun main(): void {']
    for data in [b"",b"hello",bytes(range(256)),b"abc"*100]:
        for encoded in [gzip.compress(data,mtime=0),custom(data,31),
                        custom(data,2)+gzip.compress(b"",mtime=0)]:
            lines.append('    verify("'+base64.b64encode(encoded).decode()+'", "'+base64.b64encode(data).decode()+'")')
    data=b"abc"+bytes(range(256))
    packed=custom(b"abc",31)+gzip.compress(bytes(range(256)),mtime=0)
    lines.append('    verify("'+base64.b64encode(packed).decode()+'", "'+base64.b64encode(data).decode()+'")')
    lines += ['    let large = list_fill(70000, u8(65))',
              '    let packed = gzip.compress(large[..])',
              '    let again = gzip.decompress(packed[..], large.len) ?? panic("large")',
              '    assert(again.len == large.len)',
              '    for b in again { assert(b == u8(65)) }',
              '    match gzip.decompress(packed[..], large.len - 1) {',
              '        ok(_) => panic("limit ignored")',
              '        err(_) => {}', '    }',
              '    packed[packed.len - 8] ^= u8(1)',
              '    match gzip.decompress(packed[..], large.len) {',
              '        ok(_) => panic("CRC ignored")',
              '        err(e) => assert(e.is(gzip.Error))', '    }',
              '    println("QI_GZIP_VM_OK")','}']
    return chr(10).join(lines)+chr(10)


def main():
    compiler=compiler_path()
    host="windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build",ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        folder=Path(folder)
        for target in ("windows","linux"):
            exe=folder/("gzip.exe" if target=="windows" else "gzip")
            r=subprocess.run([str(compiler),"build","--target",target,"-o",str(exe),
                              str(Path(__file__).with_name("gzip_cli.dp"))],cwd=ROOT,capture_output=True,timeout=60)
            assert r.returncode==0,(r.stdout,r.stderr)
            if target==host:
                native=exe

        worker = stack.enter_context(BatchClient(native, ROOT))

        def call(mode,data,limit=300000):
            return worker.call([mode, str(limit)], base64.b64encode(data)).strip()

        def decode(data,limit=300000):
            r=call("decode",data,limit)
            if r.startswith(b"ERR:"):
                return r
            assert r.startswith(b"OK:"),r
            return base64.b64decode(r[3:],validate=True)

        samples=corpus()
        for data in samples:
            packed=base64.b64decode(call("compress",data),validate=True)
            assert packed[:10]==bytes([31,139,8,0,0,0,0,0,0,255])
            assert gzip.decompress(packed)==data
            assert zlib.decompress(packed,31)==data
            assert decode(packed,len(data))==data
            for level in [0,1,6,9]:
                ref=gzip.compress(data,compresslevel=level,mtime=0)
                assert decode(ref,len(data))==data,(len(data),level)
        assert call("compress",b"deterministic")==call("compress",b"deterministic")
        for flags in range(32):
            data=b"header options"+bytes(range(256))
            packed=custom(data,flags)
            assert zlib.decompress(packed,31)==data
            assert decode(packed,len(data))==data,flags
        members=[b"",b"one",b"",b"x"*70000,b"end",b""]
        packed=b"".join(custom(data,31) for data in members)
        expected=b"".join(members)
        assert gzip.decompress(packed)==expected
        assert decode(packed,len(expected))==expected
        assert decode(packed,len(expected)-1)==b"ERR:DEFLATE output limit exceeded"
        assert decode(packed,-1)==b"ERR:negative gzip output limit"
        assert decode(gzip.compress(b"",mtime=0),0)==b""
        assert decode(b"",0)==b"ERR:truncated gzip member"
        good=custom(b"test"*30,31)
        for cut in range(len(good)):
            assert decode(good[:cut]).startswith(b"ERR:"),cut
        # FHCRC is the low 16 bits of CRC32 over all preceding header bytes.
        hcrc=len(good)-len(gzip.compress(b"test"*30,mtime=0)[10:])-2
        for offset,mask,expected_error in [
            (0,1,b"ERR:invalid gzip header"),(2,1,b"ERR:invalid gzip header"),
            (3,128,b"ERR:invalid gzip header"),(hcrc,1,b"ERR:gzip header CRC mismatch"),
            (len(good)-8,1,b"ERR:gzip data CRC mismatch"),
            (len(good)-4,1,b"ERR:gzip uncompressed size mismatch")]:
            bad=bytearray(good);bad[offset]^=mask
            assert decode(bytes(bad))==expected_error,(offset,decode(bytes(bad)))
        for suffix in [bytes([0]),bytes(10),b"trailing garbage"]:
            assert decode(good+suffix).startswith(b"ERR:")
        rng=random.Random(1952)
        for _ in range(100):
            data=rng.randbytes(rng.randrange(0,80))
            assert decode(data).startswith(b"ERR:")
        print(f"PASS gzip: {len(samples)*4} Python streams decoded; {len(samples)} Qi streams decoded by gzip and zlib; all 32 header flag combinations, concatenation, {len(good)} truncations, CRC/ISIZE, limits, strict trailing bytes")


if __name__=="__main__":
    main()
