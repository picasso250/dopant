"""Validate PE32+ ASLR metadata and real Windows loader relocation."""
from pathlib import Path
import os
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
QI = Path(os.environ.get("DOPANT_TEST_COMPILER", ROOT/"build"/("dopant.exe" if os.name=="nt" else "dopant")))

def inspect(path):
    b = path.read_bytes()
    u16 = lambda n: struct.unpack_from("<H", b, n)[0]
    u32 = lambda n: struct.unpack_from("<I", b, n)[0]
    u64 = lambda n: struct.unpack_from("<Q", b, n)[0]
    pe = u32(0x3c)
    assert b[pe:pe+4] == b"PE\0\0"
    opt = pe+24
    assert u16(opt) == 0x20b
    assert u16(pe+22) & 1 == 0  # RELOCS_STRIPPED clear
    subsystem = u16(opt+68)
    assert u16(opt+70) & 0x160 == 0x160
    base = u64(opt+24)
    rva, size = struct.unpack_from("<II", b, opt+112+5*8)
    sections = {}
    for i in range(u16(pe+6)):
        off = opt+u16(pe+20)+40*i
        name = b[off:off+8].rstrip(b"\0")
        vs, va, rs, raw = struct.unpack_from("<IIII", b, off+8)
        sections[name] = (vs,va,rs,raw,u32(off+36))
    vs,va,rs,raw,flags = sections[b".reloc"]
    assert (rva,size) == (va,vs) and rs >= size > 0
    assert flags == 0x42000040
    assert u32(opt+56) >= rva+size
    assert raw+rs <= len(b)
    sites = []
    pages = []
    p=raw
    while p<raw+size:
        page, block=struct.unpack_from("<II",b,p)
        assert page%4096==0 and block>=8 and block%4==0 and p+block<=raw+size
        assert not pages or page>pages[-1]
        pages.append(page)
        for i in range(p+8,p+block,2):
            entry=u16(i)
            kind, offset=entry>>12,entry&4095
            if kind==0:
                assert entry==0
                continue
            assert kind==10
            site=page+offset
            assert not sites or site>sites[-1]
            sites.append(site)
            for name,(sv,sa,sr,so,_) in sections.items():
                if sa<=site and site+8<=sa+sv:
                    assert name in (b".text",b".data")
                    ptr=u64(so+site-sa)
                    assert base<=ptr<base+u32(opt+56)
                    break
            else:
                raise AssertionError(f"unmapped relocation {site:x}")
        p+=block
    assert p==raw+size
    # Our assembly fixture has absolute pointers in both text and data.
    assert any(sections[b".text"][1]<=s<sections[b".text"][1]+sections[b".text"][0] for s in sites)
    assert any(sections[b".data"][1]<=s<sections[b".data"][1]+sections[b".data"][0] for s in sites)
    assert len(pages)>=3, pages
    return base,len(sites),len(pages),size,subsystem

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as td:
        exe=Path(td)/"aslr.exe"
        cmd=[str(QI),"build","--target","windows","-o",str(exe),str(HERE/"main.dp")]
        subprocess.run(cmd,cwd=ROOT,check=True,timeout=60)
        preferred, count, pages, size, subsystem=inspect(exe)
        assert subsystem == 3, f"expected console subsystem 3, got {subsystem}"
        original=exe.read_bytes()
        subprocess.run(cmd,cwd=ROOT,check=True,timeout=60)
        assert exe.read_bytes()==original

        gui_exe=Path(td)/"aslr_gui.exe"
        subprocess.run([str(QI),"build","--target","windows","--subsystem","gui","-o",str(gui_exe),str(HERE/"main.dp")],cwd=ROOT,check=True,timeout=60)
        _, _, _, _, gui_sub = inspect(gui_exe)
        assert gui_sub == 2, f"expected GUI subsystem 2, got {gui_sub}"

        bad = subprocess.run([str(QI),"build","--target","linux","--subsystem","gui","-o",str(Path(td)/"bad"),str(HERE/"main.dp")],cwd=ROOT,capture_output=True,text=True,timeout=60)
        assert bad.returncode != 0, "expected --subsystem gui on linux target to fail"

        print(f"PASS PE ASLR + subsystem: {count} DIR64 relocations in {pages} blocks, {size} bytes; console=3, gui=2; deterministic")
        if os.name=="nt":
            p=subprocess.run([str(exe)],capture_output=True,check=True,timeout=10)
            actual=int(p.stdout.strip())
            assert actual!=preferred,(hex(actual),hex(preferred))
            print(f"PASS Windows loader: preferred {preferred:#x}, actual {actual:#x}; text/data/function pointers verified")
        else:
            print("SKIP Windows native execution on non-Windows host")

if __name__=="__main__":
    main()
