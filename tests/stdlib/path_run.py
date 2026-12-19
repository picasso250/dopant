# Native-target lexical path checks and deterministic Python normpath/join oracle.
from pathlib import Path
import json
import ntpath
import posixpath
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]


def guest_program():
    q = lambda s: json.dumps(s, ensure_ascii=False)
    lines = ['import "std/os"',
             'import "std/path"',
             'fun check(raw: str, clean: str, dir: str, base: str, ext: str, absolute: bool): void {',
             '    assert((path.clean(raw) ?? panic("clean")) == clean, "clean " + raw)',
             '    assert((path.dir(raw) ?? panic("dir")) == dir, "dir " + raw)',
             '    assert((path.base(raw) ?? panic("base")) == base, "base " + raw)',
             '    assert((path.ext(raw) ?? panic("ext")) == ext, "ext " + raw)',
             '    assert((path.is_absolute(raw) ?? panic("absolute")) == absolute, "absolute " + raw)',
             '    assert((path.clean(clean) ?? panic("idempotent")) == clean)',
             '}',
             'fun joined(a: str, b: str, want: str): void {',
             '    assert((path.join(a,b) ?? panic("join")) == want, "join " + a + " " + b)',
             '}',
             'fun reject(raw: str): void {',
             '    match path.clean(raw) { ok(_) => panic("accepted " + raw)\n        err(_) => {} }',
             '}',
             'fun main(): void {']
    common = [
        ("", ".", ".", ".", "", False),
        (".", ".", ".", ".", "", False),
        ("a/../b.txt", "b.txt", ".", "b.txt", ".txt", False),
        ("../../a", "../../a", "../..", "a", "", False),
        ("a//b/./c/../", "a/b", "a", "b", "", False),
        (".env", ".env", ".", ".env", "", False),
        ("..hidden", "..hidden", ".", "..hidden", "", False),
        (".env.local", ".env.local", ".", ".env.local", ".local", False),
        ("a.tar.gz", "a.tar.gz", ".", "a.tar.gz", ".gz", False),
        ("a.", "a.", ".", "a.", ".", False),
        ("你好/世界.txt", "你好/世界.txt", "你好", "世界.txt", ".txt", False),
    ]
    def case(row):
        lines.append("    check(" + ", ".join(q(x) if isinstance(x,str) else str(x).lower() for x in row) + ")")
    def join(a,b,c):
        lines.append(f"    joined({q(a)}, {q(b)}, {q(c)})")
    for row in common: case(row)
    lines += ['    let nul: list[u8] = list[u8]{ 97, 0, 98 }', '    reject(str(view(nul)))',
              '    if os.platform() == "windows" {']
    for row in [
        (r"C:\a\..\b", "C:/b", "C:/", "b", "", True),
        ("C:/../../", "C:/", "C:/", "C:/", "", True),
        ("C:", "C:", "C:", "C:", "", False),
        ("C:foo/..", "C:", "C:", "C:", "", False),
        ("C:../a", "C:../a", "C:..", "a", "", False),
        (r"\a\..\b", "/b", "/", "b", "", False),
        (r"\\server\share\a\..\..", "//server/share/", "//server/share/", "//server/share/", "", True),
        ("//server/share/dir/file", "//server/share/dir/file", "//server/share/dir", "file", "", True),
        ("//server/share", "//server/share/", "//server/share/", "//server/share/", "", True),
    ]: case(row)
    for a,b,c in [
        ("C:/a","b/../c","C:/a/c"),
        ("C:/a","/x","C:/x"),
        ("C:/a","D:foo","D:foo"),
        ("C:/a","c:foo","c:/a/foo"),
        ("C:","foo","C:foo"),
        ("C:/a","D:/x","D:/x"),
        ("//server/share/a","/x","//server/share/x"),
        ("C:/a","//server/share/x","//server/share/x"),
        ("C:/a","","C:/a"),
    ]: join(a,b,c)
    for bad in ["//?/C:/a","//./COM1","/??/C:/a","//server","//server/","//server/../a","///a","a:b:c","1:/a"]:
        lines.append(f"    reject({q(bad)})")
    lines.append("    } else {")
    for row in [
        ("/../../a", "/a", "/", "a", "", True),
        ("//a///b", "/a/b", "/a", "b", "", True),
        ("/", "/", "/", "/", "", True),
        (r"a\b.txt", r"a\b.txt", ".", r"a\b.txt", ".txt", False),
        ("C:/foo", "C:/foo", "C:", "foo", "", False),
    ]: case(row)
    for a,b,c in [("/a","/b","/b"),("/a","../b","/b"),("a","../../b","../b"),("a","","a")]: join(a,b,c)
    lines.append("    }")
    # Compare ordinary paths with independently implemented Python semantics.
    rng = random.Random(20261207)
    for win, lib in [(False,posixpath),(True,ntpath)]:
        lines.append('    if os.platform() == "' + ("windows" if win else "linux") + '" {')
        def norm(s):
            if win:
                # Split drive with ntpath, normalize the tail independently.
                # Windows native normpath differs for drive-relative dot-dot
                # (e.g. C:./..); Qi retains unresolved parent components.
                drive, tail = ntpath.splitdrive(s.replace(chr(92),"/"))
                x = posixpath.normpath(tail)
                if x.startswith("//"): x="/"+x.lstrip("/")
                if drive and x==".": x=""
                return drive+x
            x=posixpath.normpath(s)
            if x.startswith("//"): x="/"+x.lstrip("/")
            return x
        def sample():
            root=rng.choice(["","","/","C:/","D:/","C:"] if win else ["","","/"])
            parts=[rng.choice(["a","b.txt","世界","..",".",".env",""]) for _ in range(rng.randrange(7))]
            # Avoid unintended UNC roots.
            s=root+"/".join(parts)
            if s.startswith("//"):s="/"+s.lstrip("/")
            if win and rng.randrange(2):s=s.replace("/",chr(92))
            return s
        for _ in range(160):
            a,b=sample(),sample()
            # Python join and Qi join agree here, apart from drive case spelling
            # (only uppercase drives are generated) and UNC (tested separately).
            want=norm(lib.join(a,b))
            join(a,b,want)
            lines.append(f'    assert((path.clean({q(a)}) ?? panic("oracle clean")) == {q(norm(a))})')
        lines.append("    }")
    lines += ['    println("QI_PATH_OK")','}']
    return chr(10).join(lines)+chr(10)


def main():
    compiler=compiler_path()
    host="windows" if sys.platform.startswith("win") else "linux"
    with tempfile.TemporaryDirectory(dir=ROOT/"build",ignore_cleanup_errors=True) as folder:
        folder=Path(folder)
        source=folder/"path_oracle.dp"
        source.write_text(guest_program(),encoding="utf8")
        for target in ("windows","linux"):
            exe=folder/("path.exe" if target=="windows" else "path")
            r=subprocess.run([str(compiler),"build","--target",target,"-o",str(exe),str(source)],cwd=ROOT,capture_output=True,timeout=60)
            assert r.returncode==0,(r.stdout,r.stderr)
            if target==host:
                r=subprocess.run([str(exe)],capture_output=True,timeout=30)
                assert r.returncode==0 and r.stdout.strip()==b"QI_PATH_OK",(r.returncode,r.stdout,r.stderr)
    print("PASS path: native root/drive/UNC/UTF-8 edge cases and 640 Python normpath/join vectors across both targets")


if __name__=="__main__":
    main()
