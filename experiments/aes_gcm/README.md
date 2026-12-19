# Independent Qi AES-128-GCM experiment (NOT FOR PRODUCTION)

Goal: implement the full AES-128-GCM authenticated encryption algorithm from public NIST FIPS 197 / SP 800-38D, without translating or reading the Go implementation. Then, only after the implementation passes reference tests, use Go's **public** `crypto/aes` and `crypto/cipher` APIs as a correctness and performance competitor.

Components:
- `core/aes.dp`: independent AES-128 key expansion, pure-Qi AES encryption, and a short x86-64 AES-NI round loop in `core/aesni_block.asm`. Four or eight independent counters are encrypted in parallel by each AES round of `core/aesni_ctr_bulk.asm` (four-way), `core/aesni_ctr_bulk8_reg.asm` (eight-way, no counter stack overlap), or the retained baseline `core/aesni_ctr_bulk8.asm` (with four-lane and scalar remainders). The eight-way version saves/restores Win64 nonvolatile XMM6–XMM9 and uses AES-NI, without requiring AVX/VAES or new CPU feature flags. Default Seal/CTR selects eight lanes from 2 KiB, four lanes below that threshold.
- `core/gcm.dp`: independent CTR + GHASH + authentication; 96-bit nonces, 128-bit tags; `core/ghash_quad.asm` hashes four independent blocks with precomputed H^4/H^3/H^2/H, XORs their carryless products and performs one finite-field reduction per group. A three-product Karatsuba decomposition handles each 128-bit product. `core/ghash_bulk.asm` handles any remaining 16-byte blocks and padding; both use PCLMULQDQ + SSSE3 bit reversal. Required feature masks are probed once: `requires("aes")` for AES-NI and `requires("aesgcm")` for the combined AES-NI + PCLMULQDQ + SSSE3 bulk GHASH path. If the combination is missing, GHASH safely falls back to pure Qi.
- `verify/main.dp`: FIPS 197 single-block and NIST GCM vectors, with both pure Qi and hardware mode, ciphertext/AAD/tag tampering tests, and 23 sizes of full-byte four/eight/auto equality with 64-byte trailing output sentinels. On an AES-GCM-capable host it forcibly masks CPU features (4/12/20/28) to verify both full hardware and mixed hardware/fallback paths.
- `oracle/main.dp`, `go_oracle.go`, `check_oracle.py`: 131 deterministic randomized/boundary cross-checks (four-lane, legacy eight-lane, new register-counter eight-lane, and auto selection, all against Go's public API) (including the 63/64/65 and 127/128/129 byte boundaries and AAD longer than four blocks) of the entire ciphertext + tag against Go's public API.
- `bench/main_windows.dp`, `go_bench.go`, `bench_compare.py`: alternating run order, 7 trials, per-implementation calibration, equal payload/AAD/nonce and median throughput; raw durations written to `build/aes-gcm-bench/measurements.json`.
- `profile/main_windows.dp`, `core/profile.dp`, `profile_compare.py`: separate CTR, GHASH, tag, Seal, allocation, copy and append benchmarks; 7 randomized-start/rotating-order measurements per payload. These diagnostics are experiment-only, not crypto library APIs. `compare_ctr_lanes.py` runs forced-four/legacy-eight A/B comparisons. `compare_ctr_register.py` compares the historical eight-way stack-overlap counter method against the register-only counter method with identical AES rounds and wrapping. The `--crossover` mode probes extra lengths.

From the repository root (Windows, Qi, Go installed):

```sh
./build/dopant.exe build -o build/aes_gcm_verify.exe experiments/aes_gcm/verify
./build/aes_gcm_verify.exe
python experiments/aes_gcm/check_oracle.py
python experiments/aes_gcm/bench_compare.py
python experiments/aes_gcm/profile_compare.py
python experiments/aes_gcm/compare_ctr_lanes.py
python experiments/aes_gcm/compare_ctr_lanes.py --crossover
python experiments/aes_gcm/compare_ctr_register.py
```

## Measurement retention

New benchmark runs write only to the ignored `build/aes-gcm-bench/` directory:
`measurements.json`, `components.json`, `ctr4_vs_ctr8.json`,
`ctr4_vs_ctr8_crossover.json`, `ctr8_counter_ab.json`, and
`ctr8_counter_crossover.json` (depending on the command). Re-running a command
overwrites its local result, not the tracked historical evidence.
The repository keeps the final Qi/Go measurements and the three key A/B
records for lane count, crossover and counter generation. Superseded raw
samples remain available in Git, for example:

```sh
git show 1e6bbf7:experiments/aes_gcm/measurements_2026-12-06_single_alloc.json
```

## Results, Ryzen 5 6600H, Go 1.25.6, 2026-12-06

Seven alternating Qi/Go trials per payload, median throughput (MiB/s).
The Go program calls only the public `crypto/aes`/`crypto/cipher` API; no Go
algorithm or assembly implementation was read or translated. Both programs
hash identical plaintext, AAD, keys and nonces and compare 128-bit tags.

| Payload | Prior Qi four-way | Qi one-allocation Seal | Go stdlib | Qi improvement | Qi / Go |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 KiB | 344.1 | **501.7** | 2543.9 | 1.46x | 19.72% |
| 16 KiB | 506.7 | **944.2** | 3389.8 | 1.86x | 27.85% |
| 1 MiB | 234.0 | **881.8** | 3645.3 | 3.77x | 24.19% |

**Key profiling discovery:** the former `seal` allocated `N` bytes, wrote its
ciphertext, then `extend`-appended the 16-byte tag. That caused an extra large
ciphertext copy/grow. It now allocates `N+16` once, writes ciphertext directly
into the first `N` bytes, temporarily exposes only those `N` bytes for GHASH,
then stores the 16-byte tag in the already allocated tail. No GPU, new
CPU instructions or Qi language changes were required.

Earlier stages: original first version 16.2/16.2/11.9 MiB/s; prior batch
250.9/367.5/199.0 MiB/s; independent four-way pipelines
344.1/506.7/234.0 MiB/s. The final implementation therefore delivers
large end-to-end improvements but **does not match Go**. It is not yet
suitable for production cryptography.

Component instrumentation isolates AES-CTR, GHASH-only, authentication tag,
full Seal, output allocation, Qi byte-wise copy and 16-byte append in
independent timed loops.

| Isolated operation, 1 MiB input | Throughput (MiB/s) |
| --- | ---: |
| AES-CTR | 1,110 |
| GHASH (including AAD/length block) | 4,989 |
| Authentication tag | 4,997 |
| Full Seal | 878 |
| Allocate + zero-fill | 3,037 |
| Qi byte-by-byte copy | 351 |
| Allocate, then extend by 16 bytes | 541 |

This explains why optimizing GHASH alone had diminishing returns: the old
end-to-end path unnecessarily grew and copied an entire ciphertext, whereas
the revised path is now dominated by AES-CTR and the remaining allocations. Its results are not additive in general (e.g.,
allocations/cache/GC differ), but clearly distinguish instruction throughput
from buffer-management overhead. The current bottleneck is predominantly CTR
and memory handling rather than GHASH on this Ryzen 5 6600H.

Historical raw samples (archived in Git commit `1e6bbf7`, not in the current tree):
- `measurements_2026-12-06_quad.json` — previous four-way implementation.
- `measurements_2026-12-06_single_alloc.json` — then-current Seal against Go.
- `measurements_2026-12-06_components_after.json` — individual Qi components,
  including an isolated 16-byte append benchmark.

An exploratory fusion of AES-CTR and GHASH into one four-block loop was slower
(288.4/455.6/221.5 MiB/s) than the separate four-way loops before Karatsuba.
Its raw measurements (`measurements_2026-12-06_fused4.json`) remain in the historical commit,
but its prototype source was not; that negative comparison is not independently
reproducible from this commit alone.

## Eight-way CTR follow-up (Ryzen 5 6600H, Go 1.25.6, 2026-12-06)

Eight independent AES-NI streams use XMM0–XMM7 with properly preserved
Win64 nonvolatile XMM6–XMM9. The CPU requirement stays **AES-NI only**.
Eleven alternating/randomized-order Qi A/B trials gave:

| Payload | CTR 4-way | CTR 8-way | Seal 4-way | Seal 8-way | Seal gain |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 KiB | 1,029.5 | 1,105.9 | 498.0 | 490.7 | -1.5% |
| 16 KiB | 1,286.4 | 1,412.9 | 953.8 | 1,009.9 | +5.9% |
| 1 MiB | 1,119.8 | 1,271.3 | 901.7 | 960.3 | +6.5% |

All throughput figures are MiB/s. Extra 512 B/2/4/8/32/64 KiB crossover
measurements show 3–7% Seal improvements from 2 KiB upward; the 1 KiB result
is ambiguous. Therefore the *default* uses eight lanes only for >=2 KiB.
This crossover is empirical for this CPU, not universally optimal.

Previous **automatic Seal** versus Go standard library, before counter-register optimization (seven alternating trials):

| Payload | Qi auto | Go | Qi / Go |
| --- | ---: | ---: | ---: |
| 1 KiB | 493.3 | 2550.1 | 19.3% |
| 16 KiB | **1029.3** | 3177.8 | **32.4%** |
| 1 MiB | **985.8** | 3593.9 | **27.4%** |

Raw data with individual repetitions: `measurements_2026-12-06_ctr4_vs_ctr8.json`,
`measurements_2026-12-06_ctr4_vs_ctr8_crossover.json`; the historical
`measurements_2026-12-06_ctr8_auto_vs_go.json` is archived in Git. The A/B tests isolate the
four-vs-eight effect more directly; Go throughput varies slightly across runs.
The source remains experimental and **does not match Go throughput**.
A fresh auto-mode component profile at 1 MiB gave AES-CTR four-way 1,119.5,
GHASH 4,986.9, and automatic full Seal 969.1 MiB/s. This confirms that
GHASH is no longer the primary bottleneck. Raw component observations:
`measurements_2026-12-06_components_ctr8_auto.json` (archived in Git). The earlier component
table above describes the pre-eight-way, single-allocation version.

## Counter-register experiment: independently testing an STLF hypothesis

Neon's code review identified an x86 store/load forwarding hazard in the
legacy eight-way counter loop: every block did `mov [rsp+12], r10d` (4-byte
store), then `movdqu xmmN, [rsp]` (overlapping 16-byte load). The changed
implementation builds the 128-bit counter **entirely in XMM registers** via
`movd xmmN, r10d; pslldq xmmN,12; por xmmN,xmm9`. The nonce prefix is
masked in XMM9 once, and no counter goes through the stack. This uses only
SSE2 and AES-NI and does not need additional CPU feature detection.
The older implementation remains as an explicit benchmark competitor.

Eleven randomized-order A/B samples on Ryzen 5 6600H, MiB/s:

| Payload | Old CTR (stack) | New CTR (register) | Old full Seal | New full Seal | Seal gain |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 KiB | 1,090.7 | 1,538.8 | 498.7 | 574.9 | 1.15x |
| 16 KiB | 1,336.7 | **2,374.2** | 1,027.9 | **1,397.0** | **1.36x** |
| 1 MiB | 1,246.6 | **1,899.1** | 1,007.4 | **1,336.6** | **1.33x** |

The default path uses the register-only eight-way variant for >=2 KiB and
retains four-way for smaller messages, preserving the prior 2 KiB crossover.
The A/B run isolates the changed counter-generation mechanism; it demonstrates
a substantial speedup, **not** a direct hardware measurement of forwarding
stall cycles. Other instruction/memory effects may contribute.

The completed default AES-GCM Seal vs Go standard library, 7 alternating
measurements per payload, gave:

| Payload | Qi new default | Go | Qi / Go |
| --- | ---: | ---: | ---: |
| 1 KiB | 494.3 | 2515.1 | 19.7% |
| 16 KiB | **1385.7** | 3313.1 | **41.8%** |
| 1 MiB | **1282.8** | 3592.7 | **35.7%** |

The 131 deterministic Go-oracle cases compare four-way, both eight-way
variants, and the selected default; the extra 23-size, 64-byte guard tests
cover boundary cases and the register-only ASM. These results are for a
research experiment, **not a claim of parity with Go**.

Reproduce: `python experiments/aes_gcm/compare_ctr_register.py` and
`python experiments/aes_gcm/bench_compare.py`. Raw timings are archived in
`measurements_2026-12-06_ctr8_counter_ab.json` and
`measurements_2026-12-06_ctr8_counter_vs_go.json`.

Both Qi and Go repeat a nonce with *identical input* for controlled,
reproducible benchmarking only. Never reuse a (key, nonce) pair across
different plaintexts or AAD in real systems.

## Security limitations

**Do not use this code to protect real data or as a TLS implementation.** It is a research and compiler verification artifact, not audited cryptography. The key expansion and pure-Qi AES use secret-indexed S-box lookups, which may leak through cache timing. Constant-time properties have not been proven for generated code. The 16-byte tag comparison accumulates XOR differences and returns plaintext only on a valid tag, but this is not an independent side-channel audit. The API does not generate or track unique nonces, clear key material, cap per-key usage, or guarantee pointer/GC lifetimes for all future runtime versions. Callers must never repeat a (key, nonce) pair for different plaintexts/AAD. Production applications should use independently reviewed TLS/AEAD libraries.

References: NIST FIPS 197, NIST SP 800-38D, and Intel instruction-set specifications. Go source code was not used as an implementation reference. The CPU assembler enhancements add native AES, PCLMULQDQ, vector shifts, bitwise SIMD, `bswap r32` and scalar immediate shifts, with feature guards `requires("aes")` / `requires("pclmul")` / `requires("aesgcm")`; Stage 1 remains frozen. Full standard compiler regression and Stage 2 self-hosting fixed-point were checked separately.
