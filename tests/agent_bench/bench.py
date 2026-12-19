#!/usr/bin/env python3
"""Cold-agent Qi benchmark: isolated task setup, native grader, honest telemetry.

The harness NEVER launches or charges an AI agent. A fresh agent should work
only inside the prepared run directory. Grade native code only when trusted.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TASKS = HERE / 'tasks.json'
RUNS = ROOT / 'build' / 'agent-bench' / 'runs'
RESULTS = ROOT / 'build' / 'agent-bench' / 'results.jsonl'
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def get_tasks() -> dict:
    manifest = json.loads(TASKS.read_text('utf8'))
    assert manifest['schema'] == 1
    cases = {task['id']: task for task in manifest['tasks']}
    assert len(cases) == len(manifest['tasks']) >= 3
    for task in cases.values():
        assert len(task['vectors']) >= 3
    return cases


def git_head() -> str | None:
    proc = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return proc.stdout.decode().strip() if proc.returncode == 0 else None


def prepare(task_id: str, directory: Path, *, spec: Path | None = None) -> dict:
    task = get_tasks()[task_id]
    directory = directory.resolve()
    spec = (spec or ROOT / 'docs' / 'AI_SPEC.md').resolve()
    if directory.exists():
        raise ValueError(f'refusing to overwrite benchmark run: {directory}')
    directory.mkdir(parents=True)
    raw_spec = spec.read_bytes()
    (directory / 'AI_SPEC.md').write_bytes(raw_spec)
    (directory / 'TASK.md').write_text(task['prompt'] + '\n\n'
        'Deliver a single main.dp. You may inspect AI_SPEC.md but do not read '
        'any other Qi repository files or previous benchmark answers.\n', 'utf8')
    meta = {
        'schema': 1, 'task_id': task_id,
        'prepared_at_utc': datetime.now(timezone.utc).isoformat(),
        'repo_revision': git_head(),
        'spec_sha256': sha(raw_spec),
        'prompt_sha256': sha(task['prompt'].encode('utf8')),
        'workspace': str(directory),
        'hidden_test_vectors_copied_to_agent': False,
    }
    (directory / 'run.json').write_text(json.dumps(meta, indent=2) + '\n', 'utf8')
    return meta


def validate_usage(data: dict) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get('model'), str) or not data['model'].strip():
        raise ValueError('usage.json requires model name')
    metrics = ('input_tokens', 'output_tokens', 'tool_calls', 'edit_rounds', 'agent_elapsed_seconds')
    if not all(k in data for k in metrics):
        raise ValueError('usage.json must supply all five usage metrics')
    for metric in metrics:
        val = data[metric]
        if type(val) not in (int, float) or val < 0 or not math.isfinite(val):
            raise ValueError(f'invalid numeric usage metric {metric}')
        if metric != 'agent_elapsed_seconds' and type(val) is not int:
            raise ValueError(f'{metric} must be an integer')
    if data.get('source') not in ('provider_export', 'agent_log', 'self_reported'):
        raise ValueError('usage.json source must identify provider_export, agent_log, or self_reported')
    return {k: data[k] for k in ('model', 'source', *metrics)}


def grade(directory: Path, *, compiler: Path = COMPILER,
          execute: bool = False, persist: bool = True) -> dict:
    directory = directory.resolve()
    compiler = compiler.resolve()
    metadata = json.loads((directory / 'run.json').read_text('utf8'))
    task = get_tasks()[metadata['task_id']]
    if sha(task['prompt'].encode('utf8')) != metadata['prompt_sha256']:
        raise ValueError('benchmark task definition changed after preparation')
    src = directory / 'main.dp'
    if not src.is_file():
        raise ValueError(f'no agent submission: {src}')
    if not compiler.is_file():
        raise ValueError(f'Qi compiler missing: {compiler}')
    if sha((directory / 'AI_SPEC.md').read_bytes()) != metadata['spec_sha256']:
        raise ValueError('benchmark specification changed during the run')
    exe = directory / ('graded.exe' if sys.platform.startswith('win') else 'graded')
    begun = time.perf_counter()
    compile_proc = subprocess.run([str(compiler), 'build', '-o', str(exe), str(src)],
                                  cwd=directory, capture_output=True, timeout=45)
    build_s = time.perf_counter() - begun
    results = []
    if compile_proc.returncode == 0 and execute:
        for vec in task['vectors']:
            try:
                proc = subprocess.run([str(exe), *vec['args']], cwd=directory,
                                      capture_output=True, timeout=8)
                good = (proc.returncode == 0 and proc.stdout == vec['stdout'].encode('utf8')
                        and not proc.stderr)
                results.append({'pass': good, 'exit': proc.returncode,
                                'stdout_sha256': sha(proc.stdout), 'stderr_bytes': len(proc.stderr)})
            except subprocess.TimeoutExpired:
                results.append({'pass': False, 'exit': 'timeout',
                                'stdout_sha256': None, 'stderr_bytes': None})
    usage_file = directory / 'usage.json'
    usage = validate_usage(json.loads(usage_file.read_text('utf8'))) if usage_file.is_file() else None
    record = {
        'schema': 1, 'task_id': metadata['task_id'],
        'repo_revision': metadata['repo_revision'],
        'spec_sha256': metadata['spec_sha256'],
        'compiler_sha256': sha(compiler.read_bytes()),
        'source_sha256': sha(src.read_bytes()),
        'compile_ok': compile_proc.returncode == 0,
        'compile_seconds': round(build_s, 5),
        'execution_allowed': execute,
        'passed': sum(int(x['pass']) for x in results),
        'total_vectors': len(task['vectors']) if execute else None,
        'correct': bool(execute and compile_proc.returncode == 0 and results and all(x['pass'] for x in results)),
        'vectors': results,
        'usage': usage,
        'usage_verification': 'externally supplied telemetry, not authenticated by this harness' if usage else 'unavailable; no agent cost claim',
    }
    (directory / 'grade.json').write_text(json.dumps(record, indent=2) + '\n', 'utf8')
    if persist:
        RESULTS.parent.mkdir(parents=True, exist_ok=True)
        with RESULTS.open('a', encoding='utf8') as f:
            f.write(json.dumps(record) + '\n')
    return record


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest='command', required=True)
    setup = commands.add_parser('prepare', help='generate one clean agent workspace')
    setup.add_argument('--task', required=True, choices=sorted(get_tasks()))
    setup.add_argument('--spec', type=Path, help='optional frozen alternate specification for A/B comparisons')
    setup.add_argument('--out', type=Path, help='empty destination, defaults to build/agent-bench/runs/<unique-id>')
    check = commands.add_parser('grade', help='compile and optionally execute one submission')
    check.add_argument('directory', type=Path, help='prepared run folder, containing main.dp')
    check.add_argument('--compiler', type=Path, default=COMPILER, help='compiler for control/candidate studies')
    check.add_argument('--unsafe-run-native', action='store_true',
                       help='explicitly run AGENT-GENERATED native binary without sandbox; use only for trusted submissions')
    args = p.parse_args()
    if args.command == 'prepare':
        directory = args.out or RUNS / (args.task + '-' + uuid.uuid4().hex[:12])
        meta = prepare(args.task, directory, spec=args.spec)
        print(f'PREPARED: {directory}\nOnly TASK.md and AI_SPEC.md are for the fresh agent; hidden vectors were not copied.')
        return 0
    if args.command == 'grade':
        result = grade(args.directory, compiler=args.compiler, execute=args.unsafe_run_native)
        print(f"GRADED {result['task_id']}: compile={result['compile_ok']} "
              f"execution={result['execution_allowed']} correct={result['correct']} "
              f"cases={result['passed']}/{result['total_vectors']}")
        if result['usage'] is None:
            print('Agent token/tool/time usage: UNMEASURED (no usage.json); never infer it from compile time.')
        return 0 if result['compile_ok'] and (not args.unsafe_run_native or result['correct']) else 1
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, AssertionError) as exc:
        print(f'AGENT BENCH ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
