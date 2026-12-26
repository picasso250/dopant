#!/usr/bin/env python3
"""M2 end-to-end and diagnostics test suite for Qi."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


TESTS = Path(__file__).resolve().parents[1]
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS))
import dopant_runner


M2_FULL_PROGRAM = """type Point {
    x: i64
    y: i64
}

type Node {
    val: i64
    next: option[Node]
}

enum Expr {
    Zero
    Int(i64)
    Str(str)
    Add { lhs: Expr, rhs: Expr }
}

enum CalcErr {
    DivByZero
    Negative(i64)
}

fun (p: Point) sum(): i64 {
    ret p.x + p.y
}

fun (p: Point) shift(dx: i64, dy: i64): Point {
    ret Point { x: p.x + dx, y: p.y + dy }
}

fun (e: Expr) describe(): str {
    ret match e {
        Expr.Zero => "0"
        Expr.Int(n) => str(n)
        Expr.Str(s) => s
        Expr.Add { lhs, rhs } => "(" + lhs.describe() + "+" + rhs.describe() + ")"
    }
}

fun (e: Expr) eval(): i64 {
    ret match e {
        Expr.Zero => 0
        Expr.Int(n) => n
        Expr.Str(_) => 0
        Expr.Add { lhs, rhs } => lhs.eval() + rhs.eval()
    }
}

fun sum_nodes(head: option[Node]): i64 {
    ret match head {
        some(n) => n.val + sum_nodes(n.next)
        none => 0
    }
}

fun safe_div(a: i64, b: i64): !i64 {
    if b == 0 {
        err CalcErr.DivByZero
    }
    if a < 0 {
        err CalcErr.Negative(a)
    }
    ret a / b
}

fun pipeline(a: i64, b: i64): !i64 {
    let q = safe_div(a, b)?
    let r = safe_div(q + 10, 2)?
    ret r
}

fun check_positive(x: i64): !void {
    if x <= 0 {
        err "non-positive"
    }
    ret
}

fun run_void_try(x: i64): !i64 {
    check_positive(x)?
    ret x * 2
}

test "struct literals, empty list [], and receiver methods" {
    let p = Point { x: 10, y: 20 }
    assert(p.sum() == 30, "p.sum() == 30")
    let p2 = p.shift(5, 7)
    assert(p2.sum() == 42, "chained shift().sum() == 42")
    assert(p.shift(5, 7).sum() == 42, "inline method chain")

    let pts: list[Point] = list[Point]{}
    push(pts, p)
    push(pts, p2)
    assert(pts.len == 2, "pts.len == 2")
    assert(pts[1] == Point { x: 15, y: 27 }, "list element structural eq")
}

test "option[T] linked list without null" {
    let n3 = Node { val: 30, next: none }
    let n2 = Node { val: 10, next: some(n3) }
    let n1 = Node { val: 2, next: some(n2) }
    assert(sum_nodes(some(n1)) == 42, "linked list sum == 42")

    let empty: option[Node] = none
    assert(sum_nodes(empty) == 0, "empty option sum == 0")

    let opts: list[option[i64]] = list[option[i64]]{}
    push(opts, some(7))
    push(opts, none)
    assert(opts[0] == some(7), "some(7) == some(7)")
    assert(opts[1] == none, "none == none")
    assert(opts[0] != opts[1], "some(7) != none")
}

test "recursive tagged union enum, exhaustive match, and structural eq" {
    let e1 = Expr.Add {
        lhs: Expr.Int(12),
        rhs: Expr.Add {
            lhs: Expr.Int(30),
            rhs: Expr.Zero,
        },
    }
    let e2 = Expr.Add {
        lhs: Expr.Int(12),
        rhs: Expr.Add {
            lhs: Expr.Int(30),
            rhs: Expr.Zero,
        },
    }
    let e3 = Expr.Add {
        lhs: Expr.Int(12),
        rhs: Expr.Str("hello"),
    }
    assert(e1.eval() == 42, "e1.eval() == 42")
    assert(e1.describe() == "(12+(30+0))", "e1.describe()")
    assert(e3.describe() == "(12+hello)", "e3.describe()")
    assert(e1 == e2, "deep recursive enum structural eq")
    assert(e1 != e3, "different enum variants not equal")
    if e1 == e2 {
        assert(true, "if e1 == e2 branch")
    } else {
        assert(false, "if e1 == e2 should be true")
    }
}

test "!T and ? propagation" {
    assert((pipeline(20, 5) ?? 0) == 7)
    match pipeline(20, 0) {
        ok(_) => panic("expected div0")
        err(e) => assert(e.as(CalcErr) == some(CalcErr.DivByZero))
    }
    let msg = match pipeline(-4, 2) {
        ok(v) => "ok:" + str(v)
        err(e) => match e.as(CalcErr) ?? panic("lost type") {
            CalcErr.DivByZero => "div0"
            CalcErr.Negative(n) => "neg:" + str(n)
        }
    }
    assert(msg == "neg:-4", "nested match on !T + enum")
    assert((run_void_try(5) ?? 0) == 10)
    match run_void_try(0) {
        ok(_) => panic("expected failure")
        err(e) => assert(e.as(str) == some("non-positive"))
    }
}

test "bool match and block match arms" {
    let label = match true {
        true => "yes"
        false => "no"
    }
    assert(label == "yes", "bool match")

    let hit = 0
    match Expr.Int(9) {
        Expr.Int(v) => {
            hit = v + 1
        }
        _ => {
            hit = -1
        }
    }
    assert(hit == 10, "statement block match arm")
}

enum ScalarColor {
    Red
    Green
    Blue
}
type ScalarBox {
    color: ScalarColor
}
enum MixedColor {
    Unit
    Payload(ScalarColor)
}
fun (c: ScalarColor) str(): str {
    ret match c {
        ScalarColor.Red => "red"
        ScalarColor.Green => "green"
        ScalarColor.Blue => "blue"
    }
}
fun scalar_failure(c: ScalarColor): !i64 {
    err c
}
fun scalar_recover(): !i64 {
    ret scalar_failure(ScalarColor.Red)? { ScalarColor.Red => 42 }
}
test "unit enum scalar representation preserves nominal behavior" {
    let a = ScalarColor.Red
    let b = ScalarColor.Green
    assert(a == ScalarColor.Red && a != b)
    let colors = list[ScalarColor]{ a, b, ScalarColor.Blue }
    assert(colors[0] == a && colors[2] == ScalarColor.Blue)
    assert(ScalarBox { color: a } == ScalarBox { color: a })
    assert(ScalarBox { color: a } != ScalarBox { color: b })
    assert(MixedColor.Payload(a) == MixedColor.Payload(a))
    assert(MixedColor.Payload(a) != MixedColor.Payload(b))
    let lookup: map[ScalarColor, i64] = map[ScalarColor, i64]{}
    lookup[a] = 10
    lookup[b] = 20
    assert(lookup[a] == some(10) && lookup[b] == some(20))
    assert(lookup[ScalarColor.Blue] == none)
    let oa: option[ScalarColor] = some(a)
    let ob: option[ScalarColor] = some(b)
    assert(oa == some(a) && oa != ob && oa != none)
    match scalar_failure(a) {
        ok(_) => panic("expected error")
        err(e) => {
            assert(e.is(ScalarColor))
            assert(e.as(ScalarColor) == some(a))
            assert(str(e) == "red")
        }
    }
    match scalar_recover() {
        ok(v) => assert(v == 42)
        err(_) => panic("expected recovered error")
    }
}

fun main(): void {
    let e = Expr.Add { lhs: Expr.Int(20), rhs: Expr.Int(22) }
    print(str(e.eval()) + "\\n")
}
"""

M2_ERRORS_SRC = """type Item {
    label: str
    value: i64
}

enum Color {
    Red
    Green
    Blue
}

fun (it: Item) label(): str {
    ret it.label
}

fun bad_struct_and_match(c: Color, o: option[i64]): i64 {
    let a = Item { value: 10 }
    let b = Item { label: "x", value: 1, extra: 2 }
    let x = none
    let n = match c {
        Color.Red => 1
    }
    let m = match o {
        some(v) => v
        some(v2) => v2
        none => 0
    }
    let bad_try = bad_source()?
    ret n + m + bad_try
}

fun bad_source(): !i64 { err "boom" }
fun bad_err_mismatch(): option[i64] {
    let v = bad_source()?
    ret some(v)
}
"""


def run_qi(compiler: Path, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(compiler), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=30,
    )


def main() -> int:
    compiler = dopant_runner.compiler_path()
    is_linux = sys.platform.startswith("linux")
    cross_target = "windows" if is_linux else "linux"
    cross_magic = b"MZ" if is_linux else b"\x7fELF"

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)

        # 1. Full M2 program passes `dopant check`, `dopant test`, `dopant build`, and cross-compile
        (work / "m2_app.dp").write_text(M2_FULL_PROGRAM, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "m2_app.dp")
        if res.returncode != 0 or res.stdout.strip() != "OK":
            print(f"  FAIL  m2_app.dp failed default dopant check:\n{res.stdout}\n{res.stderr}")
            return 1
        res = run_qi(compiler, work, "check", "--error-format=json", "m2_app.dp")
        if res.returncode != 0 or json.loads(res.stdout) != []:
            print(f"  FAIL  m2_app.dp failed dopant check json:\n{res.stdout}\n{res.stderr}")
            return 1
        print("  PASS  m2_app.dp passed dopant check (OK) and --error-format=json ([]) cleanly")

        res = run_qi(compiler, work, "test", "m2_app.dp")
        if res.returncode != 0 or "6 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  m2_app.dp failed dopant test (rc={res.returncode}):\n{res.stdout}\n{res.stderr}")
            return 1
        print("  PASS  dopant test executed all 6 M2 feature tests natively")

        exe_out = work / ("m2_app" if is_linux else "m2_app.exe")
        res = run_qi(compiler, work, "build", "-o", str(exe_out), "m2_app.dp")
        if res.returncode != 0 or not exe_out.is_file():
            print(f"  FAIL  m2_app.dp failed dopant build:\n{res.stdout}")
            return 1
        run_app = subprocess.run([str(exe_out)], cwd=work, capture_output=True, text=True, timeout=5)
        if run_app.returncode != 0 or run_app.stdout.strip() != "42":
            print(f"  FAIL  m2_app output mismatch: rc={run_app.returncode} out={run_app.stdout!r}")
            return 1

        cross_out = work / "m2_cross"
        res = run_qi(compiler, work, "build", "--target", cross_target, "-o", str(cross_out), "m2_app.dp")
        if res.returncode != 0 or not cross_out.read_bytes().startswith(cross_magic):
            print(f"  FAIL  m2_app cross-compile ({cross_target}) failed:\n{res.stdout}")
            return 1
        print(f"  PASS  m2_app built native (42) and cross-compiled to {cross_target}")

        # 2. M2 error diagnostics: missing field, unknown field, method/field clash,
        #    untyped none, non-exhaustive match, duplicate arm, ? outside result, ? error mismatch
        (work / "m2_err.dp").write_text(M2_ERRORS_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "check", "--error-format=json", "m2_err.dp")
        if res.returncode == 0:
            print("  FAIL  m2_err.dp unexpectedly passed dopant check")
            return 1
        diags = json.loads(res.stdout)
        codes = [d["code"] for d in diags]
        expected = ["E0201", "E0204", "E0309", "E0403", "E0401", "E0402", "E0405", "E0406"]
        if codes != expected:
            print(f"  FAIL  m2_err expected codes {expected}, got {codes}\n{res.stdout}")
            return 1
        ex_diag = next(d for d in diags if d["code"] == "E0401")
        if "Color.Green" not in ex_diag["message"] or "Color.Blue" not in ex_diag["message"]:
            print(f"  FAIL  non-exhaustive match diagnostic did not list missing variants: {ex_diag}")
            return 1
        if "enum Color { Red, Green, Blue }" not in ex_diag["def"]:
            print(f"  FAIL  E0401 JSON diagnostic missing enum def: {ex_diag}")
            return 1
        print("  PASS  M2 diagnostics caught all 8 exact errors in one pass with missing-variant details")

        # 3. Default text diagnostics show source line, at: slice, def: context, and rich payload variant shapes
        res_txt = run_qi(compiler, work, "check", "m2_err.dp")
        if res_txt.returncode == 0:
            print("  FAIL  m2_err.dp unexpectedly passed default dopant check")
            return 1
        for needle in [
            "def: type Item { label: str, value: i64 } (m2_err.dp:1)",
            "def: enum Color { Red, Green, Blue } (m2_err.dp:6)",
            "def: fun bad_struct_and_match(c: Color, o: option[i64]): i64 (m2_err.dp:16)",
            "def: fun bad_err_mismatch(): option[i64] (m2_err.dp:33)",
            "17 |     let a = Item { value: 10 }",
            "at: Item",
            "at: none",
        ]:
            if needle not in res_txt.stdout:
                print(f"  FAIL  m2_err text output missing {needle!r}:\n{res_txt.stdout}")
                return 1

        rich_enum_src = """enum CalcErr {
    DivZero
    Negative(i64)
    Range { lo: i64, hi: i64 }
}

fun explain(e: CalcErr): str {
    ret match e {
        CalcErr.DivZero => "div0"
    }
}
"""
        (work / "rich_enum.dp").write_text(rich_enum_src, encoding="utf-8", newline="\n")
        res_rich = run_qi(compiler, work, "check", "rich_enum.dp")
        if res_rich.returncode == 0:
            print("  FAIL  rich_enum.dp unexpectedly passed dopant check")
            return 1
        for needle in [
            "CalcErr.Negative(i64)",
            "CalcErr.Range { lo: i64, hi: i64 }",
            "def: enum CalcErr { DivZero, Negative(i64), Range { lo: i64, hi: i64 } } (rich_enum.dp:1)",
        ]:
            if needle not in res_rich.stdout:
                print(f"  FAIL  rich enum text diagnostic missing {needle!r}:\n{res_rich.stdout}")
                return 1
        print("  PASS  self-contained text diagnostics render payload variant shapes and def: context")

        # Alternative patterns share one body, retain nominal typing, and count
        # as individual covered variants. Exercise both enum representations.
        (work / "grouped.dp").write_text("""import "./palette"
enum Shade {
    Dark
    Light
    Medium
}
enum MixedShade {
    Dark
    Light
    Value(i64)
}
fun choose(v: Shade, calls: list[i64]): Shade {
    calls[0] += 1
    ret v
}
fun classify(v: Shade): i64 {
    ret match v {
        Shade.Dark | Shade.Light => 42
        Shade.Medium => 17
    }
}
fun generic_group[T](v: Shade, x: T, y: T): T {
    ret match v {
        Shade.Dark | Shade.Light => x
        Shade.Medium => y
    }
}
fun mixed(v: MixedShade): i64 {
    ret match v {
        MixedShade.Dark | MixedShade.Light => 10
        MixedShade.Value(n) => n
    }
}
fun main() {
    assert(classify(Shade.Dark) == 42 && classify(Shade.Light) == 42 && classify(Shade.Medium) == 17)
    assert(mixed(MixedShade.Dark) == 10 && mixed(MixedShade.Light) == 10 && mixed(MixedShade.Value(7)) == 7)
    assert(generic_group[i64](Shade.Light, 12, 7) == 12)
    let calls = list[i64]{ 0 }
    let hits = 0
    match choose(Shade.Light, calls) {
        Shade.Dark | Shade.Light => { hits += 1 }
        Shade.Medium => { hits += 5 }
    }
    assert(calls[0] == 1 && hits == 1)
    let p = palette.Pigment.B
    let value = match p {
        palette.Pigment.A | palette.Pigment.B => 1
        palette.Pigment.C => 2
    }
    assert(value == 1)
    assert((1 | 2) == 3)
    println("groups OK")
}
""", encoding="utf8")
        (work / "palette.dp").write_text("pub enum Pigment {\n    A\n    B\n    C\n}\n", encoding="utf8")
        grouped = work / ("grouped" if is_linux else "grouped.exe")
        res = run_qi(compiler, work, "build", "-o", str(grouped), "grouped.dp")
        assert res.returncode == 0, res.stdout
        p = subprocess.run([str(grouped)], cwd=work, capture_output=True, text=True, timeout=5)
        assert p.returncode == 0 and p.stdout.strip() == "groups OK", p
        legacy = work / ("grouped-legacy" if is_linux else "grouped-legacy.exe")
        res = run_qi(compiler, work, "build", "--legacy-asm", "-o", str(legacy), "grouped.dp")
        assert res.returncode == 0 and legacy.read_bytes() == grouped.read_bytes(), res.stdout
        res = run_qi(compiler, work, "build", "--target", cross_target, "-o", "grouped-cross", "grouped.dp")
        assert res.returncode == 0 and (work/"grouped-cross").read_bytes().startswith(cross_magic), res.stdout
        res = run_qi(compiler, work, "fmt", "grouped.dp")
        assert res.returncode == 0, res.stdout
        res = run_qi(compiler, work, "fmt", "--check", "grouped.dp")
        assert res.returncode == 0, res.stdout
        res = run_qi(compiler, work, "build", "-o", str(grouped), "grouped.dp")
        assert res.returncode == 0, res.stdout
        p = subprocess.run([str(grouped)], cwd=work, capture_output=True, text=True, timeout=5)
        assert p.returncode == 0 and p.stdout.strip() == "groups OK", p
        header = "enum E {\n A\n B\n C(i64)\n}\nenum F {\n A\n B\n}\n"
        negative = (
            ("E.A | E.B => 1", "E0401", "non-exhaustive"),
            ("E.A | E.A => 1\n E.B => 2\n E.C(_) => 3", "E0402", "duplicate variant"),
            ("E.A | E.B => 1\n E.B => 2\n E.C(_) => 3", "E0402", "duplicate variant"),
            ("E.A => 1\n E.B | E.A => 2\n E.C(_) => 3", "E0402", "duplicate variant"),
            ("E.A | F.B => 1\n E.B => 2\n E.C(_) => 3", "E0401", "expected variant"),
            ("E.A | E.Unknown => 1\n E.B => 2\n E.C(_) => 3", "E0401", "expected variant"),
            ("E.A | E.C => 1\n E.B => 2", "E0401", "unit enum variants"),
            ("E.C | E.A => 1\n E.B => 2", "E0401", "unit enum variants"),
            ("E.C(n) | E.A => 1\n E.B => 2", "E0119", "pattern alternatives"),
            ("_ | E.A => 1", "E0119", "pattern alternatives"),
        )
        for arms, code, message in negative:
            (work / "negative_group.dp").write_text(header + "fun classify(v: E): i64 { ret match v {\n" + arms + "\n} }\n", encoding="utf8")
            res = run_qi(compiler, work, "check", "--error-format=json", "negative_group.dp")
            assert res.returncode != 0 and any(d["code"] == code and message in d["message"] for d in json.loads(res.stdout)), (arms, res.stdout)
        (work / "selective_group.dp").write_text(header + "fun fail(): !i64 { err E.A }\nfun probe(): !i64 { ret fail()? { E.A | E.B => 1 } }\n", encoding="utf8")
        res = run_qi(compiler, work, "check", "selective_group.dp")
        assert res.returncode != 0 and "pattern alternatives" in res.stdout, res.stdout
        print("  PASS grouped unit patterns: scalar/mixed, qualified, generic, once-only, legacy/structured, cross-build, formatter and 11 negative cases")

        # Nested constructor patterns remain invalid; diagnose the restriction,
        # rather than a misleading missing ')' or field separator.
        nested_header = "enum E {\n A\n B(option[i64])\n C { item: option[i64] }\n}\n"
        for typ, pat in [
            ("option[E]", "some(E.A)"),
            ("option[option[i64]]", "some(some(v))"),
            ("option[E]", "some(E.B(v))"),
            ("E", "E.B(some(v))"),
            ("E", "E.C { item: some(v) }"),
        ]:
            (work / "nested_pattern.dp").write_text(nested_header + f"fun probe(v: {typ}): i64 {{ ret match v {{\n    {pat} => 1\n    _ => 0\n}} }}\n", encoding="utf8")
            res = run_qi(compiler, work, "check", "--error-format=json", "nested_pattern.dp")
            assert res.returncode != 0, pat
            errors = json.loads(res.stdout)
            assert any(d["code"] == "E0119" and "nested patterns are not supported" in d["message"] and "compare or match" in d["hint"] for d in errors), (pat, errors)
        print("  PASS unsupported nested patterns: precise diagnostic and actionable hint")

        (work / "multi_tuple_enum.dp").write_text("enum NetErr {\n    Http(str, i64)\n    Other\n}\n", encoding="utf8")
        res = run_qi(compiler, work, "check", "--error-format=json", "multi_tuple_enum.dp")
        assert res.returncode != 0, res.stdout
        errors = json.loads(res.stdout)
        assert len(errors) == 1 and errors[0]["code"] == "E0101" and "single value" in errors[0]["message"] and "struct variant syntax" in errors[0]["hint"], errors
        print("  PASS multi-field tuple enum variant: single diagnostic with struct variant hint")

        multiline_src = (
            "fun sum3(\n"
            "    a: i64,\n"
            "    b: i64,\n"
            "    c: i64,\n"
            "): i64 {\n"
            "    ret a + b + c\n"
            "}\n"
            "fun main() {\n"
            "    let total = sum3(\n"
            "        10,\n"
            "        20,\n"
            "        12,\n"
            "    )\n"
            "    assert(total == 42)\n"
            "    println(str(total))\n"
            "}\n"
        )
        (work / "multiline_call.dp").write_text(multiline_src, encoding="utf8")
        res = run_qi(compiler, work, "fmt", "multiline_call.dp")
        assert res.returncode == 0, res.stdout
        res = run_qi(compiler, work, "fmt", "--check", "multiline_call.dp")
        assert res.returncode == 0, res.stdout
        ml_exe = work / ("multiline_call" if is_linux else "multiline_call.exe")
        res = run_qi(compiler, work, "build", "-o", str(ml_exe), "multiline_call.dp")
        assert res.returncode == 0, res.stdout
        p = subprocess.run([str(ml_exe)], cwd=work, capture_output=True, text=True, timeout=5)
        assert p.returncode == 0 and p.stdout.strip() == "42", p
        print("  PASS multiline call args and params: build, fmt, and execution")


    return 0


if __name__ == "__main__":
    raise SystemExit(main())
