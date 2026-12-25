#!/usr/bin/env python3
# Build reproducible standalone distribution archives from verified Dopant.
from __future__ import annotations

import gzip
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

from build import ROOT, BUILD, EXE_EXT, HOST_TARGET, STAGE2_SOURCES


def git_bytes(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main() -> None:
    if git_bytes("status", "--porcelain"):
        raise SystemExit("Release requires a clean tracked source tree")
    subprocess.run([sys.executable, "verify.py", "--cold"], cwd=ROOT, check=True)
    compiler = BUILD / ("dopant" + EXE_EXT)
    dest = BUILD / "release"
    dest.mkdir(parents=True, exist_ok=True)
    files = {name: git_bytes("show", "HEAD:" + name)
             for name in git_bytes("ls-files", "std").decode().splitlines()}
    for source, name in [("SKILL.md", "SKILL.md"),
                         ("docs/AI_SPEC.md", "AI_SPEC.md"),
                         ("docs/UNSAFE_FFI.md", "docs/UNSAFE_FFI.md"),
                         ("LICENSE", "LICENSE")]:
        files[name] = git_bytes("show", "HEAD:" + source)
    outputs = []
    for target in ("windows", "linux"):
        name = "dopant.exe" if target == "windows" else "dopant"
        if target == HOST_TARGET:
            executable = compiler.read_bytes()
        else:
            cross = dest / (target + "-" + name)
            subprocess.run([str(compiler), "build", "--target", target,
                            "-o", str(cross), *STAGE2_SOURCES], cwd=ROOT, check=True)
            executable = cross.read_bytes()
            cross.unlink()
        if not executable.startswith(b"MZ" if target == "windows" else bytes([127])+b"ELF"):
            raise RuntimeError("wrong binary format")
        contents = {name: executable, **files}
        if target == "windows":
            path = dest / "dopant-windows-amd64.zip"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED,
                                 compresslevel=9) as archive:
                for relative, data in sorted(contents.items()):
                    entry = zipfile.ZipInfo(relative, (1980, 1, 1, 0, 0, 0))
                    entry.create_system = 3
                    entry.external_attr = (0o100755 if relative == name else 0o100644) << 16
                    archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED,
                                     compresslevel=9)
        else:
            path = dest / "dopant-linux-amd64.tar.gz"
            with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb",
                         fileobj=raw, mtime=0, compresslevel=9) as gz:
                with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                    for relative, data in sorted(contents.items()):
                        entry = tarfile.TarInfo(relative)
                        entry.size = len(data)
                        entry.mode = 0o755 if relative == name else 0o644
                        archive.addfile(entry, io.BytesIO(data))
        outputs.append(path)
        print(f"{path.name}: {path.stat().st_size:,} bytes")
    checksums = "".join(hashlib.sha256(path.read_bytes()).hexdigest()
                         + "  " + path.name + chr(10) for path in sorted(outputs))
    (dest / "SHA256SUMS").write_bytes(checksums.encode("ascii"))
    print(checksums, end="")


if __name__ == "__main__":
    main()
