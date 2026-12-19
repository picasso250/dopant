#!/usr/bin/env python3
"""Qi token-density verifier: validate equivalent behavior BEFORE counting tokens.

The core Qi-only path uses Python's stdlib and runs in deterministic CI checks.
The three-language report additionally requires installed go, rustc, and
`tiktoken` (pinned encoding cl100k_base). No remote calls or API keys.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MANIFEST = HERE / 'cases.json'
BASELINE = HERE / 'baseline.json'
LATEST = ROOT / 'build' / 'metrics' / 'latest.json'
QI = ROOT / 'build' / ('dopant' if sys.platform.startswith('linux') else 'dopant.exe')
LANGS = ('dopant', 'go', 'rust')
EXT = {'dopant': 'dopant.dp', 'go': 'go.go', 'rust': 'rust.rs'}
ENCODING = 'cl100k_base'  # Stable, published BPE vocabulary; not model-dependent.


class ValidationError(Exception):
    pass


def invoke(cmd: list[str], *, timeout: int = 35) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValidationError(f'{cmd[0]}: {exc}') from exc


def require_ok(cmd: list[str], what: str) -> None:
    p = invoke(cmd, timeout=90)
    if p.returncode != 0:
        raise ValidationError(f'{what}: command failed (exit {p.returncode}):\n'
                              f'{p.stdout.decode("utf-8", errors="replace")[:2500]}\n'
                              f'{p.stderr.decode("utf-8", errors="replace")[:2500]}')


def program_source(case: str, lang: str) -> Path:
    return HERE / 'cases' / case / EXT[lang]


def compile_program(case: str, lang: str, output: Path) -> None:
    src = program_source(case, lang)
    if not src.is_file():
        raise ValidationError(f'missing source: {src}')
    if lang == 'dopant':
        cmd = [str(QI), 'build', '-o', str(output), str(src)]
    elif lang == 'go':
        cmd = ['go', 'build', '-o', str(output), str(src)]
    elif lang == 'rust':
        cmd = ['rustc', '--edition=2021', '-o', str(output), str(src)]
    else:
        raise ValidationError(f'unsupported language {lang}')
    require_ok(cmd, f'{case} {lang} compile')
    if not output.is_file():
        raise ValidationError(f'{case} {lang}: compiler returned zero but produced no executable')


def validate(manifest: dict, langs: tuple[str, ...], count_tokens) -> tuple[list[dict], int]:
    cases = manifest.get('cases', [])
    if not isinstance(cases, list) or len(cases) < 3:
        raise ValidationError('expected at least three well-defined benchmark tasks')
    used = set()
    records = []
    checked = 0
    with tempfile.TemporaryDirectory(prefix='qi-metrics-', ignore_cleanup_errors=True) as td:
        for case in cases:
            cid = case['id']
            if cid in used or cid not in ('even_sum', 'frequency', 'parse_sum', 'rectangle', 'error_flow'):
                raise ValidationError(f'duplicate or unapproved task: {cid!r}')
            used.add(cid)
            vectors = case.get('vectors', [])
            if len(vectors) < 2:
                raise ValidationError(f'{cid}: requires >=2 distinct test vectors')
            item = {'id': cid, 'description': case['description'], 'vectors': len(vectors), 'languages': {}}
            for lang in langs:
                src = program_source(cid, lang)
                raw = src.read_bytes()
                if not raw or not raw.endswith(b'\n'):
                    raise ValidationError(f'{src}: empty or missing final newline')
                text = raw.decode('utf8')
                executable = Path(td) / (cid + '-' + lang + ('.exe' if sys.platform == 'win32' else ''))
                compile_program(cid, lang, executable)
                for i, vector in enumerate(vectors):
                    expected = vector['stdout'].encode('utf8')
                    p = invoke([str(executable), *vector['args']], timeout=15)
                    if p.returncode != 0 or p.stdout != expected or p.stderr:
                        raise ValidationError(
                            f'{cid}/{lang} vector[{i}]: incorrect behavior\n'
                            f'expected exit=0 stdout={expected!r} stderr=b""\n'
                            f'actual exit={p.returncode} stdout={p.stdout!r} stderr={p.stderr[:500]!r}')
                    checked += 1
                item['languages'][lang] = {
                    'bytes': len(raw),
                    'sha256': hashlib.sha256(raw).hexdigest(),
                    'lines': sum(bool(line.strip()) for line in text.splitlines()),
                    'tokens': count_tokens(text) if count_tokens else None,
                }
            records.append(item)
            print(f'  PASS {cid:<12} {len(vectors)} inputs x {len(langs)} languages', flush=True)
    if used != {'even_sum', 'frequency', 'parse_sum', 'rectangle', 'error_flow'}:
        raise ValidationError(f'benchmark task missing: {sorted(set(("even_sum", "frequency", "parse_sum", "rectangle", "error_flow")) - used)}')
    return records, checked


def diagnostic_cost(count_tokens) -> dict:
    # Program intentionally contains a missing required field; do not use the
    # human-readable diagnostic text as the source of diagnostic code truth.
    src = HERE / 'missing_field.dp'
    p = invoke([str(QI), 'check', '--error-format=json', str(src)])
    if p.returncode == 0:
        raise ValidationError('missing-field fixture unexpectedly compiled')
    try:
        data = json.loads(p.stdout)
    except ValueError as exc:
        raise ValidationError('Qi diagnostic is not valid JSON') from exc
    if 'E0204' not in {d.get('code') for d in data}:
        raise ValidationError('expected E0204 missing-field diagnostic')
    return {'bytes': len(p.stdout), 'tokens': count_tokens(p.stdout.decode('utf8')),
            'count': len(data), 'codes': [x['code'] for x in data]}


def make_report(records: list[dict], verified: int, count_tokens, version: str) -> dict:
    totals = {lang: sum(it['languages'][lang]['tokens'] for it in records) for lang in LANGS}
    dopant_over_go = [it['languages']['dopant']['tokens'] / it['languages']['go']['tokens'] for it in records]
    dopant_over_rust = [it['languages']['dopant']['tokens'] / it['languages']['rust']['tokens'] for it in records]
    return {
        'schema': 1,
        'tokenizer': {'name': ENCODING, 'library': f'tiktoken {version}'},
        'count_scope': 'fully formatted checked-in implementation source; includes imports, excludes task specification/test runner',
        'verified_executions': verified,
        'cases': records,
        'aggregate': {
            'source_tokens': totals,
            'dopant_vs_go_ratio': round(totals['dopant'] / totals['go'], 4),
            'dopant_vs_rust_ratio': round(totals['dopant'] / totals['rust'], 4),
            'per_task_geomean_dopant_go': round(statistics.geometric_mean(dopant_over_go), 4),
            'per_task_geomean_dopant_rust': round(statistics.geometric_mean(dopant_over_rust), 4),
        },
        'context': {
            'ai_spec_tokens': count_tokens((ROOT / 'docs' / 'AI_SPEC.md').read_text('utf8')),
            'diagnostic': diagnostic_cost(count_tokens),
        },
    }


def baseline_view(report: dict) -> dict:
    """Keep baselines small and independent of machine or generated binaries."""
    return {'schema': 1, 'tokenizer': ENCODING,
            'cases': {item['id']: {lang: item['languages'][lang]['tokens']
                                   for lang in LANGS} for item in report['cases']},
            'spec_tokens': report['context']['ai_spec_tokens']}


def compare_baseline(report: dict, *, max_growth: float | None) -> None:
    if not BASELINE.exists():
        print('No baseline yet. Write one explicitly with --write-baseline.')
        return
    baseline = json.loads(BASELINE.read_text('utf8'))
    if baseline['tokenizer'] != ENCODING:
        raise ValidationError('baseline encoding mismatch')
    over = []
    for item in report['cases']:
        old = baseline['cases'].get(item['id'], {}).get('dopant')
        if old is None:
            print(f'  NEW task {item["id"]}; no previous measurement')
            continue
        now = item['languages']['dopant']['tokens']
        delta = 100 * (now - old) / old
        print(f'  Qi change since baseline {item["id"]:<12}: {old:>4} -> {now:>4} ({delta:+.1f}%)')
        if max_growth is not None and now > old * (1 + max_growth):
            over.append(item['id'])
    if over:
        raise ValidationError(f'token growth exceeds {max_growth*100:g}% for {", ".join(over)}')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dopant-only', action='store_true', help='Verify Qi cases without Rust/Go/tokenizer')
    parser.add_argument('--write-baseline', action='store_true', help='Explicitly replace checked-in token baseline after all 3 languages pass')
    parser.add_argument('--max-dopant-growth', type=float, default=None,
                        help='Optional per-task token growth gate, as fraction, e.g. 0.15')
    args = parser.parse_args()
    if args.dopant_only and (args.write_baseline or args.max_dopant_growth is not None):
        parser.error('--dopant-only cannot create or compare cross-language baselines')
    if not QI.is_file():
        raise ValidationError('Qi compiler missing; run python build.py first')
    manifest = json.loads(MANIFEST.read_text('utf8'))
    langs = ('dopant',) if args.dopant_only else LANGS
    if args.dopant_only:
        encode = None
        version = 'not requested'
    else:
        for tool in ('go', 'rustc'):
            if not shutil.which(tool):
                raise ValidationError(f'optional benchmarking prerequisite missing: {tool}')
        try:
            import tiktoken
        except ImportError as exc:
            raise ValidationError('Install optional metrics dependency: python -m pip install tiktoken') from exc
        enc = tiktoken.get_encoding(ENCODING)
        encode = lambda source: len(enc.encode(source))
        version = getattr(tiktoken, '__version__', 'unknown')
    records, checked = validate(manifest, langs, encode)
    print(f'PASS behavior: {checked} verified executions', flush=True)
    if args.dopant_only:
        return 0
    report = make_report(records, checked, encode, version)
    print('\nTask             Qi    Go  Rust  Qi/Go  Qi/Rust')
    for case in report['cases']:
        c = case['languages']
        q, g, r = (c[x]['tokens'] for x in LANGS)
        print(f'{case["id"]:<15} {q:>4} {g:>5} {r:>5} {q/g:>6.2f} {q/r:>8.2f}')
    agg = report['aggregate']
    t = agg['source_tokens']
    print(f'TOTAL           {t["qi"]:>4} {t["go"]:>5} {t["rust"]:>5} {agg["dopant_vs_go_ratio"]:>6.2f} {agg["dopant_vs_rust_ratio"]:>8.2f}')
    print(f'Per-task geometric mean Qi/Go={agg["per_task_geomean_dopant_go"]:.2f}, Qi/Rust={agg["per_task_geomean_dopant_rust"]:.2f}')
    cx = report['context']
    print(f'Context: AI_SPEC={cx["ai_spec_tokens"]} tokens; E0204 JSON diagnostic={cx["diagnostic"]["tokens"]} tokens, {cx["diagnostic"]["bytes"]} bytes')
    print('Scope: source tokens, NOT total agent cost; verified behavior before counting. Smaller is better.')
    LATEST.parent.mkdir(parents=True, exist_ok=True)
    LATEST.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', 'utf8')
    print(f'JSON report: {LATEST.relative_to(ROOT)}')
    if args.write_baseline:
        BASELINE.write_text(json.dumps(baseline_view(report), ensure_ascii=False, indent=2) + '\n', 'utf8')
        print(f'Updated baseline: {BASELINE.relative_to(ROOT)}')
    else:
        compare_baseline(report, max_growth=args.max_dopant_growth)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except ValidationError as exc:
        print(f'METRICS FAIL: {exc}', file=sys.stderr)
        raise SystemExit(1)
