#!/usr/bin/env python3
"""Regression tests for SemaSymbolTable and PkgLoader merge lookup sets."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
COMPILER = Path(
    os.environ.get(
        "DOPANT_TEST_COMPILER",
        ROOT / "build" / ("dopant.exe" if os.name == "nt" else "dopant"),
    )
)


def run_compiler(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(COMPILER), *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_large_symbol_table(root: Path) -> None:
    pkg = root / "large_pkg"
    pkg.mkdir()
    # Split across 4 files to exercise both PkgLoader merging and SemaSymbolTable.
    for shard in range(4):
        lines: list[str] = []
        base = shard * 100
        for i in range(base, base + 100):
            lines.append(f"let G_{i}: i64 = {i}")
            lines.append(f"type S_{i} {{ v: i64 }}")
            lines.append(f"fun (s: S_{i}) get(): i64 {{ ret s.v + {i} }}")
            lines.append(f"fun fn_{i}(x: i64): i64 {{ ret x + {i} }}")
        for i in range(shard * 25, (shard + 1) * 25):
            lines.append(f"enum E_{i} {{\n    A\n    B(i64)\n}}")
        (pkg / f"shard_{shard}.dp").write_text("\n".join(lines) + "\n", encoding="utf-8")

    (pkg / "main.dp").write_text(
        """fun main(): void {
    let a = S_0 { v: 1 }
    let b = S_399 { v: 2 }
    let e0 = E_0.B(10)
    let e99 = E_99.B(20)
    let total = a.get() + b.get() + fn_0(1) + fn_399(2) + G_0 + G_399
    match e0 {
        E_0.A => {}
        E_0.B(v) => { total = total + v }
    }
    match e99 {
        E_99.A => {}
        E_99.B(v) => { total = total + v }
    }
    print(f"LARGE_OK:{total}\\n")
}
""",
        encoding="utf-8",
    )
    res = run_compiler("run", "--std-root", "std", pkg)
    assert res.returncode == 0, res.stdout + res.stderr
    expected = (1 + 0) + (2 + 399) + (1 + 0) + (2 + 399) + 0 + 399 + 10 + 20
    assert f"LARGE_OK:{expected}" in res.stdout, res.stdout + res.stderr


def test_duplicate_declarations(root: Path) -> None:
    cases = [
        (
            "dup_struct",
            {"a.dp": "type Dup { x: i64 }\n", "b.dp": "type Dup { y: i64 }\nfun main(): void {}\n"},
            "E0201",
            "duplicate type",
        ),
        (
            "dup_enum",
            {"a.dp": "enum Dup { A }\n", "b.dp": "enum Dup { B }\nfun main(): void {}\n"},
            "E0201",
            "duplicate enum",
        ),
        (
            "dup_func",
            {"a.dp": "fun dup(): i64 { ret 1 }\n", "b.dp": "fun dup(): i64 { ret 2 }\nfun main(): void {}\n"},
            "E0201",
            "duplicate function",
        ),
        (
            "dup_method",
            {
                "a.dp": "type Box { x: i64 }\nfun (b: Box) val(): i64 { ret b.x }\n",
                "b.dp": "fun (b: Box) val(): i64 { ret b.x }\nfun main(): void {}\n",
            },
            "E0201",
            "duplicate method",
        ),
        (
            "dup_global",
            {
                "a.dp": "let DUP_G: i64 = 1\n",
                "b.dp": "let DUP_G: i64 = 2\nfun main(): void { let _ = DUP_G }\n",
            },
            "E0201",
            "duplicate or reserved global let name",
        ),
    ]
    for name, files, code, needle in cases:
        d = root / name
        d.mkdir()
        for fname, content in files.items():
            (d / fname).write_text(content, encoding="utf-8")
        res = run_compiler("check", "--std-root", "std", d)
        out = res.stdout + res.stderr
        assert res.returncode != 0 and code in out and needle in out, (name, out)

    # Duplicate import alias in same file
    imp_dir = root / "dup_import"
    imp_dir.mkdir()
    (imp_dir / "h1.dp").write_text("pub fun one(): i64 { ret 1 }\n", encoding="utf-8")
    (imp_dir / "h2.dp").write_text("pub fun two(): i64 { ret 2 }\n", encoding="utf-8")
    (imp_dir / "entry.dp").write_text(
        'import "./h1" as h\nimport "./h2" as h\nfun main(): void {}\n',
        encoding="utf-8",
    )
    res = run_compiler("check", "--std-root", "std", imp_dir / "entry.dp")
    out = res.stdout + res.stderr
    assert res.returncode != 0 and "E0503" in out and "duplicate import alias" in out, out


def test_ignored_main(root: Path) -> None:
    d = root / "ignored_main"
    d.mkdir()
    (d / "helper.dp").write_text(
        """pub fun answer(): i64 { ret 42 }
fun main(): void { print("WRONG_MAIN\\n") }
""",
        encoding="utf-8",
    )
    (d / "entry.dp").write_text(
        """import "./helper" as helper
fun main(): void {
    print(f"ENTRY_MAIN:{helper.answer()}\\n")
}
""",
        encoding="utf-8",
    )
    res = run_compiler("run", "--std-root", "std", d / "entry.dp")
    assert res.returncode == 0 and "ENTRY_MAIN:42" in res.stdout and "WRONG_MAIN" not in res.stdout, (
        res.stdout + res.stderr
    )

    # Entry file with NO main importing a module that has an ignored main must still fail E0204 on build.
    (d / "no_main.dp").write_text(
        """import "./helper" as helper
fun use_it(): i64 { ret helper.answer() }
""",
        encoding="utf-8",
    )
    out_bin = d / "no_main_out"
    res2 = run_compiler("build", "--std-root", "std", "-o", out_bin, d / "no_main.dp")
    out2 = res2.stdout + res2.stderr
    assert res2.returncode != 0 and "E0204" in out2 and "no 'main' function" in out2, out2


def test_extern_abi(root: Path) -> None:
    d = root / "extern_abi"
    d.mkdir()
    (d / "p1.dp").write_text(
        'extern "kernel32.dll" fun GetTickCount64(): i64\npub fun a(): i64 { ret GetTickCount64() }\n',
        encoding="utf-8",
    )
    (d / "p2_ok.dp").write_text(
        'extern "kernel32.dll" fun GetTickCount64(): i64\npub fun b(): i64 { ret GetTickCount64() }\n',
        encoding="utf-8",
    )
    (d / "p2_bad.dp").write_text(
        'extern "kernel32.dll" fun GetTickCount64(x: i64): i64\npub fun b(): i64 { ret GetTickCount64(1) }\n',
        encoding="utf-8",
    )
    (d / "ok.dp").write_text(
        'import "./p1" as p1\nimport "./p2_ok" as p2\nfun main(): void { let _ = p1.a() + p2.b() }\n',
        encoding="utf-8",
    )
    res_ok = run_compiler("check", "--target", "windows", "--std-root", "std", d / "ok.dp")
    assert res_ok.returncode == 0, res_ok.stdout + res_ok.stderr

    (d / "bad.dp").write_text(
        'import "./p1" as p1\nimport "./p2_bad" as p2\nfun main(): void { let _ = p1.a() + p2.b() }\n',
        encoding="utf-8",
    )
    res_bad = run_compiler("check", "--target", "windows", "--std-root", "std", d / "bad.dp")
    out_bad = res_bad.stdout + res_bad.stderr
    assert res_bad.returncode != 0 and "E0201" in out_bad and "conflicting extern ABI" in out_bad, out_bad


def test_generics_and_float_text(root: Path) -> None:
    d = root / "mono_float"
    d.mkdir()
    (d / "main.dp").write_text(
        """type Box[T] { val: T }
fun wrap[T](x: T): Box[T] {
    ret Box[T] { val: x }
}
fun unwrap_pair[A, B](a: A, b: B): Box[A] {
    let _ = wrap[B](b)
    ret wrap[A](a)
}
fun main(): void {
    let bi = unwrap_pair[i64, str](7, "hi")
    let f = parse_f64("2.5") ?? 0.0
    let s = str(f + 1.25)
    print(f"MONO_FLOAT_OK:{bi.val}:{s}\\n")
}
""",
        encoding="utf-8",
    )
    res = run_compiler("run", "--std-root", "std", d / "main.dp")
    assert res.returncode == 0 and "MONO_FLOAT_OK:7:3.75" in res.stdout, res.stdout + res.stderr


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="dopant-sema-symtab-") as td:
        root = Path(td)
        test_large_symbol_table(root)
        test_duplicate_declarations(root)
        test_ignored_main(root)
        test_extern_abi(root)
        test_generics_and_float_text(root)
    print(
        "PASS sema_symtab: large tables, duplicates, globals, ignored main, extern ABI, generics, link_float_text",
        flush=True,
    )


if __name__ == "__main__":
    main()
