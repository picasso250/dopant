#!/usr/bin/env python3
"""Track evolving Stage 2 source + AI spec token counts across Git commits.

Unlike the toy examples in measure.py, these numbers count the *real compiler*.
Git object contents are measured at each exact revision, never reconstructed
from working tree. Stage 1 is tracked separately and not counted as Stage 2.

Examples:
  python tests/metrics/stage2.py                   # HEAD + previous 9 commits
  python tests/metrics/stage2.py --history 25     # 25 historical points
  python tests/metrics/stage2.py --working-tree    # additionally report uncommitted changes
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'build' / 'metrics' / 'stage2-history.json'
ENCODING = 'cl100k_base'
# Many Git revisions share 95%+ of their source blobs (frozen Stage 1,
# Stage 0, runtime). Avoid decoding, tokenizing, and counting them repeatedly.
_BLOB_CACHE: dict[bytes, bytes] = {}
_TOKEN_CACHE: dict[tuple[object, bytes], int] = {}
_LINE_CACHE: dict[tuple[str, bytes], dict[str, int]] = {}



def git(*args: str) -> bytes:
    result = subprocess.run(['git', *args], cwd=ROOT, capture_output=True)
    if result.returncode:
        raise RuntimeError(f'git {" ".join(args)}: {result.stderr.decode("utf8", errors="replace")}')
    return result.stdout


def classify(path: str) -> str | None:
    if path.startswith(('stage0/', 'bootstrap/')) and path.endswith('.py'):
        return 'stage0_python'
    if path.startswith('src/') and path.endswith(('.dp', '.qi')):
        return 'stage2_qi'
    if path.startswith('runtime/') and path.endswith(('.asm', '.dp', '.qi')):
        return 'stage2_runtime'
    if path == 'docs/AI_SPEC.md':
        return 'ai_spec'
    if path.startswith('stage1/') and (path.endswith('.qi') or path.endswith('.asm')):
        return 'frozen_stage1'
    return None


def count_lines(text: str, path: str) -> dict[str, int]:
    """Stable physical lines; code excludes empty and whole-line comments.

    This is not executable-statement counting. Multiline string bodies count
    as lines, and inline comments remain part of source-code lines.
    """
    lines = text.splitlines()
    # Qi comments use #, private assembly uses ;. Markdown has no Qi code LOC.
    prefix = ';' if path.endswith('.asm') else ('#' if path.endswith(('.dp', '.qi', '.py')) else None)
    blank = sum(not line.strip() for line in lines)
    comments = sum(line.lstrip().startswith(prefix) for line in lines if line.strip()) if prefix else 0
    return {'physical': len(lines), 'nonblank': len(lines) - blank,
            'code': len(lines) - blank - comments, 'comment': comments, 'blank': blank}


def count_tree(files: dict[str, bytes], encoder) -> dict:
    totals = {'stage0_python': 0, 'stage2_qi': 0, 'stage2_runtime': 0, 'ai_spec': 0, 'frozen_stage1': 0}
    sizes = {key: 0 for key in totals}
    rows = {key: {field: 0 for field in ('physical', 'nonblank', 'code', 'comment', 'blank')}
            for key in totals}
    per_file: dict[str, int] = {}
    per_file_lines: dict[str, dict[str, int]] = {}
    for path, raw in sorted(files.items()):
        group = classify(path)
        if group is None:
            continue
        digest = hashlib.sha256(raw).digest()
        token_key = (encoder, digest)
        line_key = (path, digest)
        if token_key not in _TOKEN_CACHE or line_key not in _LINE_CACHE:
            text = raw.decode('utf8')
            if token_key not in _TOKEN_CACHE:
                _TOKEN_CACHE[token_key] = len(encoder.encode(text))
            if line_key not in _LINE_CACHE:
                _LINE_CACHE[line_key] = count_lines(text, path)
        tokens = _TOKEN_CACHE[token_key]
        totals[group] += tokens
        sizes[group] += len(raw)
        per_file[path] = tokens
        line_counts = _LINE_CACHE[line_key]
        per_file_lines[path] = line_counts
        for key, value in line_counts.items():
            rows[group][key] += value
    if totals['stage2_qi'] == 0:
        raise RuntimeError('no Stage 2 .dp/.qi source in this revision')
    if totals['ai_spec'] == 0:
        raise RuntimeError('no AI_SPEC.md in this revision')
    return {'tokens': totals, 'bytes': sizes, 'lines': rows, 'file_lines': per_file_lines,
            'file_tokens': per_file,
            'stage2_total_tokens': totals['stage2_qi'] + totals['stage2_runtime']}


def git_revision_files(commit: str) -> dict[str, bytes]:
    """Use two Git processes per commit, not one per file (major on Windows)."""
    lines = git('ls-tree', '-r', '-z', commit).split(b'\x00')
    files_to_fetch: list[tuple[str, bytes]] = []
    for line in lines:
        if not line:
            continue
        entry, separator, name_raw = line.partition(b'\t')
        if separator != b'\t':
            raise RuntimeError('malformed git ls-tree entry')
        path = name_raw.decode('utf8')
        if not classify(path):
            continue
        mode, kind, oid = entry.split()
        if kind != b'blob':
            raise RuntimeError(f'expected source blob for {path}')
        files_to_fetch.append((path, oid))
    if not files_to_fetch:
        raise RuntimeError('no source file blobs found')
    pending = []
    queued = set()
    for path, oid in files_to_fetch:
        if oid not in _BLOB_CACHE and oid not in queued:
            pending.append((path, oid))
            queued.add(oid)
    if not pending:
        return {path: _BLOB_CACHE[oid] for path, oid in files_to_fetch}
    request = b''.join(oid + b'\n' for _, oid in pending)
    p = subprocess.run(['git', 'cat-file', '--batch'], input=request, cwd=ROOT,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(f'git cat-file --batch: {p.stderr.decode("utf8", errors="replace")}')
    raw = p.stdout
    pos = 0
    for path, oid in pending:
        end_header = raw.find(b'\n', pos)
        if end_header < 0:
            raise RuntimeError(f'truncated blob header: {path}')
        fields = raw[pos:end_header].split()
        if len(fields) != 3 or fields[0] != oid or fields[1] != b'blob':
            raise RuntimeError(f'wrong blob returned for {path}')
        size = int(fields[2])
        begin = end_header + 1
        end = begin + size
        if end >= len(raw) or raw[end:end + 1] != b'\n':
            raise RuntimeError(f'truncated or malformed blob data for {path}')
        _BLOB_CACHE[oid] = raw[begin:end]
        pos = end + 1
    if pos != len(raw):
        raise RuntimeError('unexpected trailing data from git cat-file')
    return {path: _BLOB_CACHE[oid] for path, oid in files_to_fetch}


def snapshot(commit: str, encoder, subject: str, date: str) -> dict:
    data = count_tree(git_revision_files(commit), encoder)
    data['sha'] = commit
    data['subject'] = subject
    data['date'] = date
    return data


def working(encoder) -> dict:
    files: dict[str, bytes] = {}
    for group in ('stage0', 'bootstrap', 'src', 'runtime', 'docs', 'stage1'):
        folder = ROOT / group
        if not folder.is_dir():
            continue
        for file in folder.rglob('*'):
            if file.is_file():
                name = file.relative_to(ROOT).as_posix()
                if classify(name):
                    # Compare the WORKTREE to Git blob objects, not to the
                    # OS-specific checkout representation. Git stores these
                    # text files with LF; Windows may check them out as CRLF.
                    files[name] = file.read_bytes().replace(bytes([13, 10]), bytes([10]))
    data = count_tree(files, encoder)
    data['sha'] = 'WORKTREE'
    data['date'] = ''
    data['subject'] = 'uncommitted working tree (LF normalized, not a validated commit)'
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--history', type=int, default=10, help='number of first-parent Git commits to measure (default 10)')
    ap.add_argument('--working-tree', action='store_true', help='also count uncommitted tracked and untracked compiler source')
    args = ap.parse_args()
    if args.history < 1 or args.history > 500:
        ap.error('history must be from 1 to 500')
    try:
        import tiktoken
    except ImportError as e:
        raise RuntimeError('optional token measurement dependency missing: pip install tiktoken==0.12.0') from e
    encoder = tiktoken.get_encoding(ENCODING)
    # One metadata query for every commit; Git show per commit is unnecessary.
    rows = git('log', '--first-parent', '--max-count=' + str(args.history),
               '--format=%H%x09%s%x09%as', 'HEAD').decode('utf8').splitlines()
    heads = [row.split(chr(9), 2) for row in rows if row.strip()]
    if any(len(head) != 3 for head in heads):
        raise RuntimeError('malformed Git commit metadata')
    points = [snapshot(sha, encoder, subject, date)
              for sha, subject, date in reversed(heads)]
    if args.working_tree:
        points.append(working(encoder))
    report = {'schema': 1, 'tokenizer': ENCODING, 'tiktoken_version': tiktoken.__version__,
              'scope': 'stage0 or bootstrap Python, stage2 src/*.dp (and historical *.qi) and runtime/*, docs/AI_SPEC.md; frozen stage1/ separately',
              'commits': points}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', 'utf8')
    print('Commit    Qi tokens    ΔQi    Qi LOC  ΔLOC  Runtime tokens  AI_SPEC tokens  Spec lines  Subject')
    previous = None
    for point in points:
        totals = point['tokens']
        qi = totals['stage2_qi']
        spec = totals['ai_spec']
        dq = qi - previous['tokens']['stage2_qi'] if previous else None
        loc = point['lines']['stage2_qi']['code']
        dloc = loc - previous['lines']['stage2_qi']['code'] if previous else None
        label = point['sha'][:8]
        print(f'{label:<9} {qi:>9} {dq if dq is not None else "—":>6} {loc:>9} {dloc if dloc is not None else "—":>5} {totals["stage2_runtime"]:>15} {spec:>15} {point["lines"]["ai_spec"]["physical"]:>11}  {point["subject"][:50]}')
        previous = point
    print("Bootstrap Python: {} tokens; {} code LOC".format(points[-1]["tokens"]["stage0_python"], points[-1]["lines"]["stage0_python"]["code"]))
    print("Frozen Stage1 (excluded): {} tokens; {} code LOC".format(points[-1]["tokens"]["frozen_stage1"], points[-1]["lines"]["frozen_stage1"]["code"]))
    print('LOC convention: physical lines; code excludes blank and whole-line comments.')
    compiled = ROOT / 'build' / 'metrics' / 'bootstrap.json'
    if compiled.is_file():
        try:
            b = json.loads(compiled.read_text('utf8'))
            if b.get('schema') in (1, 2, 3, 4) and b.get('fixed_point') is True:
                report['latest_local_bootstrap'] = b
                OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + chr(10), 'utf8')
                print(f"Latest measured bootstrap (platform={b['platform']}, not historical): {b['total_seconds']:.3f}s")
                for key in (*b.get('frozen_stages', ['seed', 'stage1']), 'stage2_gen1', 'stage2_gen2', 'stage2_gen3'):
                    if key not in b['stages']:
                        continue
                    rec = b['stages'][key]
                    elapsed = f"{rec['seconds']:.3f}s" if rec['seconds'] is not None else "cached (not executed)"
                    print(f"  {key:<13} {elapsed}, {rec['bytes']:,} bytes")
        except (OSError, ValueError, KeyError):
            print('Warning: cannot read latest bootstrap measurements; Git history is still valid')
    print(f'Output: {OUTPUT.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, UnicodeError, OSError) as exc:
        print(f'STAGE2 METRIC FAIL: {exc}', file=sys.stderr)
        sys.exit(1)
