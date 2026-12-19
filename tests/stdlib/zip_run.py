# Independent Python zipfile interoperability; also generates Linux fixtures.
from pathlib import Path
import base64
import io
import random
import struct
import subprocess
from contextlib import ExitStack
from batch_client import BatchClient
import sys
import tempfile
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]
B64 = lambda b: base64.b64encode(b).decode("ascii")


class Unseekable(io.BytesIO):
    def seekable(self):
        return False
    def seek(self, *args):
        raise OSError("nonseekable")


def python_zip(entries, method=zipfile.ZIP_DEFLATED, streaming=False, comment=b"", extras=False):
    buf = Unseekable() if streaming else io.BytesIO()
    with zipfile.ZipFile(buf,"w",compression=method,allowZip64=False) as z:
        z.comment = comment
        for name,data in entries:
            info = zipfile.ZipInfo(name)
            info.compress_type = method
            if extras:
                info.extra = struct.pack("<HH3s",0xCAFE,3,b"xyz")
                info.comment = b"entry comment"
            if name.endswith("/"):
                info.external_attr = (0o40755 << 16) | 16
            z.writestr(info,data)
    return buf.getvalue()


def guest_program():
    entries = [("empty",b""),("dir/",b""),("dir/世界.txt",b"abc"*300),("data.bin",bytes(range(256)))]
    lines = ['import "std/archive/zip"', 'import "std/encoding/base64"',
             'fun verify(encoded: str): void {',
             '    let data = base64.decode(encoded) ?? panic("fixture")',
             '    let entries = zip.unpack(view(data),2000,4) ?? panic("decode")',
             '    assert(entries.len == 4)',
             '    assert(entries[0].name == "empty" && entries[0].data.len == 0)',
             '    assert(entries[1].name == "dir/" && entries[1].data.len == 0)',
             '    assert(entries[2].name == "dir/世界.txt" && entries[2].data.len == 900)',
             '    for i in 0..900 { assert(entries[2].data[i] == "abc"[i%3]) }',
             '    assert(entries[3].name == "data.bin" && entries[3].data.len == 256)',
             '    for i in 0..256 { assert(entries[3].data[i] == u8(i)) }',
             '    let packed = zip.pack(view(entries)) ?? panic("pack")',
             '    let back = zip.unpack(view(packed),2000,4) ?? panic("roundtrip")',
             '    assert(back.len == entries.len)',
             '    for i in 0..entries.len {',
             '        assert(back[i].name == entries[i].name)',
             '        assert(base64.encode(view(back[i].data)) == base64.encode(view(entries[i].data)))',
             '    }',
             '    match zip.unpack(view(packed),1155,4) {',
             '        ok(_) => panic("ignored output limit")',
             '        err(e) => assert(e.as(zip.Error) == some(zip.Error.LimitExceeded))',
             '    }',
             '    match zip.unpack(view(packed),2000,3) {',
             '        ok(_) => panic("ignored entry limit")',
             '        err(e) => assert(e.as(zip.Error) == some(zip.Error.LimitExceeded))',
             '    }',
             '}', 'fun main(): void {']
    for method in (0,8):
        for streaming in (False,True):
            z=python_zip(entries,method,streaming,b"comment",True)
            lines.append(f'    verify("{B64(z)}")')
    lines += ['    let empty = zip.pack(view(list[zip.Entry]{})) ?? panic("empty")',
              '    assert((zip.unpack(view(empty),0,0) ?? panic("empty")).len == 0)',
              '    println("QI_ZIP_VM_OK")','}']
    return chr(10).join(lines)+chr(10)


def main():
    compiler=compiler_path()
    host="windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build",ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        folder=Path(folder)
        for target in ("windows","linux"):
            exe=folder/("zip.exe" if target=="windows" else "zip")
            r=subprocess.run([str(compiler),"build","--target",target,"-o",str(exe),str(Path(__file__).with_name("zip_cli.dp"))],cwd=ROOT,capture_output=True,timeout=60)
            assert r.returncode==0,(r.stdout,r.stderr)
            if target==host:native=exe
        worker = stack.enter_context(BatchClient(native, ROOT))

        def call(args,data):
            return worker.call(args, data).splitlines()
        def pack(entries):
            rows=[str(len(entries))]
            for name,data in entries:
                if isinstance(name,str):name=name.encode()
                rows.extend((B64(name),B64(data)))
            r=call(["pack"],(chr(10).join(rows)+chr(10)).encode())
            if r[0].startswith(b"ERR:"):return r[0]
            assert r[0].startswith(b"OK:"),r
            return base64.b64decode(r[0][3:],validate=True)
        def unpack(data,limit=1000000,count=100):
            r=call(["unpack",str(limit),str(count)],base64.b64encode(data))
            if r[0].startswith(b"ERR:"):return r[0]
            assert r[0].startswith(b"OK:"),r
            n=int(r[0][3:])
            assert len(r)==1+2*n,r
            return [(base64.b64decode(r[i*2+1]).decode(),base64.b64decode(r[i*2+2])) for i in range(n)]
        rng=random.Random(1951)
        corpora=[[],[("empty",b"")],[("a",b"x")],
                 [("dir/",b""),("dir/世界😀.txt",b"abc"*30000),("blob.bin",rng.randbytes(70000)),("empty",b"")],
                 [(f"n/{i}.bin",rng.randbytes(i*19)) for i in range(20)]]
        for i in range(15):
            corpora.append([(f"data-{i}-{j}",bytes(rng.randrange(rng.choice([2,16,256])) for _ in range(rng.randrange(1500)))) for j in range(rng.randrange(1,6))])
        cases=0
        for entries in corpora:
            total=sum(len(d) for _,d in entries)
            packed=pack(entries)
            assert not packed.startswith(b"ERR:"),packed
            assert packed==pack(entries)
            with zipfile.ZipFile(io.BytesIO(packed)) as z:
                assert z.testzip() is None
                assert [(i.filename,z.read(i)) for i in z.infolist()]==entries
                assert set(i.compress_type for i in z.infolist())<={0,8}
            assert unpack(packed,total,len(entries))==entries
            for method in (0,8):
                for streaming in (False,True):
                    z=python_zip(entries,method,streaming,b"archive comment PK"+bytes([5,6]),True)
                    assert unpack(z,total,len(entries))==entries,(method,streaming,entries[:1])
                    cases+=1
        # Force a compressed and a stored entry in the same writer result.
        with zipfile.ZipFile(io.BytesIO(pack([("a",b"a"*10000),("b",rng.randbytes(10000))]))) as z:
            assert [i.compress_type for i in z.infolist()]==[8,0]
        # Signed and unsigned 32-bit data descriptors.
        good=python_zip([("x",b"abc"*100)],8,True)
        cd=good.index(b"PK"+bytes([1,2]))
        dd=good.index(b"PK"+bytes([7,8]))
        unsigned=bytearray(good[:dd]+good[dd+4:])
        struct.pack_into("<I",unsigned,len(unsigned)-6,cd-4)
        assert unpack(unsigned)==[("x",b"abc"*100)]
        with zipfile.ZipFile(io.BytesIO(unsigned)) as z:assert z.read("x")==b"abc"*100
        # Reverse central directory order while preserving the physical layout.
        pair=python_zip([("a",b"one"),("b",b"two")],0)
        end=len(pair)-22
        cd=struct.unpack_from("<I",pair,end+16)[0]
        size=46+struct.unpack_from("<H",pair,cd+28)[0]
        reverse=pair[:cd]+pair[cd+size:end]+pair[cd:cd+size]+pair[end:]
        assert unpack(reverse)==[("b",b"two"),("a",b"one")]
        # Malformed records, archive/comment bounds, CRC and size mismatches,
        # unsupported flags/methods/ZIP64, duplicate names and path traversal.
        stored=python_zip([("abc",b"hello")],0)
        end=len(stored)-22
        cd=struct.unpack_from("<I",stored,end+16)[0]
        bad=[]
        def changed(pos,fmt,value):
            z=bytearray(stored);struct.pack_into(fmt,z,pos,value);return z
        for pos,fmt,val in [(0,"<I",0),(cd,"<I",0),(end,"<I",0),
                            (cd+8,"<H",1),(cd+10,"<H",99),(cd+42,"<I",1),
                            (cd+28,"<H",65535),(cd+30,"<H",65535),(cd+32,"<H",65535),
                            (end+4,"<H",1),(end+10,"<H",65535),(end+16,"<I",0xffffffff),
                            (cd+20,"<I",0xffffffff),(cd+24,"<I",0xffffffff),
                            (26,"<H",65535),(14,"<I",0),(33,"<B",0),
                            (cd+38,"<I",0xa0000000)]:
            z=changed(pos,fmt,val)
            if pos==cd+38: z[cd+5]=3
            bad.append(z)
        crc_bad=changed(14,"<I",0)
        struct.pack_into("<I",crc_bad,cd+16,0)
        assert unpack(crc_bad)==b"ERR:ZIP entry CRC mismatch",unpack(crc_bad)
        # Invalid UTF-8 with the UTF-8 flag, including overlong, surrogate,
        # out-of-range codepoint and truncated multibyte sequence.
        for raw in (b"\xc0\xaf",b"\xed\xa0\x80",b"\xf4\x90\x80\x80",b"\xe2\x82",b"\xff"):
            z=bytearray(python_zip([("x"*len(raw),b"x")],0))
            directory=struct.unpack_from("<I",z,len(z)-6)[0]
            z[30:30+len(raw)]=raw
            z[directory+46:directory+46+len(raw)]=raw
            struct.pack_into("<H",z,6,2048)
            struct.pack_into("<H",z,directory+8,2048)
            assert unpack(z)==b"ERR:invalid ZIP entry name"
        # Local and central ZIP64 fields, even without sentinel sizes.
        z=bytearray(python_zip([("x",b"x")],0,extras=True))
        directory=struct.unpack_from("<I",z,len(z)-6)[0]
        struct.pack_into("<H",z,31,1)
        bad.append(z)
        z=bytearray(python_zip([("x",b"x")],0,extras=True))
        directory=struct.unpack_from("<I",z,len(z)-6)[0]
        struct.pack_into("<H",z,directory+47,1)
        bad.append(z)
        z=bytearray(good)
        z[dd+4]^=1
        bad.append(z)
        z=bytearray(pair)
        second=struct.unpack_from("<I",pair,len(pair)-6)[0]+size
        struct.pack_into("<I",z,second+42,0)
        bad.append(z)
        assert unpack(python_zip([("x",b"x")],0,comment=b"z"*65535))==[("x",b"x")]
        bad += [stored[:i] for i in range(len(stored))]
        bad += [stored+b"x",b"",b"PK"+bytes([5,6])+bytes(17)]
        for z in bad:
            result=unpack(z)
            assert isinstance(result,bytes) and result.startswith(b"ERR:"),(z,result)
        for name in ["","../a","/a","a/../b","a/./b","a//b","C:/foo","a\\b","a"+chr(0)+"b",".","..","a/"+chr(1)]:
            assert pack([(name,b"x")]).startswith(b"ERR:"),name
            if name:
                # zipfile normalizes backslashes on Windows and truncates
                # NULs; substitute raw bytes into both headers instead.
                raw=name.encode()
                fixture=bytearray(python_zip([("x"*len(raw),b"x")],0))
                directory=struct.unpack_from("<I",fixture,len(fixture)-6)[0]
                fixture[30:30+len(raw)]=raw
                fixture[directory+46:directory+46+len(raw)]=raw
                result=unpack(fixture)
                assert isinstance(result,bytes) and result.startswith(b"ERR:"),(name,result)
        assert pack([(b"bad"+bytes([0xff]),b"x")]).startswith(b"ERR:")
        assert pack([("dir/",b"x")]).startswith(b"ERR:")
        assert pack([("dup",b"a"),("dup",b"b")]).startswith(b"ERR:")
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",UserWarning)
            dup=python_zip([("dup",b"a"),("dup",b"b")],0)
        assert unpack(dup).startswith(b"ERR:")
        assert unpack(stored,4,1).startswith(b"ERR:")
        assert unpack(stored,5,0).startswith(b"ERR:")
        assert unpack(stored,-1,1).startswith(b"ERR:")
        assert unpack(stored,5,-1).startswith(b"ERR:")
        for i in range(100):
            z=rng.randbytes(rng.randrange(100))
            assert unpack(z).startswith(b"ERR:")
        print(f"PASS ZIP: {cases} Python archives (stored/deflate, descriptors, extras, comments), {len(corpora)} deterministic Qi archives independently verified, {len(bad)} malformed/truncated and 100 random inputs, names and limits")


if __name__=="__main__":
    main()
