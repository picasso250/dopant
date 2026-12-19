# Python tarfile/gzip interoperability and malformed tar fixtures.
from pathlib import Path
import base64
import gzip
import io
import random
import subprocess
from contextlib import ExitStack
from batch_client import BatchClient
import sys
import tempfile
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]
B64 = lambda b: base64.b64encode(b).decode("ascii")


def python_tar(entries, fmt=tarfile.USTAR_FORMAT, gz=False):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=fmt) as t:
        for name, data in entries:
            info = tarfile.TarInfo(name.rstrip("/") if name.endswith("/") else name)
            info.mtime = 123
            if name.endswith("/"):
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
            else:
                info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    raw = buf.getvalue()
    return gzip.compress(raw, mtime=0) if gz else raw


def guest_program():
    entries = [("empty",b""),("dir/",b""),("dir/世界.txt",b"abc"*300),
               ("p"*155+"/"+ "n"*100,bytes(range(256)))]
    lines = ['import "std/archive/tar"', 'import "std/compress/gzip"', 'import "std/encoding/base64"',
             'fun main(): void {']
    packed = python_tar(entries, gz=True)
    lines += [f'    let packed = base64.decode("{B64(packed)}") ?? panic("fixture")',
              '    let raw = gzip.decompress(view(packed), 20000) ?? panic("gzip")',
              '    let entries = tar.unpack(view(raw),1156,4) ?? panic("tar")',
              '    assert(entries.len == 4)',
              '    assert(entries[0].name == "empty" && entries[0].data.len == 0)',
              '    assert(entries[1].name == "dir/" && entries[1].data.len == 0)',
              '    assert(entries[2].name == "dir/世界.txt" && entries[2].data.len == 900)',
              f'    assert(entries[3].name == "{entries[3][0]}" && entries[3].data.len == 256)',
              '    for i in 0..900 { assert(entries[2].data[i] == "abc"[i%3]) }',
              '    for i in 0..256 { assert(entries[3].data[i] == u8(i)) }',
              '    let encoded = tar.pack(view(entries)) ?? panic("pack")',
              '    let tgz = gzip.compress(view(encoded))',
              '    let decoded = gzip.decompress(view(tgz),20000) ?? panic("gunzip")',
              '    let back = tar.unpack(view(decoded),1156,4) ?? panic("unpack")',
              '    assert(back.len == entries.len)',
              '    for i in 0..entries.len {',
              '        assert(back[i].name == entries[i].name)',
              '        assert(base64.encode(view(back[i].data)) == base64.encode(view(entries[i].data)))',
              '    }',
              '    match tar.unpack(view(encoded),1155,4) {',
              '        ok(_) => panic("output limit")',
              '        err(e) => assert(e.as(tar.Error) == some(tar.Error.LimitExceeded))',
              '    }',
              '    match tar.unpack(view(encoded),1156,3) {',
              '        ok(_) => panic("entry limit")',
              '        err(e) => assert(e.as(tar.Error) == some(tar.Error.LimitExceeded))',
              '    }',
              '    let empty = tar.pack(view(list[tar.Entry]{})) ?? panic("empty")',
              '    assert(empty.len == 1024)',
              '    assert((tar.unpack(view(empty),0,0) ?? panic("empty")).len == 0)',
              '    println("QI_TAR_VM_OK")','}']
    return chr(10).join(lines)+chr(10)


def main():
    compiler=compiler_path()
    host="windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build",ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        folder=Path(folder)
        for target in ("windows","linux"):
            exe=folder/("tar.exe" if target=="windows" else "tar")
            r=subprocess.run([str(compiler),"build","--target",target,"-o",str(exe),str(Path(__file__).with_name("tar_cli.dp"))],cwd=ROOT,capture_output=True,timeout=60)
            assert r.returncode==0,(r.stdout,r.stderr)
            if target==host:native=exe
        worker = stack.enter_context(BatchClient(native, ROOT))

        def call(args,data):
            return worker.call(args, data).splitlines()
        def pack(entries, mode="pack"):
            rows=[str(len(entries))]
            for name,data in entries:
                if isinstance(name,str): name=name.encode()
                rows.extend((B64(name),B64(data)))
            r=call([mode],(chr(10).join(rows)+chr(10)).encode())
            if r[0].startswith(b"ERR:"):return r[0]
            return base64.b64decode(r[0][3:],validate=True)
        def unpack(data,limit=1000000,count=100):
            r=call(["unpack",str(limit),str(count)],base64.b64encode(data))
            if r[0].startswith(b"ERR:"):return r[0]
            n=int(r[0][3:])
            assert len(r)==1+2*n,r
            return [(base64.b64decode(r[i*2+1]).decode(),base64.b64decode(r[i*2+2])) for i in range(n)]
        def rejected(data,limit=1000000,count=100):
            result=unpack(data,limit,count)
            assert isinstance(result,bytes) and result.startswith(b"ERR:"),result
            return result
        rng=random.Random(512)
        corpora=[[],[("empty",b"")],[("dir/",b""),("dir/世界😀.txt",b"abc"*1000)],
                 [("n/"+str(n),rng.randbytes(n)) for n in (1,511,512,513,1023,1024,1025,70000)],
                 [("p"*155+"/"+"n"*100,b"x"),("p"*100+"/"+"界"*30,b"y"),("x"*100,b"")]]
        for i in range(16):
            corpora.append([(f"n/{i}/{j}",rng.randbytes(rng.randrange(2000))) for j in range(rng.randrange(1,6))])
        cases=0
        for entries in corpora:
            total=sum(len(d) for _,d in entries)
            raw=pack(entries)
            assert not raw.startswith(b"ERR:"),raw
            assert raw==pack(entries)
            with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as t:
                assert [(m.name+"/" if m.isdir() else m.name,b"" if m.isdir() else t.extractfile(m).read()) for m in t]==entries
            tgz=pack(entries,"pack-gzip")
            assert gzip.decompress(tgz)==raw
            with tarfile.open(fileobj=io.BytesIO(tgz),mode="r:gz") as t:
                assert [(m.name+"/" if m.isdir() else m.name,b"" if m.isdir() else t.extractfile(m).read()) for m in t]==entries
            assert unpack(raw,total,len(entries))==entries
            assert unpack(python_tar(entries),total,len(entries))==entries
            cases+=1
            if all(len(n.encode())<=100 for n,_ in entries):
                assert unpack(python_tar(entries,tarfile.GNU_FORMAT),total,len(entries))==entries
                cases+=1
        # Byte-level header changes with independent recomputed checksum.
        good=pack([("abc",b"hello")])
        def edit(pos,value):
            b=bytearray(good)
            b[pos:pos+len(value)]=value
            b[148:156]=b" "*8
            b[148:156]=f"{sum(b[:512]):06o}".encode()+bytes([0,32])
            return bytes(b)
        assert rejected(good[:1]+b"x"+good[2:])==b"ERR:TAR header checksum mismatch"
        for pos,val in [(156,b"1"),(156,b"2"),(156,b"3"),(156,b"6"),(156,b"x"),(156,b"L"),(257,b"wrong"),
                        (157,b"link"),(124,b"99999999999"+bytes(1)),(124,bytes([128])+bytes(11)),
                        (124,b"77777777777"+bytes(1)),(124,b"00000000000"+bytes(1)),
                        (0,b"../"),(0,b"/ab"),(0,b"a"+bytes([0])+b"b"),(0,b"\xFFbc")]:
            rejected(edit(pos,val))
        for name in ("","../a","/a","a/../b","a/./b","a//b","C:/foo","a\\b","a"+chr(0)+"b",".","..","a/"+chr(1),"a"*101):
            assert pack([(name,b"x")]).startswith(b"ERR:"),name
        assert pack([(b"bad"+bytes([255]),b"x")]).startswith(b"ERR:")
        assert pack([("dir/",b"x")]).startswith(b"ERR:")
        assert pack([("dup",b"a"),("dup",b"b")]).startswith(b"ERR:")
        rejected(python_tar([("dup",b"a"),("dup",b"b")]))
        rejected(python_tar([("a"*200,b"x")],tarfile.PAX_FORMAT))
        for n in (0,1,511,512,513,1023,1024,1536,len(good)-1):
            rejected(good[:n])
        rejected(good+b"x")
        rejected(good+bytes(511)+b"x")
        rejected(good[:517]+b"x"+good[518:])
        assert rejected(good,4,1)==b"ERR:TAR entry or output limit exceeded"
        assert rejected(good,5,0)==b"ERR:TAR entry or output limit exceeded"
        assert rejected(good,-1,1)==b"ERR:negative TAR limit"
        for _ in range(100):
            rejected(rng.randbytes(rng.choice([512,1024,1536])))
        guest=folder/"guest.dp"
        guest.write_text(guest_program(),encoding="utf8")
        exe=folder/("guest.exe" if host=="windows" else "guest")
        r=subprocess.run([str(compiler),"build","-o",str(exe),str(guest)],cwd=ROOT,capture_output=True,timeout=60)
        assert r.returncode==0,(r.stdout,r.stderr)
        r=subprocess.run([str(exe)],capture_output=True,timeout=30)
        assert r.returncode==0 and r.stdout.strip()==b"QI_TAR_VM_OK",(r.stdout,r.stderr)
        print(f"PASS TAR: {cases} Python USTAR/GNU archives, {len(corpora)} deterministic Qi archives, long names, padding, malformed headers, 100 random inputs, and tar.gz roundtrip")


if __name__=="__main__":
    main()
