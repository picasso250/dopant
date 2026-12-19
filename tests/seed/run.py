"""Regression tests for conservative seed translation optimizations."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("qi_seed", ROOT / "bootstrap/seed.py")
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)

SOURCE = """
type Box {
    data: i64
}
fun boxes(): Box[] { ret list[Box]{ Box { data: 42 } } }
fun literal_index(): i64 {
    let x = list[Box]{ Box { data: 42 } }[0]
    ret x.data
}
fun call_index(): i64 {
    let x = boxes()[0]
    ret x.data
}
fun loop_shadow(): i64 {
    let x = "outer"
    for x in boxes() {
        ret x.data
    }
    ret 0
}
fun match_shadow(): i64 {
    let x = "outer"
    let o: option[Box] = some(Box { data: 42 })
    match o {
        some(x) => { ret x.data }
        none => { ret 0 }
    }
}
fun alias_pointer(): str {
    let s = "abcd"
    let p = s.data
    p = p + 1
    ret __str_new(p, 2)
}
fun slice_param(s: str): str {
    ret __str_new(s.data + 1, s.len - 2)
}
fun length_with_effect(xs: u8[]): i64 {
    xs[0] = 90
    ret 2
}
fun slice_with_effect(): str {
    let xs: u8[] = list[u8]{ 65, 66, 67 }
    ret __str_new(xs.data + 0, length_with_effect(xs))
}
fun exact_literal(): i64 {
    let s = "abc"
    ret s.data[1]
}
"""
code = seed.Translate(ROOT / "tests/seed/probe.dp", SOURCE).translate()
env = seed.environment([])
exec(code, env)
for name in ("literal_index", "call_index", "loop_shadow", "match_shadow"):
    assert env[name]() == 42, name
assert env["alias_pointer"]() == b"bc"
assert env["slice_param"](seed.S(b"abcd")) == b"bc"
assert env["slice_with_effect"]() == b"ZB"
assert env["exact_literal"]() == 98
# Both elision and the allocation-free slice path must still be exercised.
assert "ptr_slice(" in code
assert ".data" not in code.split("def exact_literal", 1)[1]
assert "length_with_effect" in code.split("def slice_with_effect", 1)[1]
assert "ptr_slice(" not in code.split("def slice_with_effect", 1)[1].split("def exact_literal", 1)[0]
for a in range(-12, 13):
    for b in range(-12, 13):
        if b:
            expected = (abs(a) // abs(b)) * (-1 if (a < 0) != (b < 0) else 1)
            assert seed.div(a, b) == expected
            assert seed.mod(a, b) == a - expected * b
        else:
            try:
                seed.div(a, b)
            except ZeroDivisionError:
                pass
            else:
                raise AssertionError("zero division accepted")
print("PASS seed: complete expression inference, binding shadowing, slice fallback, signed arithmetic")
