# Qi Language-Design Metrics (v1)

The compiler is not the oracle. **Running programs with equivalent observable
behavior is the oracle.** Only compare token counts after all programs compile
and produce identical stdout, stderr, and exit code for all cases in `cases.json`.

This suite contains five small, predeclared tasks, three independent test
vectors for each, and corresponding Qi, Go, and Rust implementations. Every
implementation uses only its language's standard library. Keep all three
solutions idiomatic and maintain the *same task definition*. Resist optimizing
one version only to win a metric. Inputs are bounded and intentionally avoid
subtle platform/overflow differences.

Run from the repository root:

```
python verify.py                     # native warm build + byte-identical fixed-point proof
python test.py                       # default Qi language regressions; no metric suite
python test.py --stress              # full seeded Base64/JSON stress cases
python test.py --linux-vm            # language regressions plus actual Linux QEMU
python tests/metrics/run.py          # all deterministic compiler checks
python tests/metrics/run.py --ci     # same checks, excluding separate bootstrap steps
python tests/metrics/measure.py      # optionally compare Go/Rust/Qi source tokens
python tests/metrics/measure.py --max-dopant-growth 0.15  # optional token growth gate
python tests/metrics/measure.py --write-baseline       # deliberately reset baseline
```

Cross-language mode requires optional locally installed `go`, `rustc`, and
`python -m pip install tiktoken`. It uses `cl100k_base` BPE **for all three
languages** (not their languages' native lexical tokenizers). The encoding
name, tokenizer version, per-case source hashes, nonblank LOC, exact token
counts, and measured ratios are written to `build/metrics/latest.json`.
The baseline is `tests/metrics/baseline.json`, and is not changed except by an
explicit `--write-baseline` run that successfully verifies all 45 executions.
The deterministic Qi runner requires only Python's stdlib and the built Qi
executable. Run it after verification. Windows and Linux GitHub Actions
run cold verification, formatting, bootstrap checks, language regressions,
and the remaining deterministic checks via the shared runner's --ci mode.
The exact-clone lint report must be empty for compiler sources; ordinary
user lint and near-clone findings remain advisory. The judge self-test runs
only checked-in reference programs, not live agents.
No Go/Rust/QEMU or tokenizer dependency is required by this CI gate.
Run the cross-language measurement separately.

**What these numbers mean:**

- `source_tokens`: implementation source with normal formatting and imports;
  no prompts, test harness, language docs, or compiler diagnostics included.
- `per_task_geomean_qi_go` and `per_task_geomean_qi_rust`: avoid allowing a
  single large task to dominate. Ratios below 1 favor Qi. Total tokens are
  also reported, but not used to declare a language universally superior.
- `context.ai_spec_tokens`: **read cost proxy**, entire `docs/AI_SPEC.md`.
- `context.diagnostic`: **debug read cost proxy**, size of one structured
  missing-field diagnostic (`E0204`), validated against a real compiler run.
- Neither source tokens nor these proxies measure real AI agent productivity.
  For real 10× claims, later record per-task tool calls, total input/output
  tokens, elapsed time and successful iterations in a controlled AI study.

The default language regression suite (python test.py fstrings) includes an interpolation test (both PE and
ELF binaries, one-call evaluation, float formatting, invalid-input diagnostics,
formatter roundtrip). The Linux VM integration boots the same program. These
feature tests are **not** added to the five-task cross-language token totals.

These five examples are a **seed benchmark**, not a representative corpus.
They are deliberately small, so small differences and tokenizer bias can
change rankings. No arbitrary 25% advantage threshold is encoded as a gate.
Correctness gates are mandatory; token regression alerts are advisory unless
`--max-dopant-growth` is explicitly requested. Never trade away correctness to
improve the token count.

## Whole-compiler token history

The five-program corpus above measures *applications*. The new separate
`python tests/metrics/stage2.py --history 20` measures the **compiler's own**
real Stage 2 `src/*.dp` source tokens across Git commits, plus runtime tokens
and `docs/AI_SPEC.md` tokens. See [`docs/STAGE2.md`](../../docs/STAGE2.md)
for the compiler bootstrap boundary and provenance of historical measurements.

## Build measurements and cold-agent trials

`build/metrics/bootstrap.json` records each compiler's wall-clock build phase,
actual output size, and SHA-256. The fast gate checks the file against its
binaries rather than trusting the numbers; CI uploads the record for each
push, but raw times should only be compared on similar CI hardware.

A separate *actual coding-process* benchmark lives in
[`tests/agent_bench/README.md`](../agent_bench/README.md). It prepares fresh,
restricted workspaces, checks programs against hidden inputs, and accepts
recorded agent input/output tokens, tool calls, edit rounds and elapsed time.
The judge's reference-program self-test is not a real AI trial. No model is
invoked and no usage totals are invented.

## Lines of code + native compilation speed

`stage2.py` includes Git-history LOC: physical, nonblank, code, comment-only,
and blank lines for Stage 0 Python, Stage 2 Qi, the runtime, the frozen Stage 1,
and `AI_SPEC.md`. Run `python tests/metrics/test_line_counts.py` to check the
text counting conventions. It never pretends to parse multiline code.

`python tests/metrics/build_perf.py --runs 5` records repeated native `check`,
`--asm-only` and full `build` wall time. The benchmark uses the same complete
Stage 2 compiler sources, verifies byte-identical assembly and a self-hosting
binary, and records sizes/hashes in `build/metrics/compile-perf.json`. This
**does not reuse** compiler build results. The Windows CI uploads the report
as `qi-real-compiler-perf` for each pushed commit. Machine/OS load makes
wall time noisier than LOC, tokens or binary size.

`python build.py` reuses the hash-checked native compiler when available, and
compiles Stage 2 twice, publishing Gen 2. The extra Gen 3 compilation and
Gen 2 == Gen 3 fixed-point check are reserved for `verify.py`. `test.py` only tests the currently built
compiler. Cached timing is recorded separately from a genuine
cold compile (`mode: native` versus `mode: cold`). See
[`docs/STAGE2.md`](../../docs/STAGE2.md) for the integrity contract.

## Qi vs GCC, Go and Rust: controlled compiler throughput

`compile_compare.py` is an **optional, repeatable local benchmark**, not a
release correctness gate. It requires locally installed `gcc`, `go`, `rustc`
and the compiled Qi executable. For example:

```
python tests/metrics/compile_compare.py --runs 5
python tests/metrics/compile_compare.py --sizes 200 1000 --runs 3
```

The program runs a tiny equivalent even-number sum and synthetic sets of
200, 1000, 2000 and 8000 tiny functions. Each synthetic program has the same
chain topology: **at most 100 nested calls**, with all chains used by `main`,
and prints the count of functions as the expected result. Splitting the
chains avoids pathological compiler-stack overflows that would confound the
experiment. Each binary is executed and its stdout/exit/stderr checked.

For each language, the timing includes process startup, compilation,
assembly/linking and writing the executable. Measurements are warmed and
reported as the median of several repetitions, plus all raw timings. C uses
GCC `-O0 -g0`, Rust `rustc -C opt-level=0 -C debuginfo=0`, Go uses `go build`
with a **changed source comment every trial** to force its main package to
recompile while retaining standard-library cache, and Qi uses its regular
native `dopant build` (no build cache). Windows C-runtime CRLF is normalized for
comparison. The report, including compiler versions, command modes, output
sizes and source line counts, is written to `build/metrics/cross-compiler.json`.

**Limitations:** These are simple source-level workload analogues, **not a
rewrite of the Qi compiler in four languages**. Different languages perform
different type/lifetime analysis, code optimization and runtime linking. No
conclusion about one language's general compiler superiority follows. The
size of the *output binary* is not proportional to the cost of compiling it.
Do not confuse a Go build-cache hit with a cold compilation, or a fast tiny
Qi program with the compile time for Qi's entire self-hosted compiler.

## Structured vs text-assembly backends

The Stage 2 `dopant build` default uses a typed `AsmItem[]` stream, and
`--legacy-asm` retains the previous mandatory text parsing. The benchmark
`python tests/metrics/build_perf.py --runs 5` reports `structured_native`
and `legacy_native` medians from identical compiler sources. Binary equality
and self-host fixed-point equality are mandatory, not optional.
`python tests/metrics/test_structured_asm.py` also compares Windows PE and
Linux ELF bytes for small tests and the **entire Stage 2 compiler**.
`legacy_emit_asm_only` measures old-style ASM text generation and must not be
subtracted from `structured_native` as if it were the same backend stage.
Full design, limitations and measured baseline are in
[`docs/STRUCTURED_ASM.md`](../../docs/STRUCTURED_ASM.md).
