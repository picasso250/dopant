"""Native advisory clone lint; strict check behavior unchanged."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dopant_runner import compiler_path
ROOT = Path(__file__).resolve().parents[2]
COMPILER = compiler_path()


def run(*args):
    return subprocess.run([str(COMPILER), *map(str,args)], cwd=ROOT, capture_output=True, text=True, encoding="utf8", timeout=30)


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    source = root / "main.dp"
    source.write_text('''fun original(x: i64): i64 {
    let n = x * 2
    ret n + x
}
fun renamed(a: i64): i64 {
    # Identical structure despite renamed bindings and comment.
    let z = a * 2
    ret z + a
}
fun distinct(a: i64): i64 {
    let z = a * 3
    ret z + a
}
fun different_binding(a: i64): i64 {
    let z = a * 2
    ret z + z
}
fun different_type(a: f64): f64 {
    let z = a * 2.0
    ret z + a
}
fun constant_a(): i64 { ret 1 }
fun constant_b(): i64 { ret 1 }
fun callee_a(x: i64): i64 { ret x + 1 }
fun callee_b(x: i64): i64 { ret x + 2 }
fun call_a(x: i64): i64 {
    let y = callee_a(x)
    ret y * 2
}
fun call_b(x: i64): i64 {
    let y = callee_b(x)
    ret y * 2
}
fun contract_a(x: i64): i64 pre x > 0 {
    let y = x + 3
    ret y * 2
}
fun contract_b(x: i64): i64 pre x >= 0 {
    let y = x + 3
    ret y * 2
}
fun main(): void {}
''', encoding="utf8")
    for target in ("windows", "linux"):
        r = run("lint", "--target", target, "--error-format=json", source)
        assert r.returncode == 0, (r.stdout,r.stderr)
        warnings = json.loads(r.stdout)
        assert len(warnings) == 1, warnings
        assert warnings[0]["code"] == "W1001" and warnings[0]["severity"] == "warning", warnings
        assert "renamed" in warnings[0]["message"] and "original" in warnings[0]["message"], warnings
        assert run("lint", "--target", target, "--error-format=json", source).stdout == r.stdout
        check = run("check", "--target", target, "--error-format=json", source)
        assert check.returncode == 0 and json.loads(check.stdout) == [], check.stdout
    result = run("lint", source)
    assert result.returncode == 0 and "warning[W1001]" in result.stdout, result.stdout
    source.write_text("fun broken(): i64 { ret missing }\n", encoding="utf8")
    result = run("lint", "--error-format=json", source)
    assert result.returncode != 0 and any(x["severity"] == "error" for x in json.loads(result.stdout)), result.stdout
    source.write_text("fun unique(): i64 { ret 42 }\n", encoding="utf8")
    result = run("lint", source)
    assert result.returncode == 0 and result.stdout.strip() == "OK", result.stdout
print("PASS lint: alpha-equivalent bodies, distinct literals/types/bindings/callees/contracts, small wrappers skipped, advisory JSON/text, strict errors, both targets")


with tempfile.TemporaryDirectory() as temp:
    source = Path(temp) / "near.dp"
    source.write_text('''fun base(x: i64): i64 {
    let a = (x + 1) * (x + 2)
    let b = (a + x) * (a - 3)
    let c = (b + a) * (b - x)
    let d = (c + b) * (c - a)
    ret d + 1
}
fun changed(input: i64): i64 {
    let w = (input + 1) * (input + 2)
    let q = (w + input) * (w - 3)
    let r = (q + w) * (q - input)
    let s = (r + q) * (r - w)
    ret s + 2
}
fun short_a(x: i64): i64 {
    let a = x + 1
    let b = a + 2
    ret b + 3
}
fun short_b(x: i64): i64 {
    let a = x + 1
    let b = a + 2
    ret b + 4
}
fun main(): void {}
''', encoding="utf8")
    for target in ("windows", "linux"):
        normal = run("lint", "--exact-only", "--target", target, "--error-format=json", source)
        assert normal.returncode == 0 and json.loads(normal.stdout) == [], normal.stdout
        near = run("lint", "--target", target, "--error-format=json", source)
        assert near.returncode == 0, near.stdout + near.stderr
        warnings = json.loads(near.stdout)
        assert len(warnings) == 1, warnings
        assert warnings[0]["code"] == "W1002" and "4 consecutive statements" in warnings[0]["message"], warnings
        assert "base" in warnings[0]["message"] and "changed" in warnings[0]["message"], warnings
        assert warnings[0]["severity"] == "warning" and warnings[0]["line"] == 9, warnings
        assert run("lint", "--target", target, "--error-format=json", source).stdout == near.stdout
    assert run("check", "--exact-only", source).returncode != 0
    text = source.read_text(encoding="utf8")
    source.write_text(text.replace("ret s + 2", "ret s + 1"), encoding="utf8")
    exact = run("lint", "--error-format=json", source)
    assert exact.returncode == 0 and [w["code"] for w in json.loads(exact.stdout)] == ["W1001"], exact.stdout
print("PASS lint: default near detection, exact-only opt-out, substantial common block, renamed bindings, short boilerplate ignored, exact warning not repeated, deterministic both targets")
