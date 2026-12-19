# Cold-start AI benchmark: Qi development as a measurable process

This measures **real agent task success**, separate from source-token density.
It does **not** automatically invoke any AI model or use its quota.
The baseline is not a synthetic claim that AI can write Qi successfully.

## 1. Prepare an isolated, uncontaminated task workspace

From the Qi repository root:

```bash
python tests/agent_bench/bench.py prepare --task error_boundary
```

The command prints a unique directory under `build/agent-bench/runs/`.
For each independent trial, start a **new agent conversation with no Qi
history**, restrict its filesystem tools to that directory, and provide **only**
`TASK.md` and `AI_SPEC.md` there. The hidden test vectors and reference solutions
are *not copied into the workspace*. The agent must write `main.dp` there.
No previously generated solution, supplementary docs, or prior model memory.

To compare a fixed old spec with a new one, prepare separate workspaces with
`--spec path/to/pinned-spec.md` and use the corresponding compiled Qi binary
when grading (`--compiler path/to/dopant.exe`). Keep the task text, model/version,
budget, agent tools, and hardware fixed; alternate the trial order and
repeat the tasks multiple times.

## 2. Grade a submitted program

```bash
python tests/agent_bench/bench.py grade build/agent-bench/runs/<run-id>
```

Default is **compile-only**. To check input/output vectors, you must explicitly
opt into executing the binary:

```bash
python tests/agent_bench/bench.py grade build/agent-bench/runs/<run-id> --unsafe-run-native
```

**Security:** Qi compiles native programs with OS/file/syscall capabilities.
This opt-in runs an agent-generated executable *without a sandbox*. Do not do
that with untrusted agent submissions. For untrusted code, use a disposable VM
or another OS-level sandbox instead, and collect test outcomes there.

The checker compares stdout **byte-for-byte**, stderr must be empty, exit code
must be zero. It writes `grade.json` and appends a record to
`build/agent-bench/results.jsonl`. The judge uses 4 vectors per task.
Compilation and evaluation are recorded separately; successful compilation
is not falsely counted as program correctness.

## 3. Record real agent cost

Optionally add `usage.json` to the run workspace, **using the agent provider's
actual usage or tool logs rather than estimated charges**:

```json
{
  "model": "example-model-version",
  "source": "provider_export",
  "input_tokens": 0,
  "output_tokens": 0,
  "tool_calls": 0,
  "edit_rounds": 0,
  "agent_elapsed_seconds": 0.0
}
```

The zeros above are a **format example, not a real measurement**. Allowed
sources: `provider_export`, `agent_log`, `self_reported`. Every source remains
*externally supplied telemetry*, not authenticated by the grader. If omitted,
usage stays **null**, never fabricated from code size or compile time.
Include failed/incomplete trials when comparing strategies, not just winners.
Use task success rate, median agent input/output tokens, tool calls, edit
rounds, and wall time. Repetition and interleaved order reduce sampling bias.

## 4. Verify the judge itself

```bash
python tests/agent_bench/test_harness.py
```

Three reference programs must pass all 12 held-out input/output vectors;
a deliberately wrong program must fail. **This is a judge self-test**, not
evidence of model performance. Real model trials remain to be collected.
