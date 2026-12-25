"""Alternating high-resolution Windows benchmark, QueryPerformanceCounter vs Go time.Now."""
import pathlib, subprocess, statistics, hashlib, os, random
assert os.name == "nt", "QueryPerformanceCounter benchmark is Windows-only"
root = pathlib.Path(__file__).resolve().parents[2]
here = pathlib.Path(__file__).resolve().parent
base = root / "build" / "shani-bench"
base.mkdir(parents=True, exist_ok=True)
dp = base / "dopant_sha256_perf.exe"
go = base / "go_sha256.exe"
subprocess.run(["go", "build", "-o", str(go), str(here / "go_reference.go")], check=True)
subprocess.run([str(root / "build" / "dopant.exe"), "build", "--std-root", str(root / "std"), "-o",
                str(dp), str(here / "shani_cli_perf.dp")], check=True, cwd=root, capture_output=True, text=True)

f4 = base / "test_4MiB.bin"
if not f4.is_file():
    f4.write_bytes(random.Random(20261206 + 4).randbytes(4 * 1024 * 1024))
expected4 = hashlib.sha256(f4.read_bytes()).hexdigest()
pure_times = []
for _ in range(5):
    p = subprocess.run([str(dp), str(f4), "2", "--pure"], check=True, capture_output=True, text=True, timeout=90)
    fields = dict(line.split("=", 1) for line in p.stdout.strip().splitlines())
    assert fields["sha256"] == expected4, ("pure", fields["sha256"], expected4)
    pure_times.append(int(fields["elapsed_ns"]) / 1e9)
pure_med = statistics.median(pure_times)
pure_mibs = (4 * 2) / pure_med
print(f"4MiB x2: Dopant pure fallback {pure_med:.6f}s ({pure_mibs:.2f} MiB/s)", flush=True)

for mb, reps in [(4, 128), (16, 64)]:
    f = base / f"test_{mb}MiB.bin"
    if not f.is_file():
        f.write_bytes(random.Random(20261206 + mb).randbytes(mb * 1024 * 1024))
    expected = hashlib.sha256(f.read_bytes()).hexdigest()
    timings = {"Dopant": [], "Go": []}
    for i in range(11):
        order = [("Dopant", dp), ("Go", go)] if i % 2 else [("Go", go), ("Dopant", dp)]
        for name, exe in order:
            p = subprocess.run([str(exe), str(f), str(reps)], check=True, capture_output=True, text=True, timeout=90)
            fields = dict(line.split("=", 1) for line in p.stdout.strip().splitlines())
            assert fields["sha256"] == expected, (mb, name, fields["sha256"], expected)
            timings[name].append(int(fields["elapsed_ns"]) / 1e9)
    a = statistics.median(timings["Dopant"])
    b = statistics.median(timings["Go"])
    dp_mibs = mb * reps / a
    go_mibs = mb * reps / b
    print(f"{mb}MiB x{reps}: Dopant guarded SHA-NI {a:.6f}s ({dp_mibs:.1f} MiB/s, {dp_mibs / pure_mibs:.1f}x vs pure); Go stdlib {b:.6f}s ({go_mibs:.1f} MiB/s); Dopant/Go {b / a:.4f}x", flush=True)
    print("Dopant times", timings["Dopant"], flush=True)
    print("Go times", timings["Go"], flush=True)
