# Differential raw DEFLATE oracle using Python's zlib, no product dependency.
from pathlib import Path
import base64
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


def raw(data, level=6, strategy=zlib.Z_DEFAULT_STRATEGY):
    c = zlib.compressobj(level, zlib.DEFLATED, -15, 8, strategy)
    return c.compress(data) + c.flush()


def corpus():
    rng = random.Random(1951)
    samples = [b"", b"a", bytes(range(256)), b"abc"*1000,
               b"a"*100000, bytes(range(256))*300,
               rng.randbytes(70000), (b"abcde"*15000)+rng.randbytes(4000)]
    for i in range(48):
        n = rng.randrange(0, 6000)
        alphabet = rng.choice([2, 5, 16, 256])
        samples.append(bytes(rng.randrange(alphabet) for _ in range(n)))
    return samples


def match_fixture(distances, lengths):
    # Hand-encode a fixed-Huffman block, including deliberately overlapping
    # matches which a normal encoder might choose not to emit.
    acc = 0
    count = 0
    def put(value, width):
        nonlocal acc, count
        acc |= value << count
        count += width
    def reverse(value, width):
        return int(f"{value:0{width}b}"[::-1], 2)
    def lit(sym):
        if sym < 144:
            code, width = sym + 48, 8
        elif sym < 256:
            code, width = sym - 144 + 400, 9
        elif sym < 280:
            code, width = sym - 256, 7
        else:
            code, width = sym - 280 + 192, 8
        put(reverse(code, width), width)
    bases = [3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258]
    extras = [0]*8 + [1]*4 + [2]*4 + [3]*4 + [4]*4 + [5]*4 + [0]
    put(3, 3)
    want = bytearray(random.Random(258).randbytes(max(distances)))
    for b in want:
        lit(b)
    for distance in distances:
        for length in lengths:
            idx = max(i for i,b in enumerate(bases) if b <= length)
            lit(257 + idx)
            put(length - bases[idx], extras[idx])
            ds = 0
            for i in range(30):
                extra = 0 if i < 4 else i//2 - 1
                base = i+1 if i < 4 else ((2+(i&1)) << extra)+1
                if base <= distance:
                    ds, db, de = i, base, extra
            put(reverse(ds,5),5)
            put(distance-db,de)
            for _ in range(length):
                want.append(want[-distance])
    lit(256)
    packed = acc.to_bytes((count+7)//8, "little")
    assert zlib.decompress(packed,-15) == want
    return packed, bytes(want)


def guest_program():
    rng = random.Random(66)
    vectors = [b"", b"abc", bytes(range(256)), b"abcde"*2000,
               b"a"*70000, bytes(range(256))*140,
               bytes(rng.randrange(16) for _ in range(2000))]
    lines = ['import "std/compress/flate"', 'import "std/encoding/base64"',
             'fun verify(encoded: str, expected: str): void {',
             '    let data = base64.decode(encoded) ?? panic("input")',
             '    let want = base64.decode(expected) ?? panic("expected")',
             '    let out = flate.decompress(data[..], want.len) ?? panic("decode")',
             '    assert(base64.encode(view(out)) == expected)',
             '    let packed = flate.compress(want[..])',
             '    let back = flate.decompress(packed[..], want.len) ?? panic("roundtrip")',
             '    assert(base64.encode(view(back)) == expected)', '}',
             'fun main(): void {']
    for data in vectors:
        # Generate compact fixtures for large inputs inside Qi, rather than
        # embedding megabytes of base64 literals in a compiler test.
        if len(data) > 10000:
            continue
        for level, strategy in [(0,zlib.Z_DEFAULT_STRATEGY),(6,zlib.Z_FIXED),(6,zlib.Z_DEFAULT_STRATEGY)]:
            lines.append('    verify("' + base64.b64encode(raw(data,level,strategy)).decode() + '", "' + base64.b64encode(data).decode() + '")')
    packed, want = match_fixture([1,2,3,7,8,15,16,31,32,33], [3,7,8,9,16,33,257,258])
    lines.append('    verify("' + base64.b64encode(packed).decode() + '", "' + base64.b64encode(want).decode() + '")')
    lines += ['    let large = list_fill(70000, u8(65))',
              '    let zipped = flate.compress(large[..])',
              '    assert(zipped.len < 1000)',
              '    let again = flate.decompress(zipped[..], large.len) ?? panic("large")',
              '    assert(again.len == large.len)',
              '    for b in again { assert(b == u8(65)) }',
              '    println("QI_FLATE_VM_OK")', '}']
    return chr(10).join(lines) + chr(10)


def main():
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    samples = corpus()
    with tempfile.TemporaryDirectory(dir=ROOT / "build", ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        folder = Path(folder)
        for target in ("windows", "linux"):
            exe = folder / ("flate.exe" if target == "windows" else "flate")
            r = subprocess.run([str(compiler), "build", "--target", target,
                                "-o", str(exe), str(Path(__file__).with_name("flate_cli.dp"))],
                               cwd=ROOT,capture_output=True,timeout=60)
            assert r.returncode == 0, (r.stdout,r.stderr)
            if target == host:
                native = exe

        worker = stack.enter_context(BatchClient(native, ROOT))

        def call(mode, data, limit=200000):
            return worker.call([mode, str(limit)], base64.b64encode(data)).splitlines()

        def decode(data, limit, mode="decode"):
            result = call(mode,data,limit)
            if result[0].startswith(b"ERR:"):
                return result[0]
            assert len(result)==2,result
            return int(result[0]),base64.b64decode(result[1],validate=True)

        kinds=set()
        count=0
        for data in samples:
            packed=base64.b64decode(call("compress",data)[0],validate=True)
            assert zlib.decompress(packed,-15)==data
            assert len(packed) <= len(data) + 5*max(1,(len(data)+65534)//65535)
            assert decode(packed,len(data)) == (len(packed),data)
            for level,strategy in [(0,zlib.Z_DEFAULT_STRATEGY),(1,zlib.Z_DEFAULT_STRATEGY),
                                   (6,zlib.Z_FIXED),(9,zlib.Z_DEFAULT_STRATEGY),
                                   (6,zlib.Z_HUFFMAN_ONLY),(6,zlib.Z_RLE)]:
                encoded=raw(data,level,strategy)
                kinds.add((encoded[0]>>1)&3)
                assert decode(encoded,len(data)) == (len(encoded),data), (len(data),level,strategy)
                count+=1
        assert kinds=={0,1,2},kinds
        distances = [1,2,3,4,7,8,9,15,16,17,31,32,33,63,64,65,127,128,129,257,258,32768]
        lengths = [3,4,7,8,9,15,16,17,31,32,33,63,64,65,127,128,129,257,258]
        packed, want = match_fixture(distances, lengths)
        assert decode(packed,len(want)) == (len(packed),want)
        assert decode(packed,len(want)-1).startswith(b"ERR:")
        print(f"PASS LZ77: {len(distances)*len(lengths)} crafted matches; overlap, short/bulk boundary, max distance and output limit")
        # Construct a legal fixed block with the maximum distance (32768).
        # An initial stored block supplies the full history. The last block
        # references its first three bytes.
        def bits(fields):
            value = 0
            count = 0
            for number, width in fields:
                value |= number << count
                count += width
            return value.to_bytes((count+7)//8, "little")

        def reverse(number,width):
            return int(f"{number:0{width}b}"[::-1],2)

        history = random.Random(32768).randbytes(32768)
        fixed_tail = bits([(3,3),(reverse(1,7),7),(reverse(29,5),5),(8191,13),(0,7)])
        stored = bytes([0])+len(history).to_bytes(2,"little")+(65535-len(history)).to_bytes(2,"little")+history
        encoded = stored+fixed_tail
        assert zlib.decompress(encoded,-15)==history+history[:3]
        assert decode(encoded,len(history)+3)==(len(encoded),history+history[:3])

        # Dynamic literal-only tree: EOB and 'A' have one-bit codes, no
        # distance codes. Code-length alphabet {0:1,1:2,18:2}.
        # Emit lengths [0]*65 + [1] + [0]*190 + [1,0].
        fields=[(5,3),(0,5),(0,5),(14,4)]
        order=[16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1]
        for sym in order:
            fields.append(({0:1,1:2,18:2}.get(sym,0),3))
        fields += [(3,2),(54,7),(1,2),(3,2),(127,7),(3,2),(41,7),
                   (1,2),(0,1),(0,1),(1,1)]
        literal_only=bits(fields)
        assert zlib.decompress(literal_only,-15)==b"A"
        assert decode(literal_only,1)==(len(literal_only),b"A")
        # A complete skewed literal tree: EOB is one bit, the longest codes
        # are 15 bits. Exercise both prefix hits and the canonical fallback.
        # Encode all code lengths with a complete 4-bit code-length alphabet.
        lengths = [0] * 258
        lengths[256] = 1
        for i in range(14):
            lengths[65+i] = i+2
        lengths[79] = 15
        codes = {}
        code = 0
        for width in range(1,16):
            for sym, n in enumerate(lengths[:257]):
                if n == width:
                    codes[sym] = (reverse(code,width),width)
                    code += 1
            code <<= 1
        def skewed(final, data):
            fields = [(5 if final else 4,3),(0,5),(0,5),(15,4)]
            for sym in order+[15]:
                fields.append((4 if sym<16 else 0,3))
            fields.extend((reverse(n,4),4) for n in lengths)
            fields.extend(codes[sym] for sym in data)
            fields.append(codes[256])
            return fields
        for i in range(8):
            data = b"ABCDEFGHIJKLMNO" + b"A"*i
            encoded = bits(skewed(True,data))
            assert zlib.decompress(encoded,-15)==data
            assert decode(encoded,len(data))==(len(encoded),data)
            assert decode(encoded+b"trailer",len(data),"prefix")== (len(encoded),data)
            assert decode(encoded+b"trailer",len(data)).startswith(b"ERR:")
            # A short EOB followed by an aligned stored block must preserve
            # prefetched bytes, including the stored LEN/NLEN and payload.
            tail=b"stored"
            mixed=bits(skewed(False,data)+[(1,3)])+len(tail).to_bytes(2,"little")+(65535-len(tail)).to_bytes(2,"little")+tail
            assert zlib.decompress(mixed,-15)==data+tail
            assert decode(mixed,len(data)+len(tail))==(len(mixed),data+tail)
        # Multi-block with dictionary carried over the sync-flush boundary.
        obj=zlib.compressobj(6,zlib.DEFLATED,-15)
        text=b"abc123"*5000
        encoded=obj.compress(text)+obj.flush(zlib.Z_SYNC_FLUSH)+obj.compress(text)+obj.flush()
        assert decode(encoded,len(text)*2)==(len(encoded),text*2)
        assert decode(encoded+b"tail",len(text)*2,"prefix")== (len(encoded),text*2)
        assert decode(encoded+b"tail",len(text)*2)==b"ERR:trailing bytes after DEFLATE stream",decode(encoded+b"tail",len(text)*2)
        assert decode(encoded,len(text)*2-1)==b"ERR:DEFLATE output limit exceeded",decode(encoded,len(text)*2-1)
        assert decode(encoded,-1)==b"ERR:negative DEFLATE output limit",decode(encoded,-1)
        for data in [b"",b"x",b"abc"*40,bytes(range(256)),b"a"*70000]:
            encoded=raw(data)
            for cut in sorted(set([0,1,len(encoded)//2,len(encoded)-1])):
                if cut<len(encoded):
                    assert decode(encoded[:cut],len(data)).startswith(b"ERR:"),(data[:10],cut)
        # Reserved BTYPE; incorrect LEN/NLEN; fixed length before any output;
        # truncated dynamic header and oversubscribed code-length alphabet.
        malformed=[bytes.fromhex(x) for x in ["07","010100000041","030200","05","05009200"]]
        rng=random.Random(190)
        for _ in range(100):
            malformed.append(rng.randbytes(rng.randrange(0,30)))
        for data in malformed:
            ref=zlib.decompressobj(-15)
            try:
                out=ref.decompress(data,4097)
            except zlib.error:
                out=None
            if out is None or not ref.eof or len(out)>4096:
                assert decode(data,4096).startswith(b"ERR:"),data.hex()
            elif not ref.unused_data:
                assert decode(data,4096)==(len(data),out),data.hex()
        print(f"PASS flate: {count} zlib streams (all block types), {len(samples)} Qi streams independently decoded, multi-block/prefix, limits and {len(malformed)} malformed/random inputs")
        for name,data in [("repetitive",b"abc"*100000),("random",random.Random(1).randbytes(300000)),("source", (ROOT/"src/dopant.dp").read_bytes())]:
            packed=base64.b64decode(call("compress",data)[0],validate=True)
            assert zlib.decompress(packed,-15)==data
            print(f"  {name}: {len(data)} -> {len(packed)} bytes; zlib level 6: {len(raw(data))}")


if __name__ == "__main__":
    main()
