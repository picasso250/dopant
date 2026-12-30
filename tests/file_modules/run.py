#!/usr/bin/env python3
"""One module namespace, two physical representations; no network."""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant")
HOST = "windows" if sys.platform == "win32" else "linux"

def put(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf8", newline="\n")
    return p

def run(*args, cwd=ROOT, code=None, contains=None):
    p = subprocess.run([str(QI), *map(str, args)], cwd=cwd,
                       capture_output=True, text=True, encoding="utf8", timeout=30)
    assert (p.returncode == 0) == (code is None), (args,p.stdout,p.stderr)
    if code:
        assert code in p.stdout, (args,p.stdout,p.stderr)
    if contains:
        assert contains in p.stdout, (args,p.stdout)
    return p.stdout

def build_native(entry, out, expected):
    for target in ("windows","linux"):
        exe = out / ("probe.exe" if target == "windows" else "probe-elf")
        run("build","--target",target,"-o",exe,entry)
        assert exe.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")
        if target == HOST:
            p = subprocess.run([str(exe)],capture_output=True,text=True,timeout=5)
            assert p.returncode == 0 and p.stdout.strip() == expected, p

def main():
    with tempfile.TemporaryDirectory(prefix="qi-file-modules-",ignore_cleanup_errors=True) as td:
        r = Path(td)
        app = r / "app"
        entry = put(app / "main.dp", 'import "./math"\nfun main(): void { println(str(math.answer())) }\n')
        body = 'pub let base = 40\nfun private(): i64 { ret 2 }\npub fun answer(): i64 { ret base + private() }\n'
        source = put(app / "math.dp", body)
        run("check", entry)
        run("check", "main.dp", cwd=app)
        build_native(entry, r, "42")
        doc = run("doc", app / "math")
        assert "pub let base: i64" in doc and "pub fun answer(): i64" in doc and "private(" not in doc
        assert doc == run("doc",source)
        # Same imports and API, physical representation can change freely.
        source.unlink()
        sub = put(app / "math" / "impl.dp", body)
        assert doc == run("doc",app/"math")
        build_native(entry,r,"42")
        # Ambiguity is physical even when the directory is empty.
        sub.unlink()
        put(source,body)
        run("check",entry,code="E0505",contains="ambiguous module")
        run("doc",app/"math",code="E0505",contains="ambiguous module")
        (app/"math").rmdir()
        print("PASS file/dir interchange, same API, Windows/ELF builds, empty-dir ambiguity")
        # Exercise normalization through the public loader, not private path helpers.
        (app / "hop").mkdir()
        paths = ["./hop/../math", "./hop//.././math", (app/"math").as_posix()]
        if HOST == "windows":
            paths.append(json.dumps(str(app/"math"))[1:-1])
        for path in paths:
            put(entry, f'import "{path}" as m\nfun main(): void {{ println(str(m.answer())) }}\n')
            build_native(entry, r, "42")
        # E0306 stays an error. Only suggest a sibling's unambiguous public import.
        hints = r / "hints"
        put(hints / "a.dp", 'import "std/encoding/utf8"\nimport "../app/math" as numbers\n')
        case = put(hints / "b.dp", 'fun main() { assert(utf8.valid("ok")) }\n')
        def hint():
            ds = json.loads(run("check", "--error-format=json", hints, code="E0306"))
            return next(d["hint"] for d in ds if d["code"] == "E0306")
        assert 'import "std/encoding/utf8"' in hint()
        put(case, 'fun main() { println(str(numbers.answer())) }\n')
        assert 'import "../app/math" as numbers' in hint()
        put(case, 'fun main() { println(str(numbers.private())) }\n')
        assert "let numbers" in hint()
        put(case, 'fun main() { println(str(numbers.answer())) }\n')
        put(hints / "c.dp", 'import "../other" as numbers\n')
        put(r / "other.dp", 'pub fun answer(): i64 { ret 2 }\n')
        assert "let numbers" in hint()
        print("PASS file-scoped import suggestions")
        # Import privacy and normalized identity, relative vs absolute aliases.
        put(entry, 'import "math" as m\nimport "./math" as n\nimport "'+(app/"math").as_posix()+'" as p\nfun main(): void { assert(m.answer() == n.answer() && n.answer() == p.answer()) }\n')
        run("check","main.dp",cwd=app)
        put(entry,'import "math"\nfun main(): void { println(str(math.private())) }\n')
        run("check",entry,code="E0504")
        put(entry,'import "math"\nfun main(): void { println(str(math.answer())) }\n')
        run("check",app,code="E0505",contains="source file belongs to more than one module")
        # A file cannot import itself, nor a directory containing itself.
        put(source,'import "./math"\npub fun answer(): i64 { ret 1 }\n')
        run("check",entry,code="E0501")
        run("check",source,code="E0501")
        put(source,'import "other"\npub fun answer(): i64 { ret 1 }\n')
        put(app/"other.dp",'import "math"\npub fun other(): i64 { ret 1 }\n')
        run("check",entry,code="E0501")
        put(source,body)
        # A directory can import another file module; no overlapping sources.
        put(app/"outer"/"main.dp",'import "../math"\npub fun answer(): i64 { ret math.answer() }\n')
        put(entry,'import "outer"\nfun main(): void { println(str(outer.answer())) }\n')
        build_native(entry,r,"42")
        # A real .dp filename is used for asm relative resolution.
        put(app/"native.dp",'pub asm "./answer.asm" fun answer(): i64\n')
        put(app/"answer.asm",'answer:\n    mov eax, 42\n    ret\n')
        put(entry,'import "native"\nfun main(): void { println(str(native.answer())) }\n')
        build_native(entry,r,"42")
        print("PASS private exports, normalized aliases, overlap, cycles, nested/ASM imports")
        # File names still obey target and test exclusions.
        put(app/"only_windows.dp",'pub fun answer(): i64 { ret 42 }\n')
        put(entry,'import "only_windows"\nfun main(): void { println(str(only_windows.answer())) }\n')
        run("check","--target","windows",entry)
        run("check","--target","linux",entry,code="E0502",contains="target linux")
        run("doc","--target","linux",app/"only_windows",code="doc:",contains="target linux")
        put(app/"helper_test.dp",body)
        put(entry,'import "helper_test"\nfun main(): void {}\n')
        run("check",entry,code="E0502")
        # Test inline in a single module, not as imported test.
        put(app/"testable.dp",'fun internal(): i64 { ret 42 }\ntest "internal" { assert(internal() == 42) }\n')
        run("test",app/"testable.dp",contains="1 passed")
        print("PASS target filtering, test exclusions, inline private test")
        # Both platform test suffix orders are discoverable, but never production sources.
        pkg = r / "platform_tests"
        put(pkg/"main.dp", 'fun main(): void { println(str(platform())) }\n')
        put(pkg/"testing.dp", 'fun common(): i64 { ret 1 }\n')
        put(pkg/"README.md", 'not Qi\n')
        put(pkg/"platform_windows.dp", 'fun platform(): i64 { ret 42 }\n')
        put(pkg/"platform_macos.dp", 'fun platform(): i64 { ret 43 }\n')
        put(pkg/"shared_posix.dp", 'fun shared(): i64 { ret 1 }\n')
        put(pkg/"shared_windows.dp", 'fun shared(): i64 { ret 2 }\n')
        put(pkg/"platform_linux.dp", 'fun platform(): i64 { ret 42 }\n')
        put(pkg/"common_test.dp", 'test "common" { assert(common() == 1) }\n')
        test_files = []
        for target in ("windows", "linux"):
            for suffix in (f"{target}_test", f"test_{target}"):
                name = f"case_{suffix}"
                test_files.append(put(pkg/(name+".dp"), f'test "{name}" {{ assert(platform() == 42) }}\n'))
        for target in ("macos-arm64", "linux-arm64"):
            listing = r / (target + ".s")
            run("build", "--target", target, "--asm-only", "--asm", listing, pkg)
            arm = listing.read_text(encoding="utf8")
            assert "dp_enter:" in arm and ("@PAGE" in arm) == target.startswith("macos")
            assert ("mov x0, #43" in arm) == target.startswith("macos")
        result = run("test", pkg, contains="3 passed, 0 failed")
        for target in ("windows", "linux"):
            for suffix in (f"{target}_test", f"test_{target}"):
                assert (f"case_{suffix}" in result) == (target == HOST), result
            exe = r / ("test-"+target+(".exe" if target == "windows" else ""))
            run("test", "--target", target, "--emit-only", "-o", exe, pkg)
            assert exe.read_bytes().startswith(b"MZ" if target == "windows" else b"\x7fELF")
        # Invalid test source must not enter a production build, for either suffix.
        for path in test_files + [pkg/"common_test.dp"]:
            put(path, "not valid Qi\n")
        build_native(pkg, r, "42")
        print("PASS platform test suffixes and production exclusion")
        # std path and std doc use same resolver.
        std = r/"std"
        stdmod=put(std/"encoding"/"sample.dp",body)
        put(entry,'import "std/encoding/sample"\nfun main(): void { println(str(sample.answer())) }\n')
        run("check","--std-root",std,entry)
        assert run("doc","--std-root",std,"std/encoding/sample") == doc
        (std/"encoding"/"sample").mkdir()
        run("check","--std-root",std,entry,code="E0505")
        run("doc","--std-root",std,"std/encoding/sample",code="E0505")
        (std/"encoding"/"sample").rmdir()
        stdmod.unlink()
        run("check","--std-root",std,entry,code="E0502")
        print("PASS std module and doc shared selection, no fallback")
        for invalid in ("std/", "std//fs", "std/fs/", "std/../fs", "std/1bad", "std/foo.dp"):
            put(entry, f'import "{invalid}" as bad\nfun main(): void {{}}\n')
            run("check", entry, code="E0502", contains="invalid std import path")
        for valid in ("std/fs", "std/encoding/utf16", "std/crypto/sha256"):
            put(entry, f'import "{valid}" as good\nfun main(): void {{}}\n')
            run("check", entry)
        # GitHub manifests resolve cached repositories (no fetch).
        rev="1"*40
        repo="github.com/example/repo"
        put(app/"dopant.json",json.dumps({"deps":{"remote":{"repo":repo,"rev":rev}}}))
        cache=app/".dopant"/"pkg"/(repo+"@"+rev)
        put(cache/"root.dp",'pub fun answer(): i64 { ret 42 }\n')
        put(cache/"sub.dp",body)
        put(entry,'import "remote/sub"\nfun main(): void { println(str(sub.answer())) }\n')
        build_native(entry,r,"42")
        (cache/"sub").mkdir()
        run("check",entry,code="E0505",contains="ambiguous module")
        (cache/"sub").rmdir()
        put(app/"remote"/"sub.dp",body)
        run("check",entry,code="E0505",contains="local module")
        put(entry,'import "./remote/sub"\nfun main(): void { println(str(sub.answer())) }\n')
        build_native(entry,r,"42")
        put(entry,'import "remote"\nfun main(): void { println(str(remote.answer())) }\n')
        # A bare dependency root is a directory containing every immediate .dp.
        (cache/"sub.dp").unlink()
        (app/"remote"/"sub.dp").unlink()
        (app/"remote").rmdir()
        build_native(entry,r,"42")
        put(cache/".dopant-incomplete","incomplete")
        run("check",entry,code="E0502",contains="fetch incomplete")
        print("PASS GitHub cached file submodules, collisions, explicit local, root directory, incomplete fetch")
        # File-local closure IDs must be remapped even inside nested constructs.
        closure_dir = r / "closure_ids"
        first = put(closure_dir / "a.dp", '''fun first(): fun(): i64 { ret fun(): i64 { ret 111 } }
fun main() {
    assert(first()() == 111)
    second()
}
''')
        second = put(closure_dir / "b.dp", '''enum ReviewErr { Fail }
fun bad(): !i64 { err ReviewErr.Fail }
fun get(): !i64 {
    let x = bad()? { ReviewErr.Fail => (fun(): i64 { ret 222 })() }
    ret x
}
fun consume(g: fun(): i64) { assert(g() == 222) }
fun second() {
    defer { consume(fun(): i64 { ret 222 }) }
    assert(f"{(fun(): i64 { ret 222 })()}" == "222")
    match get() {
        ok(x) => assert(x == 222)
        err(_) => panic("unexpected error")
    }
    println("closure IDs OK")
}
''')
        for target in ("windows", "linux"):
            exe = r / ("closure.exe" if target == "windows" else "closure-elf")
            run("build", "--target", target, "-o", exe, first, second)
            if target == HOST:
                p = subprocess.run([str(exe)], capture_output=True, text=True, timeout=5)
                assert p.returncode == 0 and p.stdout.strip() == "closure IDs OK", p
        print("PASS closure IDs: interpolation, defer, selective recovery across files")
    print("PASS file modules")

if __name__=="__main__":
    main()
