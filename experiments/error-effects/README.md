# Qi error-model experiment — 2026-12-03

An executable comparison for the proposed `!T` / `err` inferred-error design.

**Status:** Experiment only; no compiler or language change. All executable
cases use the existing Qi syntax. The file `proposed.dp.txt` is intentionally
not valid Qi and should NOT be treated as runnable source.

## Reproduce

```shell
python build.py
python experiments/error-effects/run.py
python experiments/error-effects/run.py --linux-vm
```

The VM option requires an installed QEMU and Linux kernel, as provided by
`tests/linux_vm/run.py`. This script compiles both Windows and Linux images,
runs native host cases, and with `--linux-vm` runs both programs in a genuine
Linux VM. It also checks expected compiler diagnostics and an abstract error
set inference model.

## Evidence observed

| Claim | Executed test | Result |
| --- | --- | --- |
| `result[T, DomainError]` works | `typed.dp` | Windows + Linux QEMU PASS |
| `result[T, Error]` works across domains using `?` | `unified.dp` | Windows + Linux QEMU PASS |
| Direct `?` with differing error types is rejected | diagnostic test | `E0406` |
| Incorrect enum variant is rejected | diagnostic test | `E0309` |
| Missing exhaustive enum match arm is rejected | diagnostic test | `E0401` |
| Wrong string error kind is accepted | `unified.dp` | compiles; semantic typo not detectable by checker |
| `!T` is currently NOT recognized | diagnostic test | `E0103` |
| Finite call-graph error-set inference converges | `effect_sets.py` | PASS for a recursive graph |
| Adding a new callee error changes callers' inferred sets | `effect_sets.py` | PASS (public API compatibility risk) |
| Wildcard error matching can permit fallback | `effect_sets.py` | Abstract set-rule PASS, NOT Qi runtime semantics |

Both executable cases simulate configuration reading and network connection.
They are **not** actual filesystem/network integration tests, and do not
measure performance, AI success rate, or developer preference.

## Side-by-side findings

### A. Independent precise error types

`typed.dp`: `FsError`, `NetError` and a containing `AppError` sum enum.
The compiler checks error names and exhaustive `match`, but the workflow needs
explicit `match` / conversion at cross-domain boundaries. Within a single
error type, `?` works with no extra wrapper.

### B. One shared error type

`unified.dp`: one `Error { kind: str, message: str, code: i64 }`.
Cross-domain `?` is easy, but an accidentally misspelled error kind is a normal
valid string and is not caught. This can be mitigated by typed enums inside
`Error.kind` instead of a raw string, at the cost of central coordination;
that alternative has **not** been tested here.

### C. Inferred `!T` / `err` design (proposal only)

`proposed.dp.txt` sketches direct `err FsError.NotFound`, `!T` and a candidate
`match err` expression suffix, including `_ => err` (explicit rethrow). The
user now permits `_`; the syntax and precise binding semantics remain open.
The Python `effect_sets.py` models *only* finite error-label propagation and
exhaustiveness; it is **not** a Qi parser, type checker, interpreter, or
code generator. It does not prove structured payload layout, closure effect
sets, safe ABI handling, or compilation performance.

**New implementation hypothesis:** `!T` need not require a new second-register
error ABI immediately. At least initially, the compiler could elaborate
`fun f(): !T` into existing `result[T, E_generated]` with an inferred, generated
sum of errors, and translate `err` and `?` into existing `err(...)` / `?`.
The existing `typed.dp` demonstrates a manually-written analogue of this
representation, including nested payload-carrying error variants, on two OSes.
This is a hypothesis, not a compiler implementation: automatically inferring
and canonicalizing generated sum types (including payload types, recursion,
function values, and cross-package visibility), maintaining stable ABI and
error-set diagnostics remain substantial tasks.

## Open design questions for NWM

1. Should `!T` represent a *closed inferred* effect set for exported APIs?
   Adding `NetError.TlsFailed` to a low-level function changes the inferred
   errors of every caller, even if no signature text changes. How are such
   changes represented in documentation and versioning?
2. When handling one error and propagating the rest, what is the exact syntax?
   In the sketch, `_ => err` means rethrow, while `_ => fallback` means
   deliberately recover. Both should be allowed unless decided otherwise.
3. How to represent errors from first-class functions / closures with unknown
   or changing effects? Requiring explicit error bounds for function types is
   one possible boundary; not validated here.
4. Error payloads need typed storage and pattern matching; garbage collection
   helps allocation but does **not** eliminate ABI/type representation work.
5. Does `result[T, E]` remain available as an ordinary composable value type?
   It is useful for storing deferred success/failure data in lists/maps and
   should not be removed solely to simplify call syntax.

## Preliminary recommendation

Do not change M8 or freeze the standard error API yet. Treat `!T` as an
independent language experiment, preferably **lowering to existing `result`**
in a restricted proof of concept before considering runtime ABI changes. Test
first-class functions, recursive call graphs, precise payloads, and changing
public inferred error sets, then re-evaluate the trade-off with evidence.
