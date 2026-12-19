"""Rebuild with only source and Python: no Git, previous Qi, snapshots or PATH tools."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]

def main():
    with tempfile.TemporaryDirectory(prefix="qi-live-seed-", ignore_cleanup_errors=True) as td:
        dest = Path(td)
        for name in ("bootstrap","src","runtime","std","lib"):
            shutil.copytree(ROOT/name,dest/name,ignore=shutil.ignore_patterns("__pycache__","*.pyc","*.exe"))
        for name in ("build.py","verify.py"):
            shutil.copyfile(ROOT/name,dest/name)
        assert not any((dest/name).exists() for name in (".git","stage0","stage1","bridges","build"))
        env = dict(os.environ, PATH="")
        def run(*args):
            result = subprocess.run([sys.executable,*args],cwd=dest,env=env,capture_output=True,text=True,timeout=300)
            assert result.returncode == 0, (result.stdout,result.stderr)
            print(result.stdout)
            return json.loads((dest/"build/metrics/bootstrap.json").read_text("utf8"))
        report = run("verify.py","--cold")
        assert report["fixed_point"] and report["mode"] == "cold"
        assert len({s["sha256"] for s in report["stages"].values()}) == 1
        # Exercise the seed's diagnostic paths, not just successful compilation.
        compiler = dest / "build" / ("dopant.exe" if os.name == "nt" else "dopant")
        fixture = dest / "diagnostic.dp"
        duplicate = chr(10).join((
            "fun a(x: i64): i64 { let y = x * 2", " ret y + x }",
            "fun b(x: i64): i64 { let y = x * 2", " ret y + x }",
        ))
        cases = (
            ("check", "fun main() { println(missing) }", 1, "error"),
            ("lint", duplicate, 0, "warning"),
        )
        for command, source_text, expected_exit, severity in cases:
            fixture.write_text(source_text + chr(10), encoding="utf8")
            args = [command, "--error-format=json", str(fixture)]
            native = subprocess.run([str(compiler), *args], cwd=dest, env=env, capture_output=True, timeout=60)
            seed = subprocess.run([sys.executable, "bootstrap/seed.py", *args], cwd=dest, env=env, capture_output=True, timeout=60)
            banner, _, payload = seed.stdout.partition(bytes([10]))
            assert banner.startswith(b"translated "), seed.stdout
            assert native.returncode == seed.returncode == expected_exit, (native, seed)
            diagnostics = json.loads(native.stdout)
            assert diagnostics and all(d["severity"] == severity for d in diagnostics), diagnostics
            assert diagnostics == json.loads(payload), (native.stdout, seed.stdout)
        print("PASS native and seed diagnostic parity: errors and advisory warnings")
        # A new node kind must require an explicit decision in every total pass.
        # Mutate only the isolated checkout, and restore the sources afterwards.
        guardrails = (
            ("lexer.dp", "TokenKind", {"lexer.dp"}),
            ("codegen_core.dp", "TypeKind", {"codegen_core.dp"}),
            ("parser.dp", "StmtKind", {"parser.dp", "sema.dp", "ir.dp", "ast_walk.dp"}),
            ("parser.dp", "ExprKind", {"parser.dp", "sema_expr.dp", "ir.dp", "ast_walk.dp"}),
            ("ir.dp", "IrStmtKind", {"codegen.dp"}),
            ("ir.dp", "IrExprKind", {"codegen_expr.dp"}),
        )
        for filename, enum, expected_files in guardrails:
            source = dest / "src" / filename
            original_source = source.read_bytes()
            marker = ("enum " + enum + " {" + chr(10)).encode()
            assert original_source.count(marker) == 1
            source.write_bytes(original_source.replace(marker, marker + ("    FutureVariant" + chr(10)).encode(), 1))
            try:
                result = subprocess.run([str(compiler), "check", "--error-format=json", str(dest / "src")],
                                        cwd=dest, env=env, capture_output=True, timeout=60)
                assert result.returncode != 0, result
                diagnostics = json.loads(result.stdout)
                rejected = {Path(d["file"]).name for d in diagnostics
                            if d["code"] == "E0401" and enum + ".FutureVariant" in d["message"]}
                assert expected_files <= rejected, (enum, rejected, diagnostics)
            finally:
                source.write_bytes(original_source)
        print("PASS six kind enums require exhaustive handling across compiler passes")
        source = dest / "src/dopant.dp"
        old_bytes = source.read_bytes()
        marker = b"compile_ir_to_exe(ir,"
        assert marker in old_bytes
        source.write_bytes(old_bytes.replace(marker, b"compile_ir_to_exe(ast,", 1))
        try:
            result = subprocess.run([str(compiler), "check", "--error-format=json", str(dest / "src")],
                                    cwd=dest, env=env, capture_output=True, timeout=60)
            assert result.returncode != 0
            assert any(d["code"] == "E0311" and d["expected"] == "IrProgram"
                       and d["found"] == "AstProgram" for d in json.loads(result.stdout)), result.stdout
        finally:
            source.write_bytes(old_bytes)
        print("PASS AST cannot bypass the typed IR boundary")
        original = report["stages"]["stage2_final"]["sha256"]
        # Edit a string that is embedded in the native executable.
        source = dest/"src/dopant.dp"
        old = source.read_text("utf8")
        marker = 'doc: standard library directory not found:'
        assert old.count(marker) == 1
        source.write_text(old.replace(marker, 'doc: standard library directory missing:'),encoding="utf8")
        warm = run("verify.py")
        assert warm["mode"] == "native" and warm["fixed_point"]
        changed = warm["stages"]["stage2_final"]["sha256"]
        assert changed != original
        cold = run("verify.py","--cold")
        assert cold["mode"] == "cold" and cold["stages"]["stage2_final"]["sha256"] == changed
        print("PASS edited source: native warm build equals independent cold build")
    print("PASS source-only bootstrap: no old stages, Git, PATH tools or prebuilt compiler")

if __name__ == "__main__": main()
