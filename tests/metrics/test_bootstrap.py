"""Check live-seed bootstrap report and cache integrity."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import subprocess
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]

def test_fallback():
    """Exercise failure control flow without spending three more cold builds."""
    import build
    for case in ("compile_error", "converge", "mismatch", "cold_error", "forced_cold"):
        with tempfile.TemporaryDirectory() as td, patch.object(build, "BUILD", Path(td)):
            directory = Path(td)
            # Report paths are relative to ROOT, so use this isolated root.
            with patch.object(build, "ROOT", directory):
                final = directory / ("dopant" + build.EXE_EXT)
                final.write_bytes(b"previous")
                build.atomic_json(directory/"cache/native.json",
                                  {"target":build.HOST_TARGET,"sha256":build.sha256_file(final)})
                calls = []
                def compile_native(compiler, output, sources):
                    calls.append(compiler)
                    if compiler == final and case in ("compile_error", "cold_error"):
                        raise subprocess.CalledProcessError(7, [str(compiler)])
                    output.parent.mkdir(parents=True, exist_ok=True)
                    if case == "mismatch" and len(calls) <= 3:
                        # Diverging native generations: Gen 1, Gen 2, Gen 3 all differ.
                        output.write_bytes(f"diverging-{len(calls)}".encode("utf8"))
                    else:
                        output.write_bytes(b"old-generation" if compiler == final else b"new-generation")
                    return 0.01
                def python_seed(args, **kwargs):
                    if case == "cold_error":
                        raise subprocess.CalledProcessError(8, args)
                    Path(args[args.index("-o")+1]).write_bytes(b"new-generation")
                with patch.object(build,"compile_self",side_effect=compile_native), patch.object(build.subprocess,"run",side_effect=python_seed) as run:
                    if case == "cold_error":
                        try:
                            build.bootstrap()
                        except subprocess.CalledProcessError:
                            pass
                        else:
                            raise AssertionError("failed cold build accepted")
                        assert final.read_bytes() == b"previous"
                        assert not (directory/"metrics/bootstrap.json").exists()
                        assert run.call_count == 1
                    elif case == "converge":
                        build.bootstrap()
                        assert final.read_bytes() == b"new-generation"
                        report=json.loads((directory/"metrics/bootstrap.json").read_text("utf8"))
                        assert report["mode"]=="native"
                        assert len(calls) == 3 and run.call_count == 0
                    else:
                        build.bootstrap(cold=case=="forced_cold")
                        assert final.read_bytes() == b"new-generation"
                        report=json.loads((directory/"metrics/bootstrap.json").read_text("utf8"))
                        assert report["mode"]=="cold"
                        assert (final in calls) == (case!="forced_cold")
                        assert run.call_count == 1
    print("PASS fallback control flow: compile failure, gen2==gen3 convergence, divergence mismatch, forced cold, preserve previous on failure")


def main():
    data = json.loads((ROOT / "build/metrics/bootstrap.json").read_text("utf8"))
    assert data["schema"] == 4 and data["fixed_point"] in (None, True)
    assert data["phase_count"] == (3 if data["fixed_point"] else 2)
    assert data["mode"] in ("cold", "native")
    assert data["frozen_stages"] == data["bridge_commits"] == []
    stages = data["stages"]
    expected = {"stage2_gen1", "stage2_gen2", "stage2_final"}
    if data["fixed_point"]: expected.add("stage2_gen3")
    assert set(stages) == expected
    for name, stage in stages.items():
        raw = (ROOT / stage["binary"]).read_bytes()
        assert len(raw) == stage["bytes"] > 0
        assert hashlib.sha256(raw).hexdigest() == stage["sha256"]
    assert len({stage["sha256"] for stage in stages.values()}) == 1
    assert not any(s["cached"] for s in stages.values())
    assert data["failed_native_seconds"] >= 0
    sys.path.insert(0, str(ROOT))
    from build import reusable_native
    compiler = ROOT / stages["stage2_final"]["binary"]
    assert reusable_native(compiler)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as td:
        modified = Path(td)/"seed"
        shutil.copyfile(compiler,modified)
        with modified.open("ab") as out: out.write(b"X")
        assert not reusable_native(modified)
        assert not reusable_native(Path(td)/"absent")
    print("PASS native bootstrap: byte-identical stages, validated metrics and cache")
    test_fallback()

if __name__ == "__main__": main()
