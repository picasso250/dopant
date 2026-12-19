#!/usr/bin/env python3
"""M4.1–M4.2: slices, contracts, and value-capturing closures."""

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


LOGIC_SRC = r"""enum E {
    B(u8)
    S { v: u8 }
}

type Box {
    n: i64
}

fun keyword_names(slice: i64, pre: i64, post: i64): i64 {
    ret slice + pre + post
}

fun sum5(a: i64, b: i64, c: i64, d: i64, e: i64): i64
    pre e >= 0
    post result == a + b + c + d + e
{
    ret a + b + c + d + e
}

fun pick6(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64): i64 {
    ret e * 10 + f
}

fun sum8(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64, g: i64, h: i64): i64 {
    if a == 0 {
        ret b + c + d + e + f + g + h
    }
    ret sum8(a - 1, b, c, d, e, f, g, h + 1)
}

fun fifth_u8(a: i64, b: i64, c: i64, d: i64, e: u8): i64 {
    ret e
}

fun id_n(n: i64): i64 {
    ret n
}

fun alloc_n(n: i64): i64 {
    let xs: list[i64] = list[i64]{}
    let i = 0
    for i < n {
        push(xs, i)
        i = i + 1
    }
    ret xs[n - 1]
}

fun (b: Box) four(a: i64, c: i64, d: i64, e: u8): i64 {
    ret b.n + a + c + d + e
}

fun (b: Box) mix(a: i64, s: str, flag: E, k: u8, extra: i64): i64
    pre a >= 0
    post result >= b.n
{
    let bit = match flag {
        E.B(v) => v
        E.S { v } => v
    }
    ret b.n + a + s.len + bit + k + extra
}

fun clamp_add(a: i64, b: i64): i64
    pre a >= 0
    pre b >= 0
    post result >= a && result >= b
{
    ret a + b
}

test "enum u8 truncation matches as values and map keys" {
    assert(E.B(u8(257)) == E.B(1), "tuple trunc")
    assert(E.S { v: u8(257) } == E.S { v: 1 }, "struct trunc")
    let m: map[E, i64] = map[E, i64]{}
    m[E.B(u8(257))] = 7
    assert(m[E.B(1)] == some(7), "tuple key")
    m[E.S { v: u8(257) }] = 8
    assert(m[E.S { v: 1 }] == some(8), "struct key")
}

test "calls with 5, 6 and 8 arguments, methods, and nested alloc" {
    assert(keyword_names(1, 2, 3) == 6, "names are not keywords")
    assert(sum5(1, 2, 3, 4, 5) == 15, "sum5")
    assert(pick6(1, 2, 3, 4, 5, 6) == 56, "pick6")
    assert(pick6(id_n(1), id_n(2), id_n(3), id_n(4), id_n(5), id_n(6)) == 56, "nested pick6")
    assert(sum8(3, 1, 1, 1, 1, 1, 1, 1) == 10, "recursive sum8")
    assert(fifth_u8(0, 0, 0, 0, u8(257)) == 1, "stack u8 trunc")
    let box = Box { n: 1 }
    assert(box.four(2, 3, 4, u8(257)) == 11, "method 5 args")
    let wide = Box { n: 10 }
    assert(wide.mix(1, "ab", E.B(u8(257)), 3, 4) == 21, "method 6 args")
    assert(clamp_add(2, 3) == 5, "contracts pass")
    assert(sum5(alloc_n(100000), alloc_n(100000), alloc_n(100000), alloc_n(100000), alloc_n(100000)) == 499995, "args survive alloc")
}

fun main(): void {
    print("logic\n")
}

test "str and list and slice ranges, including open ends" {
    let s = "abcdef"
    assert(s[1..4] == "bcd", "str mid")
    assert(s[..2] == "ab", "str head")
    assert(s[3..] == "def", "str tail")
    assert(s[..] == "abcdef", "str all")
    assert(s[2..2] == "", "str empty")

    let xs: list[i64] = list[i64]{}
    push(xs, 10)
    push(xs, 20)
    push(xs, 30)
    push(xs, 40)
    let sl = xs[1..3]
    assert(sl.len == 2, "sl len")
    assert(sl[0] == 20, "sl0")
    assert(sl[1] == 30, "sl1")
    xs[1] = 21
    assert(sl[0] == 21, "zero copy")
    let sl2 = sl[1..2]
    assert(sl2.len == 1, "reslice len")
    assert(sl2[0] == 30, "reslice value")
    let head = xs[..2]
    assert(head.len == 2, "head len")
    assert(head[0] == 10, "head0")
    assert(head[1] == 21, "head1")
    let tail = xs[2..]
    assert(tail[0] == 30, "tail0")
    assert(tail[1] == 40, "tail1")
    let all = xs[..]
    assert(all.len == 4, "all len")
    assert(all[3] == 40, "all last")
    let empty = xs[2..2]
    assert(empty.len == 0, "empty slice")

    let bs = bytes("Az")
    let raw = bs[0..2]
    assert(raw.len == 2, "u8 len")
    assert(raw[0] == 65, "u8 A")
    assert(raw[1] == 122, "u8 z")
    bs[1] = 66
    assert(raw[1] == 66, "u8 zero copy")
}

fun inline_req(ok_flag: bool): i64 pre ok_flag {
    ret 42
}

fun param_named_result(result: i64): i64
    post result == 10
{
    ret result + 1
}

fun match_contract(x: option[i64]): option[i64]
    pre match x {
        some(v) => v > 0
        none => false
    }
    post match result {
        some(w) => w > 10
        none => false
    }
{
    ret match x {
        some(v) => some(v + 10)
        none => none
    }
}

test "contracts: inline pre, match bindings, and result param shadowing" {
    assert(inline_req(true) == 42, "inline pre")
    assert(param_named_result(10) == 11, "param named result not shadowed")
    assert(match_contract(some(5)) == some(15), "match bindings in pre/post")
}
"""

BAD_SRC = """fun bad(): void {
    let xs: list[i64] = list[i64]{}
    push(xs, 1)
    let sl = xs[0..1]
    sl[0] = 1
    sl.len = 2
    push(sl, 1)
    let eq = sl == sl
    let m: map[view[i64], i64] = map[view[i64], i64]{}
}
"""

REQ_FAIL = """fun boom(a: i64): i64
    pre a >= 0
{
    ret a
}

fun main(): void {
    let n = boom(0 - 1)
    print(str(n))
}
"""

ENS_FAIL = """fun boom(a: i64): i64
    post result > 10
{
    ret a
}

fun main(): void {
    let n = boom(1)
    print(str(n))
}
"""

ENS_TRY_FAIL = """fun fail_inner(): !i64 {
    err "boom"
}

fun wrap(): !i64
    post match result {
        ok(_) => true
        err(_) => false
    }
{
    let v = fail_inner()?
    ret v
}

fun main(): void {
    let r = wrap() ?? 0
    print("UNREACHABLE")
}
"""

LIST_OOB = """fun main(): void {
    let xs: list[i64] = list[i64]{}
    push(xs, 1)
    let sl = xs[0..2]
    print(str(sl.len))
}
"""

SLICE_OOB = """fun main(): void {
    let xs: list[i64] = list[i64]{}
    push(xs, 1)
    push(xs, 2)
    let sl = xs[0..2]
    let bad = sl[0..3]
    print(str(bad.len))
}
"""

INDEX_OOB = """fun main(): void {
    let xs: list[i64] = list[i64]{}
    push(xs, 1)
    let sl = xs[0..1]
    print(str(sl[1]))
}
"""

STR_OOB = """fun main(): void {
    let s = "ab"
    let t = s[0..3]
    print(t)
}
"""

GC_SRC = """fun make_view(): view[i64] {
    let xs: list[i64] = list[i64]{}
    let i = 0
    for i < 64 {
        push(xs, 1000 + i)
        i = i + 1
    }
    ret xs[8..16]
}

fun churn(): i64 {
    let i = 0
    let acc = 0
    for i < 20000 {
        let junk: list[i64] = list[i64]{}
        let j = 0
        for j < 48 {
            push(junk, i + j)
            j = j + 1
        }
        acc = acc + junk[47]
        i = i + 1
    }
    ret acc
}

fun main(): void {
    let sl = make_view()
    let n = churn()
    assert(sl.len == 8, "len")
    assert(sl[0] == 1008, "first")
    assert(sl[7] == 1015, "last")
    assert(n > 0, "churn")
    print("OK\\n")
}
"""

FN_SRC = r"""type Holder {
    cb: fun(i64): i64
}

fun add2(x: i64, y: i64): i64 {
    ret x + y
}

fun make_adder(k: i64): fun(i64): i64 {
    ret fun(x: i64): i64 {
        ret x + k
    }
}

fun apply(f: fun(i64, i64): i64, a: i64, b: i64): i64 {
    ret f(a, b)
}

fun parse_num(s: str): !i64 {
    if s == "no" {
        err "bad"
    }
    ret 3
}

test "snapshot ignores later assignment" {
    let k = 10
    let f = fun(x: i64): i64 {
        ret x + k
    }
    k = 99
    assert(f(1) == 11, "snapshot")
}

test "higher order and returned closure" {
    let add = fun(x: i64, y: i64): i64 {
        ret x + y
    }
    assert(apply(add, 20, 22) == 42, "apply")
    assert(apply(add2, 20, 22) == 42, "named fun")
    assert(make_adder(10)(32) == 42, "make_adder")
}

test "three level capture bubble" {
    let a = 1
    let f = fun(b: i64): i64 {
        let g = fun(c: i64): i64 {
            let h = fun(d: i64): i64 {
                ret a + b + c + d
            }
            ret h(4)
        }
        ret g(3)
    }
    assert(f(2) == 10, "nested")
}

test "six parameter closure abi" {
    let f = fun(a: u8, b: i64, c: i64, d: i64, e: i64, g: u8): i64 {
        ret a + b + c + d + e + g
    }
    assert(f(u8(300), 1, 1, 1, 1, u8(300)) == 92, "u8 trunc and stack args")
}

test "function values in containers" {
    let cbs: list[fun(i64): i64] = list[fun(i64): i64]{}
    push(cbs, fun(x: i64): i64 { ret x + 1 })
    assert(cbs[0](41) == 42, "list")
    let m: map[str, fun(i64, i64): i64] = map[str, fun(i64, i64): i64]{}
    m["add"] = fun(a: i64, b: i64): i64 { ret a + b }
    let got = m["add"]
    let n = match got {
        some(f) => f(20, 22)
        none => 0
    }
    assert(n == 42, "map")
    let maker = fun(): !fun(i64, i64): i64 { ret fun(a: i64, b: i64): i64 { ret a + b } }
    let rn = match maker() {
        ok(f) => f(20, 22)
        err(e) => str(e).len
    }
    assert(rn == 42, "result")
    let o: option[fun(i64): i64] = some(fun(x: i64): i64 { ret x + 1 })
    let on = match o {
        some(f) => f(41)
        none => 0
    }
    assert(on == 42, "option")
    let h = Holder { cb: fun(x: i64): i64 { ret x + 1 } }
    assert(h.cb(41) == 42, "field")
    let mk = fun(): i64[] {
        let xs: list[i64] = list[i64]{}
        push(xs, 42)
        ret xs
    }
    assert(mk()[0] == 42, "fun returns list")
    let f = fun(s: str): !i64 {
        let v = parse_num(s)?
        ret v + 1
    }
    assert((f("yes") ?? 0) == 4, "question")
}

fun main(): void {
}
"""

FN_LIB = """pub fun add(x: i64, y: i64): i64 {
    ret x + y
}

fun hidden(x: i64): i64 {
    ret x
}
"""

FN_PKG = """import "lib" as lib

test "cross package pub fun value" {
    let f = lib.add
    assert(f(20, 22) == 42, "pub fun")
}
"""

FN_PRIV = """import "lib" as lib

fun main(): void {
    let f = lib.hidden
    print(str(f(1)))
}
"""

FN_BAD = r"""extern "kernel32.dll" fun GetTickCount(): i64

fun missing(): void {
    let f = fun(): i64 {
        let x = 1
    }
}

fun cmp(a: fun(i64): i64, b: fun(i64): i64): bool {
    ret a == b
}

fun key(): void {
    let m: map[fun(i64): i64, i64] = map[fun(i64): i64, i64]{}
}

fun call_bad(): i64 {
    let x = 1
    ret x()
}

fun arity(): i64 {
    let f = fun(x: i64): i64 { ret x }
    ret f(1, 2)
}

fun cap(k: i64): i64 {
    let f = fun(): i64 {
        k = 2
        ret k
    }
    ret f()
}

fun use_main(): fun(): void {
    ret main
}

fun use_print(): fun(str): void {
    ret print
}

fun use_ext(): fun(): i64 {
    ret GetTickCount
}
"""

FN_GC = r"""fun make(): fun(): i64 {
    let xs: list[i64] = list[i64]{}
    push(xs, 42)
    push(xs, 7)
    let s = "hello"
    ret fun(): i64 {
        ret xs[0] + xs[1] + s.len
    }
}

fun churn(): i64 {
    let i = 0
    let acc = 0
    for i < 20000 {
        let junk: list[i64] = list[i64]{}
        let j = 0
        for j < 48 {
            push(junk, i + j)
            j = j + 1
        }
        acc = acc + junk[47]
        i = i + 1
    }
    ret acc
}

fun main(): void {
    let f = make()
    let n = churn()
    assert(f() == 54, "captured heap")
    assert(n > 0, "churn")
    print("OK\n")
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
        timeout=120,
    )


NARROW_BAD = r"""type Box { v: u8 }
enum Byte {
    B(u8)
    S { v: u8 }
}
fun take(x: u8): void {}
fun (b: Box) take(x: u8): void {}
fun bad_ret(n: i64): u8 { ret n }
fun bad(n: i64): void {
    let b: u8 = n
    b = n
    take(n)
    let f = take
    f(n)
    let box = Box { v: n }
    box.v = n
    box.take(n)
    let xs: list[u8] = list[u8]{}
    push(xs, n)
    xs[0] = n
    let m: map[u8, u8] = map[u8, u8]{}
    m[n] = n
    m[n]
}
"""

NARROW_TAGGED_BAD = r"""enum Byte {
    B(u8)
    S { v: u8 }
}
fun source(): !i64 { err 257 }
fun bad_try(): option[i64] { ret some(source()?) }
fun bad_err(n: i64): !u8 { ret n }
fun bad(n: i64): void {
    let a = Byte.B(n)
    let b = Byte.S { v: n }
    let c: option[u8] = some(n)
    let d: option[u8] = some(n)
    let low: u8 = 0 - 1
    let high: u8 = 256
    let hex: u8 = 0x100
    let mixed: u8 = match true {
        true => 0
        false => n
    }
    let wrong = u8(true)
    let arity = u8(1, 2)
}
"""

NARROW_OK = r"""fun take(x: u8): u8 { ret x }
test "lossless literals and explicit conversions" {
    let low: u8 = 0
    let high: u8 = 255
    let hex: u8 = 0xFF
    let ch: u8 = 'A'
    let n = 257
    let b = u8(n)
    let widened: i64 = b
    assert(low == 0 && high == 255 && hex == 255 && ch == 65, "literal boundaries")
    assert(b == 1 && widened == 1 && i64(b) == 1, "explicit narrowing and widening")
    assert(u8(0 - 1) == 255 && u8(256) == 0, "explicit low eight bits")
    assert(take(u8(n)) == 1 && take(255) == 255, "calls")
    let xs: list[u8] = list[u8]{}
    push(xs, u8(n))
    xs[0] = u8(258)
    assert(xs[0] == 2, "list")
    let m: map[u8, u8] = map[u8, u8]{}
    m[u8(n)] = u8(258)
    assert(m[1] == some(2), "map")
    let f = fun(x: u8): u8 { ret x }
    assert(f(u8(n)) == 1, "indirect call")
}
"""


NEW_IDENTIFIER_OK = r"""type Box { new: i64 }
fun replace(old: str, new: str): str {
    ret new
}
fun new(x: i64): Box {
    ret Box { new: x }
}
test "new is an ordinary identifier" {
    let b = new(42)
    assert(b.new == 42)
    assert(replace("a", "b") == "b")
    let new = 7
    assert(new == 7)
}
"""


LIST_FILL_OK = r"""test "list_fill initializes i64, u8, option, and empty lists safely" {
    let nums = list_fill(4, 7)
    assert(nums.len == 4 && nums[0] == 7 && nums[3] == 7, "i64 fill")
    let raw = list_fill(4, u8(65))
    assert(raw.len == 4 && raw[0] == 65 && raw[3] == 65, "u8 fill")
    let opts: list[option[i64]] = list_fill(3, none)
    assert(opts.len == 3 && opts[0] == none && opts[2] == none, "option fill")
    opts[1] = some(42)
    assert(opts[1] == some(42), "option fill mutable")
    let empty = list_fill(0, "hi")
    assert(empty.len == 0, "zero-length fill")
    let bytes_ctx: list[u8] = list_fill(2, 255)
    assert(bytes_ctx[0] == 255 && bytes_ctx[1] == 255, "contextual u8 literal fill")
}
"""

LIST_FILL_BAD = r"""fun nope(): void {}
fun bad(n: i64): void {
    let a = list_fill(4)
    let b = list_fill("x", 0)
    let c = list_fill(4, nope())
    let d: list[u8] = list_fill(4, n)
}
"""

LIST_FILL_NEG = r"""fun main(): void {
    let xs = list_fill(-1, 0)
    print(str(xs.len))
}
"""


def expect_codes(compiler: Path, cwd: Path, name: str, source: str, expected: list[str]) -> bool:
    path = cwd / name
    path.write_text(source, encoding="utf-8", newline="\n")
    res = run_qi(compiler, cwd, "check", "--error-format=json", name)
    if res.returncode == 0:
        print(f"  FAIL  {name}: check unexpectedly passed")
        return False
    try:
        codes = [d["code"] for d in json.loads(res.stdout)]
    except json.JSONDecodeError:
        print(f"  FAIL  {name}: expected JSON diagnostics, got:\n{res.stdout}\n{res.stderr}")
        return False
    if codes != expected:
        print(f"  FAIL  {name}: expected {expected}, got {codes}\n{res.stdout}")
        return False
    print(f"  PASS  {name} ({', '.join(codes)})")
    return True


def expect_run(compiler: Path, cwd: Path, name: str, source: str, rc: int, needle: str) -> bool:
    path = cwd / name
    path.write_text(source, encoding="utf-8", newline="\n")
    exe = cwd / (name + ("" if sys.platform.startswith("linux") else ".exe"))
    res = run_qi(compiler, cwd, "build", "-o", str(exe), name)
    if res.returncode != 0:
        print(f"  FAIL  {name}: build failed:\n{res.stdout}\n{res.stderr}")
        return False
    run = subprocess.run([str(exe)], cwd=cwd, capture_output=True, text=True, timeout=60)
    out = run.stdout + run.stderr
    if run.returncode != rc or (needle != "" and needle not in out):
        print(f"  FAIL  {name}: rc={run.returncode} expected {rc}, out={out!r}")
        return False
    print(f"  PASS  {name} (rc={rc})")
    return True


def main() -> int:
    compiler = dopant_runner.compiler_path()
    is_linux = sys.platform.startswith("linux")
    cross = "windows" if is_linux else "linux"
    magic = b"MZ" if is_linux else b"\x7fELF"
    failed = False

    logic = LOGIC_SRC

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        logic_path = work / "logic.dp"
        logic_path.write_text(logic, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "logic.dp")
        if res.returncode != 0 or "4 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  logic.dp:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print("  PASS  logic.dp (4 tests)")

        cross_out = work / "logic_cross"
        res = run_qi(compiler, work, "build", "--target", cross, "-o", str(cross_out), "logic.dp")
        if res.returncode != 0 or not cross_out.is_file() or not cross_out.read_bytes().startswith(magic):
            print(f"  FAIL  logic cross-build ({cross}):\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print(f"  PASS  logic cross-build ({cross})")

        if not expect_codes(compiler, work, "bad.dp", BAD_SRC, ["E0317", "E0317", "E0312", "E0313", "E0316", "E0316"]):
            failed = True
        if not expect_codes(compiler, work, "narrow_bad.dp", NARROW_BAD, ["E0305", "E0304", "E0304", "E0311", "E0311", "E0304", "E0304", "E0311", "E0312", "E0304", "E0310", "E0304", "E0310"]):
            failed = True
        if not expect_codes(compiler, work, "narrow_tagged_bad.dp", NARROW_TAGGED_BAD, ["E0406", "E0305", "E0304", "E0304", "E0304", "E0304", "E0304", "E0304", "E0304", "E0304", "E0312", "E0312"]):
            failed = True
        (work / "narrow_ok.dp").write_text(NARROW_OK, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "narrow_ok.dp")
        if res.returncode != 0 or "1 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  narrow_ok.dp:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print("  PASS  explicit integer conversions and lossless literals")
        if not expect_run(compiler, work, "req.dp", REQ_FAIL, 1, "CONTRACT VIOLATION (pre) (req.dp:2): in 'boom'"):
            failed = True
        if not expect_run(compiler, work, "ens.dp", ENS_FAIL, 1, "CONTRACT VIOLATION (post) (ens.dp:2): in 'boom'"):
            failed = True
        if not expect_run(compiler, work, "ens_try.dp", ENS_TRY_FAIL, 1, "CONTRACT VIOLATION (post) (ens_try.dp:6): in 'wrap'"):
            failed = True
        if not expect_run(compiler, work, "list_oob.dp", LIST_OOB, 1, "RUNTIME ERROR: list slice out of bounds"):
            failed = True
        if not expect_run(compiler, work, "slice_oob.dp", SLICE_OOB, 1, "RUNTIME ERROR: view range out of bounds"):
            failed = True
        if not expect_run(compiler, work, "index_oob.dp", INDEX_OOB, 1, "RUNTIME ERROR: view index out of bounds"):
            failed = True
        if not expect_run(compiler, work, "str_oob.dp", STR_OOB, 1, ""):
            failed = True

        fn_path = work / "fn.dp"
        fn_path.write_text(FN_SRC, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "fn.dp")
        if res.returncode != 0 or "5 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  fn.dp:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print("  PASS  fn.dp (5 tests)")
        fn_cross = work / "fn_cross"
        res = run_qi(compiler, work, "build", "--target", cross, "-o", str(fn_cross), "fn.dp")
        if res.returncode != 0 or not fn_cross.is_file() or not fn_cross.read_bytes().startswith(magic):
            print(f"  FAIL  fn cross-build ({cross}):\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print(f"  PASS  fn cross-build ({cross})")

        pkg = work / "fnpkg"
        (pkg / "lib").mkdir(parents=True)
        (pkg / "lib" / "math.dp").write_text(FN_LIB, encoding="utf-8", newline="\n")
        (pkg / "use.dp").write_text(FN_PKG, encoding="utf-8", newline="\n")
        res = run_qi(compiler, pkg, "test", ".")
        if res.returncode != 0 or "1 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  cross-package fun value:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print("  PASS  cross-package pub fun value")

        priv = work / "privpkg"
        (priv / "lib").mkdir(parents=True)
        (priv / "lib" / "math.dp").write_text(FN_LIB, encoding="utf-8", newline="\n")
        (priv / "main.dp").write_text(FN_PRIV, encoding="utf-8", newline="\n")
        res = run_qi(compiler, priv, "check", "--error-format=json", ".")
        priv_codes = []
        if res.stdout.strip().startswith("["):
            try:
                priv_codes = [d["code"] for d in json.loads(res.stdout)]
            except json.JSONDecodeError:
                priv_codes = []
        if res.returncode == 0 or priv_codes != ["E0504"]:
            print(f"  FAIL  private fun value: codes={priv_codes}\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print("  PASS  private fun value (E0504)")

        if not expect_codes(
            compiler,
            work,
            "fn_bad.dp",
            FN_BAD,
            ["E0205", "E0313", "E0316", "E0316", "E0311", "E0311", "E0317", "E0311", "E0311", "E0311"],
        ):
            failed = True

        gc_fn = work / "fn_gc.dp"
        gc_fn.write_text(FN_GC, encoding="utf-8", newline="\n")
        gc_fn_exe = work / ("fn_gc" if is_linux else "fn_gc.exe")
        res = run_qi(compiler, work, "build", "-o", str(gc_fn_exe), "fn_gc.dp")
        if res.returncode != 0:
            print(f"  FAIL  fn_gc build:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            run = subprocess.run([str(gc_fn_exe)], cwd=work, capture_output=True, text=True, timeout=120)
            if run.returncode != 0 or "OK" not in run.stdout:
                print(f"  FAIL  fn_gc runtime rc={run.returncode} out={run.stdout!r} err={run.stderr!r}")
                failed = True
            else:
                print("  PASS  closure capture survives GC")
            gc_fn_cross = work / "fn_gc_cross"
            res = run_qi(compiler, work, "build", "--target", cross, "-o", str(gc_fn_cross), "fn_gc.dp")
            if res.returncode != 0 or not gc_fn_cross.read_bytes().startswith(magic):
                print(f"  FAIL  fn_gc cross-build ({cross}):\n{res.stdout}\n{res.stderr}")
                failed = True
            else:
                print(f"  PASS  fn_gc cross-build ({cross})")

        gc_path = work / "gc_view.dp"
        gc_path.write_text(GC_SRC, encoding="utf-8", newline="\n")
        gc_exe = work / ("gc_view" if is_linux else "gc_view.exe")
        res = run_qi(compiler, work, "build", "-o", str(gc_exe), "gc_view.dp")
        if res.returncode != 0:
            print(f"  FAIL  gc_view build:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            run = subprocess.run([str(gc_exe)], cwd=work, capture_output=True, text=True, timeout=120)
            if run.returncode != 0 or "OK" not in run.stdout:
                print(f"  FAIL  gc_view runtime rc={run.returncode} out={run.stdout!r} err={run.stderr!r}")
                failed = True
            else:
                print("  PASS  slice backing survives GC")
            gc_cross = work / "gc_cross"
            res = run_qi(compiler, work, "build", "--target", cross, "-o", str(gc_cross), "gc_view.dp")
            if res.returncode != 0 or not gc_cross.read_bytes().startswith(magic):
                print(f"  FAIL  gc_view cross-build ({cross}):\n{res.stdout}\n{res.stderr}")
                failed = True
            else:
                print(f"  PASS  gc_view cross-build ({cross})")

        (work / "new_identifier.dp").write_text(NEW_IDENTIFIER_OK, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "new_identifier.dp")
        if res.returncode != 0 or "1 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  new_identifier.dp:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print("  PASS  new is an ordinary identifier")
        for i, expr in enumerate(("new Box", "new i64[]", "new i64[4]", "new list[i64]")):
            name = f"old_allocation_{i}.dp"
            (work / name).write_text(f"type Box {{ x: i64 }}\nfun bad() {{ let a = {expr} }}\n", encoding="utf-8")
            res = run_qi(compiler, work, "check", "--error-format=json", name)
            if res.returncode == 0 or any(d["code"] == "E0114" for d in json.loads(res.stdout)):
                print(f"  FAIL  obsolete allocation {name}: {res.stdout}")
                failed = True
        if not expect_codes(compiler, work, "list_fill_bad.dp", LIST_FILL_BAD, ["E0312", "E0312", "E0312", "E0304"]):
            failed = True
        (work / "list_fill_ok.dp").write_text(LIST_FILL_OK, encoding="utf-8", newline="\n")
        res = run_qi(compiler, work, "test", "list_fill_ok.dp")
        if res.returncode != 0 or "1 passed, 0 failed" not in res.stdout:
            print(f"  FAIL  list_fill_ok.dp:\n{res.stdout}\n{res.stderr}")
            failed = True
        else:
            print("  PASS  list_fill initializes i64/u8/option/empty lists")
        if not expect_run(compiler, work, "list_fill_neg.dp", LIST_FILL_NEG, 1, ""):
            failed = True

    if failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
