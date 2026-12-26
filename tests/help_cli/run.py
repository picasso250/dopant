#!/usr/bin/env python3
"""CLI help must be successful, discoverable and side-effect free."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant")


def main():
    commands = {
        "build": ("-o FILE", "--subsystem", "--asm-only"),
        "run": ("-- ARGS", "host"),
        "check": ("compilation unit", "--error-format"),
        "test": ("--filter", "--emit-only"),
        "fmt": ("--stdout", "--check"),
        "doc": ("builtin", "std/<package>", "independently"),
        "lint": ("--exact-only", "advisory"),
        "fetch": ("dopant.json", "--pkg-cache"),
    }
    with tempfile.TemporaryDirectory(prefix="qi-help-") as tmp:
        work = Path(tmp)

        def call(*args):
            return subprocess.run([str(QI), *args], cwd=work, capture_output=True,
                                  text=True, encoding="utf8", timeout=30)

        def success(*args):
            result = call(*args)
            assert result.returncode == 0 and not result.stderr, result
            return result.stdout

        root = success("--help")
        assert root == success("-h") == success("help") == success()
        for command, expected in commands.items():
            assert command in root
            help_text = success(command, "--help")
            assert help_text.startswith("usage: dopant " + command)
            if command in ("build", "run", "check", "test", "doc", "lint"):
                assert any(line.startswith("  --std-root ") for line in help_text.splitlines()), help_text
            assert all(item in help_text for item in expected), help_text
            assert help_text == success(command, "-h") == success("help", command)
            assert help_text == success(command, "--std-root", "missing", "--help")
        assert not list(work.iterdir()), list(work.iterdir())
        for args in [("help", "bogus"), ("doc", "--bogus"), ("doc",)]:
            result = call(*args)
            assert result.returncode != 0, result
        source = work / "probe.dp"
        source.write_text('import "std/os"' + chr(10) +
                          'fun main() { for a in os.args()[1..] { println(a) } }' + chr(10),
                          encoding="utf8")
        assert success("run", str(source), "--", "--help", "-h").splitlines() == ["--help", "-h"]
        source.write_text('test "--help" { assert(true) }' + chr(10), encoding="utf8")
        assert "1 passed, 0 failed" in success("test", "--filter", "--help", str(source))
        assert list(work.iterdir()) == [source], list(work.iterdir())
    print("PASS root and eight subcommand help screens, aliases, no side effects, run argument passthrough")


if __name__ == "__main__":
    main()
