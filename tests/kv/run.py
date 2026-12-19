from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MAGIC = b"QIKV0001"


def record(key, value=b"", op=1):
    body = key + value
    h = struct.pack("<4sIIII", b"QKR1", op, len(key), len(value), zlib.crc32(body))
    return h + struct.pack("<I", zlib.crc32(h)) + body


def decode(data):
    assert data.startswith(MAGIC)
    pos = 8
    model = {}
    count = 0
    while pos < len(data):
        h = data[pos:pos+24]
        magic, op, kn, vn, bc, hc = struct.unpack("<4sIIIII", h)
        assert magic == b"QKR1" and zlib.crc32(h[:20]) == hc
        body = data[pos+24:pos+24+kn+vn]
        assert len(body) == kn+vn and zlib.crc32(body) == bc
        assert kn <= 65536 and vn <= 16777216 and op in (1, 2)
        if op == 1:
            model[body[:kn]] = body[kn:]
        else:
            assert vn == 0
            model.pop(body[:kn], None)
        pos += 24+kn+vn
        count += 1
    assert pos == len(data)
    return model, count


def main():
    compiler = compiler_path()
    host = "windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        for src in ("features", "cli"):
            for target in ("windows", "linux"):
                exe = folder/(src+(".exe" if target == "windows" else "-elf"))
                r = subprocess.run([str(compiler),"build","--target",target,"-o",str(exe),str(HERE/(src+".dp"))],
                                   cwd=ROOT,capture_output=True,timeout=60)
                assert r.returncode == 0,(r.stdout,r.stderr)
                if src == "features" and target == host:
                    r = subprocess.run([str(exe)],cwd=ROOT,capture_output=True,timeout=60)
                    assert r.returncode == 0 and r.stdout.strip() == b"QI_KV_OK",(r.stdout,r.stderr)
        cli = folder/("cli.exe" if host == "windows" else "cli-elf")
        db = folder/"db"
        def call(action,*args,ok=True):
            r = subprocess.run([str(cli),action,str(db),*args],cwd=folder,capture_output=True,timeout=20)
            assert r.returncode == (0 if ok else 2),(action,args,r.returncode,r.stdout,r.stderr)
            return r.stdout.rstrip(b"\r\n")
        def get(key):
            out = call("get",key)
            if out == b"NONE": return None
            lines = out.splitlines()
            assert lines[0] == b"VALUE",out
            return bytes(map(int,lines[1].split(b","))) if len(lines)>1 and lines[1] else b""
        # Python -> Qi recovery, then Qi -> Python format.
        base = MAGIC + record(b"a",b"old") + record(b"z",b"") + record(b"gone",b"yes") + record(b"gone",op=2)
        last = record(b"a",bytes(range(64)))
        for cut in range(len(last)):
            db.write_bytes(base+last[:cut])
            assert call("open")==b"OK" and db.read_bytes()==base,cut
            assert get("a")==b"old" and get("z")==b"" and get("gone") is None
            assert call("put","new","ok")==b"OK"
            assert decode(db.read_bytes())[0][b"new"]==b"ok"
        for cut in range(8):
            db.write_bytes(MAGIC[:cut])
            assert call("open")==b"OK" and db.read_bytes()==MAGIC
        db.write_bytes(base+last)
        assert get("a")==bytes(range(64))
        # Every byte in a complete record: single-bit damage must not truncate.
        for at in range(len(last)):
            damaged=bytearray(base+last)
            damaged[len(base)+at] ^= 1
            db.write_bytes(damaged)
            assert b"corrupt KV record" in call("open",ok=False)
            assert db.read_bytes()==damaged
        for data in (b"foreign",b"NOT-QIKV",MAGIC+b"junk",MAGIC+record(b"x",b"x",op=2),
                     MAGIC+record(b"x",b"",op=99),MAGIC+record(b"x"*65537)):
            db.write_bytes(data)
            assert call("open",ok=False).startswith(b"ERROR:")
            assert db.read_bytes()==data
        # Real restart on every operation; model independent of Qi.
        db.unlink()
        model={}
        rng=random.Random(98721)
        keys=["","k","alpha","beta","gamma","delta","epsilon","z"]
        for i in range(240):
            key=rng.choice(keys)
            op=rng.randrange(6)
            if op<3:
                val=rng.choice(["","v"+str(i),"text "+str(i)])
                assert call("put",key,val)==b"OK"
                model[key.encode()]=val.encode()
            elif op==3:
                assert call("del",key)==(b"TRUE" if key.encode() in model else b"FALSE")
                model.pop(key.encode(),None)
            elif op==4:
                assert get(key)==model.get(key.encode())
            else:
                assert call("compact")==b"OK"
                assert decode(db.read_bytes())[1]==len(model)
            assert decode(db.read_bytes())[0]==model,i
        for key in keys: assert get(key)==model.get(key.encode())
        before=db.read_bytes()
        side=Path(str(db)+".dopant-kv-compact")
        side.write_bytes(b"foreign")
        assert b"already exists" in call("compact",ok=False)
        assert side.read_bytes()==b"foreign" and db.read_bytes()==before
        side.unlink()
        assert call("compact")==b"OK"
        assert decode(db.read_bytes())==(model,len(model))
    print(f"PASS KV: {len(last)} incomplete cuts + 8 file headers, {len(last)} single-bit corruptions, malformed records, 240 restart/model operations, Python CRC/format, native PE/ELF and compaction collision")


if __name__=="__main__":
    main()
