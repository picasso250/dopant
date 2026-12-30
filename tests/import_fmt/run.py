#!/usr/bin/env python3
"""Late file-scope imports: accepted by parser, hoisted by fmt without changing behavior."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "build" / ("dopant" if sys.platform.startswith("linux") else "dopant.exe")
COMPILER = Path(os.environ.get("DOPANT_TEST_COMPILER", str(DEFAULT))).resolve()


def qi(work: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(COMPILER), *args],
        cwd=work,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def expect(ok: bool, description: str, detail: str = "") -> None:
    if not ok:
        raise AssertionError(f"{description}: {detail}")
    print(f"PASS {description}")


def fmt(work: Path, name: str) -> str:
    result = qi(work, "fmt", "--stdout", name)
    expect(result.returncode == 0, f"format {name}", result.stdout + result.stderr)
    return result.stdout


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="qi-import-fmt-") as tmp:
        work = Path(tmp)
        (work / "lib" / "widget").mkdir(parents=True)
        (work / "lib" / "widget" / "widget.dp").write_text(
            "pub fun answer(): i64 { ret 7 }\n", encoding="utf-8"
        )

        # Compiler accepts an import appearing after the function using it.
        before = (
            "fun main(): void {\n"
            "    print(str(widget.answer()))\n"
            "}\n\n"
            'import "lib/widget" # dependency discovered late\n'
        )
        source = work / "app.dp"
        source.write_text(before, encoding="utf-8")
        checked = qi(work, "check", source.name)
        expect(checked.returncode == 0, "late import compiles", checked.stdout + checked.stderr)
        expected = (
            'import "lib/widget"  # dependency discovered late\n\n'
            "fun main(): void {\n"
            "    print(str(widget.answer()))\n"
            "}\n"
        )
        actual = fmt(work, source.name)
        expect(actual == expected, "move late import with inline comment", repr(actual))
        source.write_text(actual, encoding="utf-8")
        expect(fmt(work, source.name) == actual, "late import formatting is idempotent")
        checked = qi(work, "check", source.name)
        expect(checked.returncode == 0, "formatted import compiles", checked.stdout + checked.stderr)

        # Runtime behavior must match when imports move.
        source.write_text(before, encoding="utf-8")
        exe = work / ("before.exe" if os.name == "nt" else "before")
        result = qi(work, "build", "-o", str(exe), source.name)
        expect(result.returncode == 0, "build before relocation", result.stdout + result.stderr)
        stdout_before = subprocess.check_output([str(exe)], text=True).strip()
        source.write_text(actual, encoding="utf-8")
        result = qi(work, "build", "-o", str(exe), source.name)
        expect(result.returncode == 0, "build after relocation", result.stdout + result.stderr)
        stdout_after = subprocess.check_output([str(exe)], text=True).strip()
        expect(stdout_before == stdout_after == "7", "before/after runtime behavior identical")

        # Preserve file banner and attached comment blocks. Original import order
        # remains stable; do not sort imports or change explicit aliases.
        source.write_text(
            "# Copyright 2026\n# Preserve banner\n\n"
            'import "std/flag"\n\n'
            "fun noop(): void {\n"
            '    print("import \\"std/net\\" is text")\n'
            "}\n\n"
            "# OS import belongs with this comment\n"
            'import "std/os" as env # alias note\n\n'
            "# FFI import belongs with this comment\n"
            'import "std/ffi"\n',
            encoding="utf-8",
        )
        expected = (
            "# Copyright 2026\n# Preserve banner\n\n"
            'import "std/flag"\n'
            "# OS import belongs with this comment\n"
            'import "std/os" as env  # alias note\n'
            "# FFI import belongs with this comment\n"
            'import "std/ffi"\n\n'
            "fun noop(): void {\n"
            '    print("import \\"std/net\\" is text")\n'
            "}\n"
        )
        got = fmt(work, source.name)
        expect(got == expected, "header, aliases, comments and import order", repr(got))
        source.write_text(got, encoding="utf-8")
        expect(fmt(work, source.name) == got, "commented imports reach a fixed point")
        expect(qi(work, "check", "--std-root", str(ROOT / "std"), source.name).returncode == 0,
               "commented imports typecheck")

        # A comment directly above the first declaration documents that
        # declaration, not the file: inserting imports must not detach it.
        source.write_text(
            '# Documentation for main\nfun main(): void {\n    print("ok")\n}\n'
            'import "std/os"\n', encoding="utf-8"
        )
        expected = (
            'import "std/os"\n\n# Documentation for main\n'
            'fun main(): void {\n    print("ok")\n}\n'
        )
        expect(fmt(work, source.name) == expected, "first declaration docs stay attached")

        # Already canonical files are left untouched; no global format churn.
        original = '# File header\nimport "std/os"\n\nfun main(): void {\n    print("ok")\n}\n'
        source.write_text(original, encoding="utf-8")
        expect(fmt(work, source.name) == original, "canonical imports untouched")

        # CRLF normalisation + actual in-place rewrite and --check behavior.
        source.write_bytes(before.replace("\n", "\r\n").encode("utf-8"))
        expect(qi(work, "fmt", "--check", source.name).returncode != 0,
               "check detects late import")
        expect(qi(work, "fmt", source.name).returncode == 0, "in-place hoisting")
        expect(source.read_bytes() == actual.encode("utf-8"), "in-place result")
        expect(qi(work, "fmt", "--check", source.name).returncode == 0,
               "check passes after formatting")

        continuation = ("fun main() {\n    let a = false ||  # keep\n"
                        "        # reason\n        true &&\n        1 + 2 == 3\n    assert(a)\n}\n")
        source.write_text(continuation.replace("        ", ""), encoding="utf-8")
        expect(fmt(work, source.name) == continuation, "indent after operators through comments")
        source.write_text(continuation, encoding="utf-8")
        expect(fmt(work, source.name) == continuation, "stable continuation indent")

        # Invalid nested import must remain a syntax error, not be relocated.
        source.write_text(
            'fun main(): void {\n    import "std/os"\n}\n', encoding="utf-8"
        )
        result = qi(work, "fmt", "--stdout", source.name)
        expect(result.returncode != 0, "invalid nested import is not silently fixed")

    print("PASS late-import formatter suite")


if __name__ == "__main__":
    main()
