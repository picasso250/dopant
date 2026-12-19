#!/usr/bin/env python3
"""M5.3: `dopant fmt` deterministic lossless formatter (`--check`, `--stdout`, in place)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS))
import dopant_runner  # noqa: E402


ROOT = TESTS.parent
FEATURES_M5 = TESTS / "m5" / "features.dp"
FEATURES_M5_2 = TESTS / "m5_2" / "features.dp"

# Deliberately messy: wrong indent, `\t`, trailing spaces, runs of blank lines,
# tight operators, missing spaces after commas, CRLF is exercised separately.
MESSY_LINES = [
    "# M5.3 formatter fixture: messy indentation, trailing spaces and blank lines.",
    "",
    "",
    "",
    "type   Point   {",
    "      x: i64   ",
    "\ty:i64\t",
    "}",
    "",
    "",
    "enum Shape   {",
    "Dot",
    "   Circle( i64 )",
    "     Rect{w: i64,h: i64}",
    "}",
    "",
    "fun (p: Point) sum(): i64",
    "pre p.x>=0",
    "      post result>=p.x",
    "{",
    "ret p.x+p.y",
    "}",
    "",
    "pub fun clamp_add(a: i64,b: i64): i64",
    "pre a>=0",
    "post result>=a",
    "{",
    "ret a+b",
    "}",
    "",
    "fun list_return(flag: bool): list[i64] {  # trailing comment on header",
    "if flag {",
    "ret list[i64]{ 1, 2 }",
    "}",
    "let s=0",
    "for x in list[i64]{ 3, 4 } {",
    "s+=x",
    "}",
    "if s==0 {",
    "ret list[i64]{}",
    "}",
    "ret list[i64]{ s }",
    "}",
    "",
    "fun add(a: i64,b: i64): i64 { ret a-b }",
    "",
    "fun negate(x: i64): i64 {",
    "ret -x",
    "}",
    "",
    "fun closure_call(n: i64): i64 {",
    "let f=fun(x:i64):i64 { ret -x }",
    "let fns:list[fun(i64):i64]=list[fun(i64): i64]{}",
    "push(fns,f)",
    "ret fns[0](n)+f(-1)+add(2-3,1)",
    "}",
    "",
    "fun apply_pred(x: i64,pred: fun(i64): bool): bool {",
    "ret pred(x)",
    "}",
    "",
    "fun multiline_nested(n: i64): i64 {",
    "let ok=apply_pred(n,fun(x:i64):bool {",
    "ret match x>0 {",
    "true => true",
    "false => false",
    "}",
    "})",
    "let ms:list[map[str,i64]]=list[map[str, i64]]{",
    "map[str, i64]{",
    '"a":1',
    "}",
    "}",
    "let ms2:list[map[str,i64]]=list[map[str, i64]]{",
    "map[str, i64]{",
    '"b":2,',
    "},",
    "}",
    "if ok {",
    "ret ms.len+ms2.len",
    "}",
    "ret 0",
    "}",
    "",
    "fun ranges(n: i64,xs:list[i64]): i64 {",
    "let a=xs[1..4]",
    "let b=xs[..4]",
    "let c=xs[1..]",
    "let d=xs[..]",
    "let total=0",
    "for i in 0..n {",
    "total+=i",
    "}",
    "for x in xs {",
    "total-=x",
    "}",
    "ret total+a.len+b.len+c.len+d.len",
    "}",
    "",
    "fun shape_map(s: Shape): map[str,i64] {",
    "ret match s {",
    'Shape.Dot => map[str, i64]{ "dot": 0 }',
    'Shape.Circle(n) => map[str, i64]{ "r": n }',
    'Shape.Rect { w, h } => map[str, i64]{ "w": w, "h": h }',
    "}",
    "}",
    "",
    "fun classify(flag: bool): i64 {",
    "let v=0",
    "match flag {",
    "true => v=1",
    "false => v-=1",
    "}",
    "ret v",
    "}",
    "",
    "fun block_arm(n: i64): i64 {",
    "ret match n>0 {",
    "true => { ret n }",
    "false => ret -1",
    "}",
    "}",
    "",
    "fun pick(c: bool,d: bool): i64 {",
    "let v=if c { 1 } else if d { 2 } else { 3 }",
    "ret v",
    "}",
    "",
    "fun literals(): i64 {",
    "let xs=list[i64]{ 1, 2, 3 }",
    'let m:map[str,i64]=map[str, i64]{ "a": 1 }',
    "let p=Point { x: 1,y: 2 }",
    "let n=0",
    "for i in 0..xs.len {",
    "n+=xs[i]",
    "}",
    "for x in xs {",
    "n-=x",
    "}",
    "ret n+p.x+p.y+m.len",
    "}",
    "",
    "fun parsed_or(n: i64): i64 {",
    'ret match parse_i64("1") {',
    "some(v) => v+n",
    'none => panic("bad")',
    "}",
    "}",
    "",
    "fun text(): str {",
    'ret "a\\"b#notcomment 中"',
    "}",
    "",
    "fun commented(n: i64): i64 {",
    "# standalone comment inside a block",
    "let v=n+1   # inline comment",
    "ret v",
    "}",
    "",
    "fun main(): void {",
    'print("M5.3 fixture\\n")',
    "}",
]

EXPECTED_LINES = [
    '# M5.3 formatter fixture: messy indentation, trailing spaces and blank lines.',
    '',
    'type Point {',
    '    x: i64',
    '    y: i64',
    '}',
    '',
    'enum Shape {',
    '    Dot',
    '    Circle(i64)',
    '    Rect { w: i64, h: i64 }',
    '}',
    '',
    'fun (p: Point) sum(): i64',
    '    pre p.x >= 0',
    '    post result >= p.x',
    '{',
    '    ret p.x + p.y',
    '}',
    '',
    'pub fun clamp_add(a: i64, b: i64): i64',
    '    pre a >= 0',
    '    post result >= a',
    '{',
    '    ret a + b',
    '}',
    '',
    'fun list_return(flag: bool): list[i64] {  # trailing comment on header',
    '    if flag {',
    '        ret list[i64] { 1, 2 }',
    '    }',
    '    let s = 0',
    '    for x in list[i64] { 3, 4 } {',
    '        s += x',
    '    }',
    '    if s == 0 {',
    '        ret list[i64] {}',
    '    }',
    '    ret list[i64] { s }',
    '}',
    '',
    'fun add(a: i64, b: i64): i64 { ret a - b }',
    '',
    'fun negate(x: i64): i64 {',
    '    ret -x',
    '}',
    '',
    'fun closure_call(n: i64): i64 {',
    '    let f = fun(x: i64): i64 { ret -x }',
    '    let fns: list[fun(i64): i64] = list[fun(i64): i64] {}',
    '    push(fns, f)',
    '    ret fns[0](n) + f(-1) + add(2 - 3, 1)',
    '}',
    '',
    'fun apply_pred(x: i64, pred: fun(i64): bool): bool {',
    '    ret pred(x)',
    '}',
    '',
    'fun multiline_nested(n: i64): i64 {',
    '    let ok = apply_pred(n, fun(x: i64): bool {',
    '        ret match x > 0 {',
    '            true => true',
    '            false => false',
    '        }',
    '    })',
    '    let ms: list[map[str, i64]] = list[map[str, i64]] {',
    '        map[str, i64] {',
    '            "a": 1',
    '        }',
    '    }',
    '    let ms2: list[map[str, i64]] = list[map[str, i64]] {',
    '        map[str, i64] {',
    '            "b": 2,',
    '        },',
    '    }',
    '    if ok {',
    '        ret ms.len + ms2.len',
    '    }',
    '    ret 0',
    '}',
    '',
    'fun ranges(n: i64, xs: list[i64]): i64 {',
    '    let a = xs[1..4]',
    '    let b = xs[..4]',
    '    let c = xs[1..]',
    '    let d = xs[..]',
    '    let total = 0',
    '    for i in 0..n {',
    '        total += i',
    '    }',
    '    for x in xs {',
    '        total -= x',
    '    }',
    '    ret total + a.len + b.len + c.len + d.len',
    '}',
    '',
    'fun shape_map(s: Shape): map[str, i64] {',
    '    ret match s {',
    '        Shape.Dot => map[str, i64] { "dot": 0 }',
    '        Shape.Circle(n) => map[str, i64] { "r": n }',
    '        Shape.Rect { w, h } => map[str, i64] { "w": w, "h": h }',
    '    }',
    '}',
    '',
    'fun classify(flag: bool): i64 {',
    '    let v = 0',
    '    match flag {',
    '        true => v = 1',
    '        false => v -= 1',
    '    }',
    '    ret v',
    '}',
    '',
    'fun block_arm(n: i64): i64 {',
    '    ret match n > 0 {',
    '        true => { ret n }',
    '        false => ret -1',
    '    }',
    '}',
    '',
    'fun pick(c: bool, d: bool): i64 {',
    '    let v = if c { 1 } else if d { 2 } else { 3 }',
    '    ret v',
    '}',
    '',
    'fun literals(): i64 {',
    '    let xs = list[i64] { 1, 2, 3 }',
    '    let m: map[str, i64] = map[str, i64] { "a": 1 }',
    '    let p = Point { x: 1, y: 2 }',
    '    let n = 0',
    '    for i in 0..xs.len {',
    '        n += xs[i]',
    '    }',
    '    for x in xs {',
    '        n -= x',
    '    }',
    '    ret n + p.x + p.y + m.len',
    '}',
    '',
    'fun parsed_or(n: i64): i64 {',
    '    ret match parse_i64("1") {',
    '        some(v) => v + n',
    '        none => panic("bad")',
    '    }',
    '}',
    '',
    'fun text(): str {',
    '    ret "a\\"b#notcomment 中"',
    '}',
    '',
    'fun commented(n: i64): i64 {',
    '    # standalone comment inside a block',
    '    let v = n + 1  # inline comment',
    '    ret v',
    '}',
    '',
    'fun main(): void {',
    '    print("M5.3 fixture\\n")',
    '}',
]

MESSY = "\n".join(MESSY_LINES) + "\n"
EXPECTED = "\n".join(EXPECTED_LINES) + "\n"

BLANK_LINES_SRC = "\n\n\n\nfun main(): void {\n\n\n\n    print(\"x\")\n}\n\n\n"
BLANK_LINES_OUT = "fun main(): void {\n\n    print(\"x\")\n}\n"

BROKEN = "fun main(): void {\nlet x =\n}\n"


def run_qi(compiler: Path, work: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(compiler), *args],
        cwd=work,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def expect(name: str, ok: bool, detail: str = "") -> bool:
    if ok:
        print(f"  PASS  {name}")
        return True
    print(f"  FAIL  {name}{': ' + detail if detail else ''}")
    return False


def fmt_stdout(compiler: Path, work: Path, rel: str) -> tuple[int, str, str]:
    res = run_qi(compiler, work, "fmt", "--stdout", rel)
    return res.returncode, res.stdout, res.stderr


def check_output_uses(compiler: Path, work: Path, name: str, source: str, expected: str) -> bool:
    path = work / name
    write_text(path, source)
    rc, out, err = fmt_stdout(compiler, work, name)
    if rc != 0:
        return expect(f"{name} formats", False, f"rc={rc} {err.strip()[:200]}")
    if out != expected:
        diff = next(
            (
                f"line {i}: {a!r} != {b!r}"
                for i, (a, b) in enumerate(zip(out.splitlines(), expected.splitlines()), 1)
                if a != b
            ),
            f"len {len(out)} != {len(expected)}",
        )
        return expect(f"{name} matches canonical output", False, diff)
    return expect(f"{name} matches canonical output", True)


def test_format_and_idempotence(compiler: Path, work: Path) -> bool:
    ok = True
    ok &= check_output_uses(compiler, work, "messy.dp", MESSY, EXPECTED)

    # Idempotence: fmt(fmt(x)) == fmt(x).
    rc, once, _ = fmt_stdout(compiler, work, "messy.dp")
    write_text(work / "once.dp", once)
    rc2, twice, err2 = fmt_stdout(compiler, work, "once.dp")
    ok &= expect("fmt is idempotent on messy source", rc2 == 0 and twice == once, err2.strip()[:200])

    # Formatted output must still typecheck.
    res = run_qi(compiler, work, "check", "once.dp")
    ok &= expect("formatted source still passes `dopant check`", res.returncode == 0 and res.stdout.strip() == "OK",
                 res.stdout.strip()[:300])

    # Blank lines: leading/trailing runs dropped, inner runs collapsed to one.
    ok &= check_output_uses(compiler, work, "blank.dp", BLANK_LINES_SRC, BLANK_LINES_OUT)

    # CRLF and lone CR both normalise to LF.
    crlf = EXPECTED.replace("\n", "\r\n")
    ok &= check_output_uses(compiler, work, "crlf.dp", crlf, EXPECTED)
    ok &= check_output_uses(compiler, work, "cr.dp", BLANK_LINES_SRC.replace("\n", "\r"), BLANK_LINES_OUT)

    # Whitespace-only and empty files format to "".
    for name, src in (("empty.dp", ""), ("space.dp", "  \n\t\n\n")):
        write_text(work / name, src)
        rc, out, err = fmt_stdout(compiler, work, name)
        ok &= expect(f"{name} formats to empty output", rc == 0 and out == "", f"rc={rc} {out!r} {err[:120]}")
    return ok


def test_stdout_does_not_write(compiler: Path, work: Path) -> bool:
    path = work / "keep.dp"
    write_text(path, MESSY)
    before = path.read_bytes()
    rc, out, _ = fmt_stdout(compiler, work, "keep.dp")
    return expect("--stdout leaves the file untouched",
                  rc == 0 and out == EXPECTED and path.read_bytes() == before)


def test_check(compiler: Path, work: Path) -> bool:
    ok = True

    dirty = work / "dirty.dp"
    write_text(dirty, MESSY)
    before = dirty.read_bytes()
    res = run_qi(compiler, work, "fmt", "--check", "dirty.dp")
    ok &= expect("--check reports an unformatted file",
                 res.returncode == 1 and "needs formatting: dirty.dp" in res.stdout,
                 f"rc={res.returncode} out={res.stdout!r}")
    ok &= expect("--check does not rewrite the file", dirty.read_bytes() == before)

    clean = work / "clean.dp"
    write_text(clean, EXPECTED)
    before = clean.read_bytes()
    res = run_qi(compiler, work, "fmt", "--check", "clean.dp")
    ok &= expect("--check passes a formatted file",
                 res.returncode == 0 and res.stdout == "OK\n",
                 f"rc={res.returncode} out={res.stdout!r}")
    ok &= expect("--check leaves the formatted file untouched", clean.read_bytes() == before)
    return ok


def test_in_place(compiler: Path, work: Path) -> bool:
    ok = True
    target = work / "inplace.dp"
    write_text(target, MESSY)
    res = run_qi(compiler, work, "fmt", "inplace.dp")
    ok &= expect("in-place format exits 0", res.returncode == 0, f"rc={res.returncode} {res.stdout!r}")
    ok &= expect("in-place format rewrites the file", target.read_bytes() == EXPECTED.encode("utf-8"))
    res = run_qi(compiler, work, "fmt", "--check", "inplace.dp")
    ok &= expect("in-place result is already formatted", res.returncode == 0 and res.stdout == "OK\n")
    # A second run must not touch the file at all.
    stamp = target.stat().st_mtime_ns
    run_qi(compiler, work, "fmt", "inplace.dp")
    ok &= expect("in-place format is a no-op when already formatted",
                 target.stat().st_mtime_ns == stamp and target.read_bytes() == EXPECTED.encode("utf-8"))
    return ok


MESSY_MAIN = "fun main(): void {\nprint(\"{name}\")\n}\n"
CLEAN_MAIN = "fun main(): void {\n    print(\"{name}\")\n}\n"


def test_directory(compiler: Path, work: Path) -> bool:
    ok = True
    pkg = work / "pkg"
    files = {
        "pkg/a.dp": ("a", True),
        "pkg/z.dp": ("z", True),
        "pkg/sub/c.dp": ("c", True),
        "pkg/oops.dp/inner.dp": ("inner", False),
        "pkg/.hidden/skip.dp": ("hidden", False),
    }
    for rel, (tag, _) in files.items():
        write_text(work / rel, MESSY_MAIN.replace("{name}", tag))
    write_text(work / "pkg/notes.txt", "not qi\n")

    res = run_qi(compiler, work, "fmt", "pkg")
    ok &= expect("directory format exits 0", res.returncode == 0, f"rc={res.returncode} {res.stderr[:300]}")

    for rel, (tag, want_formatted) in files.items():
        actual = (work / rel).read_text(encoding="utf-8")
        expected = CLEAN_MAIN.replace("{name}", tag) if want_formatted else MESSY_MAIN.replace("{name}", tag)
        ok &= expect(f"directory format {'formats' if want_formatted else 'skips'} {rel}", actual == expected,
                     f"got {actual!r}")

    ok &= expect("directory format ignores non-.dp files",
                 (work / "pkg/notes.txt").read_text(encoding="utf-8") == "not qi\n")

    res = run_qi(compiler, work, "fmt", "--check", "pkg")
    ok &= expect("--check on a mixed directory skips the same entries",
                 res.returncode == 0 and res.stdout == "OK\n",
                 f"rc={res.returncode} out={res.stdout!r}")
    return ok


def test_errors(compiler: Path, work: Path) -> bool:
    ok = True

    broken = work / "broken.dp"
    write_text(broken, BROKEN)
    before = broken.read_bytes()
    res = run_qi(compiler, work, "fmt", "broken.dp")
    ok &= expect("syntax error exits non-zero", res.returncode != 0, f"rc={res.returncode}")
    ok &= expect("syntax error leaves the file byte-for-byte unchanged", broken.read_bytes() == before)
    ok &= expect("syntax error prints diagnostics", "error[" in res.stdout,
                 (res.stdout + res.stderr).strip()[:200])

    # One broken file in a batch must abort before touching the good ones.
    write_text(work / "good.dp", MESSY)
    res = run_qi(compiler, work, "fmt", "good.dp", "broken.dp")
    ok &= expect("batch aborts on any syntax error",
                 res.returncode != 0 and (work / "good.dp").read_bytes() == MESSY.encode("utf-8"))

    res = run_qi(compiler, work, "fmt", "missing.dp")
    ok &= expect("missing input fails clearly",
                 res.returncode != 0 and "no such file" in (res.stdout + res.stderr),
                 (res.stdout + res.stderr).strip()[:160])

    write_text(work / "two_a.dp", MESSY)
    write_text(work / "two_b.dp", MESSY)
    res = run_qi(compiler, work, "fmt", "--stdout", "two_a.dp", "two_b.dp")
    ok &= expect("--stdout rejects multiple inputs",
                 res.returncode != 0 and "exactly one" in (res.stdout + res.stderr),
                 (res.stdout + res.stderr).strip()[:160])

    empty_dir = work / "nodir"
    empty_dir.mkdir(parents=True, exist_ok=True)
    res = run_qi(compiler, work, "fmt", "nodir")
    ok &= expect("directory without .dp files fails",
                 res.returncode != 0 and "no .dp files" in (res.stdout + res.stderr),
                 (res.stdout + res.stderr).strip()[:160])
    return ok


def test_semantics(compiler: Path, work: Path) -> bool:
    """Format real feature suites, then prove they still build and behave identically."""
    ok = True
    case = work / "semantics"
    # tests/m5/features.dp is a library fixture: `tests/m5/run.py` gives it a main.
    plan = (
        ("m5", FEATURES_M5, "M5.1 OK", "run_features", True),
        ("m5_2", FEATURES_M5_2, "M5.2 OK", "", False),
    )
    for label, source, needle, entry, needs_prelude in plan:
        folder = case / label
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "features.dp"
        write_text(target, source.read_text(encoding="utf-8"))
        inputs = ["features.dp"]
        if needs_prelude:
            write_text(folder / "prelude.dp", f"fun main(): void {{ {entry}() }}\n")
            inputs = ["prelude.dp", "features.dp"]

        res = run_qi(compiler, folder, "fmt", *inputs)
        if not expect(f"{label}: format sources", res.returncode == 0, res.stderr[:300]):
            ok = False
            continue
        res = run_qi(compiler, folder, "fmt", "--check", *inputs)
        ok &= expect(f"{label}: formatted output is a fixed point",
                     res.returncode == 0 and res.stdout == "OK\n", f"rc={res.returncode} {res.stdout!r}")
        # fmt(fmt(x)) == fmt(x) byte-for-byte, not just a passing --check.
        once = target.read_text(encoding="utf-8")
        _, twice, _ = fmt_stdout(compiler, folder, "features.dp")
        ok &= expect(f"{label}: second pass is byte identical", twice == once)

        exe = folder / ("features" + ("" if sys.platform.startswith("linux") else ".exe"))
        res = run_qi(compiler, folder, "build", "-o", str(exe), *inputs)
        if not expect(f"{label}: formatted sources build", res.returncode == 0, (res.stdout + res.stderr)[:400]):
            ok = False
            continue
        run = subprocess.run([str(exe)], cwd=folder, capture_output=True, text=True, timeout=180)
        ok &= expect(f"{label}: formatted build keeps runtime behaviour",
                     run.returncode == 0 and run.stdout.strip() == needle,
                     f"rc={run.returncode} out={run.stdout!r}")
    return ok


def main() -> int:
    compiler = dopant_runner.compiler_path()
    ok = True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        ok &= test_format_and_idempotence(compiler, work)
        ok &= test_stdout_does_not_write(compiler, work)
        ok &= test_check(compiler, work)
        ok &= test_in_place(compiler, work)
        ok &= test_directory(compiler, work)
        ok &= test_errors(compiler, work)
        ok &= test_semantics(compiler, work)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
