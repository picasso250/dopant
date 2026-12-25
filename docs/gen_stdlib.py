#!/usr/bin/env python3
"""Generate docs/stdlib.html directly from `dopant doc` across all shipped std/ packages."""
from __future__ import annotations

from html import escape
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
QI = ROOT / "build" / ("dopant.exe" if sys.platform.startswith("win") else "dopant")
OUT = ROOT / "docs" / "stdlib.html"
GH_BASE = "https://github.com/picasso250/dopant/tree/master/"

# (group_title, [(pkg_path, short_label, tagline, note)])
GROUPS = [
    ("System & Runtime", [
        ("std/fs", "fs", "Files, handles, and directories", "Explicit-lifetime File handles (open/read/write/seek/truncate/sync/close) plus read_all, read_to_string, write_all, copy (no overwrite), create_dir_all, create_temp, mkdir_temp, remove_dir, append, list_names, stat, and rename."),
        ("std/path", "path", "Lexical path manipulation", "Pure lexical operations (clean/join/dir/base/ext/is_absolute) without touching the filesystem or resolving symlinks."),
        ("std/io", "io", "Synchronous byte streams", "First-class function adapters for memory, files, TCP, and stdin supporting read_into, read_exact, read_all, write_all, and copy."),
        ("std/os", "os", "Process, environment, and capture", "Provides platform, pid, args, getenv, cwd, chdir, mkdir, sleep_ms, stdin, plus target-explicit capture_argv / capture_command_line."),
        ("std/process", "process", "Sync and pollable child processes", "run inherits stdio and waits; capture collects bounded stdout across targets; spawn, try_wait, kill, and close manage non-blocking child lifecycles."),
        ("std/gc", "gc", "Explicit GC control and heap stats", "Manual collect(), boolean toggle set_auto(bool): bool (pair with defer), and heap counter snapshot stats()."),
        ("std/ffi", "ffi", "Raw memory and C / Win32 strings", "cstr/wstr reject embedded NUL bytes; load/store provide explicit unsafe fixed-width raw memory access."),
    ]),
    ("Data & Utilities", [
        ("std/bytes", "bytes", "Growable byte buffer", "Lightweight pure-Dopant Buffer with append(view[u8]), append_byte, to_text, snapshot, and clear."),
        ("std/strings", "strings", "Byte-oriented string utilities", "compare, contains, starts_with, ends_with, find (returns option[i64]), trim, split, join, replace_all, repeat, lower_ascii, and upper_ascii."),
        ("std/time", "time", "Wall clock, monotonic clock, RFC 3339", "UTC millisecond now_ms(), monotonic_ns(), and bounded RFC 3339 parsing and formatting (years 0001..9999)."),
        ("std/random", "random", "Seeded non-cryptographic PRNG", "Reproducible Park-Miller generator with rejection-sampled intn; not for cryptographic use."),
        ("std/math", "math", "Binary64 math primitives", "pi, e, abs, min, max, trunc, floor, ceil, is_nan, is_inf, and baseline SSE2 sqrt."),
        ("std/sort", "sort", "In-place heapsort", "O(n log n) worst-case, O(1) extra space, zero recursion: generic by[T](xs, less) plus i64s and strs."),
        ("std/flag", "flag", "Stateless CLI flag parser", "Register .bool / .i64 / .str, then call .parse(os.args()[1..]) or .parse_or_exit with no hidden globals."),
    ]),
    ("Networking", [
        ("std/net/url", "url", "URL parsing and escaping", "Preserves raw components (authority, userinfo, host, port) with separate path-segment, path, and form-query escaping."),
        ("std/net", "net", "Blocking IPv4 TCP and DNS", "connect accepts numeric IPv4; resolve_ipv4 returns deduplicated addresses via system resolver on Windows or hosts + bounded UDP DNS on Linux."),
    ]),
    ("Encoding & Hashing", [
        ("std/encoding/json", "json", "RFC 8259 JSON parser & emitter", "Strict UTF-8, no trailing data, depth limits, exact raw number preservation, and line/column/offset diagnostics."),
        ("std/encoding/csv", "csv", "RFC 4180 CSV parser & writer", "Strict quoting with line/column diagnostics for parse and stringify."),
        ("std/encoding/base64", "base64", "Strict RFC 4648 Base64", "Standard and URL-safe alphabets (padded and raw); rejects mixed alphabets, invalid padding, and non-canonical trailing bits."),
        ("std/encoding/hex", "hex", "Strict hexadecimal encoding", "Lowercase encode; decode accepts upper/lower case and rejects odd lengths or invalid digits."),
        ("std/encoding/utf8", "utf8", "Strict UTF-8 scalar codec", "Byte-indexed valid, decode, encode, count, sequence_width, and append; shared by JSON and UTF-16."),
        ("std/encoding/utf16", "utf16", "Strict UTF-8 / UTF-16 conversion", "Explicit LE/BE byte order with surrogate-pair validation and no implicit BOM or NUL handling."),
        ("std/encoding/binary", "binary", "Fixed-width endian codecs", "Explicit _le / _be helpers for u16, u32, and i64 over bounds-checked view[u8]."),
        ("std/crypto/rand", "rand", "OS cryptographic randomness", "Linux getrandom and Windows BCryptGenRandom with no weak fallback."),
        ("std/crypto/hmac", "hmac", "HMAC-SHA256 (RFC 2104)", "Built on std/crypto/sha256 for arbitrary key/message lengths; unaudited, no constant-time guarantee."),
        ("std/crypto/sha256", "sha256", "FIPS 180-4 SHA-256 (SHA-NI)", "Startup CPUID dispatch between native SHA-NI assembly and portable pure-Dopant fallback over view[u8]."),
        ("std/hash/crc32", "crc32", "IEEE CRC-32 / ISO-HDLC", "Streaming update(crc, view[u8]) and one-shot checksum(view[u8]) with portable fallback."),
    ]),
    ("Compression & Archives", [
        ("std/compress/flate", "flate", "RFC 1951 raw DEFLATE", "9-bit prefix tables + bulk LZ77 decoding with mandatory max_output cap against decompression bombs."),
        ("std/compress/gzip", "gzip", "RFC 1952 Gzip framing", "Deterministic single-member compression and bounded decompression with CRC32 and ISIZE verification."),
        ("std/archive/zip", "zip", "In-memory ZIP archives", "Stored/DEFLATE entries with strict relative-path validation and entry/output bounds."),
        ("std/archive/tar", "tar", "In-memory POSIX ustar", "Symmetric Entry / pack / unpack API that composes cleanly with std/compress/gzip."),
    ]),
]

KW = {"pub", "asm", "fun", "type", "enum", "let", "ret", "err", "if", "else", "for", "match", "defer", "pre", "post", "true", "false"}
TY = {"bool", "i64", "i32", "u8", "u16", "u32", "f32", "f64", "str", "void", "error", "list", "view", "map", "option", "result"}
TOK_RE = re.compile(r'("(?:\\.|[^"\\])*")|(\b[A-Za-z_][A-Za-z0-9_]*\b)')


def highlight_qi(src: str) -> str:
    out = []
    pos = 0
    for m in TOK_RE.finditer(src):
        if m.start() > pos:
            out.append(escape(src[pos:m.start()]))
        if m.group(1):
            out.append(f'<span class="st">{escape(m.group(1))}</span>')
        else:
            w = m.group(2)
            if w in KW:
                out.append(f'<span class="kw">{w}</span>')
            elif w in TY or (w[0].isupper() and any(c.islower() for c in w)):
                out.append(f'<span class="ty">{w}</span>')
            elif m.end() < len(src) and src[m.end()] == "(":
                out.append(f'<span class="fn">{w}</span>')
            else:
                out.append(escape(w))
        pos = m.end()
    if pos < len(src):
        out.append(escape(src[pos:]))
    return "".join(out)


def split_blocks(doc_text: str) -> list[str]:
    """Split `dopant doc` output into logical top-level declaration blocks."""
    blocks: list[str] = []
    cur: list[str] = []
    depth = 0
    for line in doc_text.splitlines():
        if not line.strip():
            if cur and depth == 0:
                blocks.append("\n".join(cur))
                cur = []
            continue
        if depth == 0 and not cur and blocks and line[:1].isspace():
            cur = [blocks.pop(), line]
            depth += line.count("{") - line.count("}")
            if depth <= 0 and not line.strip().endswith("{"):
                blocks.append("\n".join(cur))
                cur = []
                depth = 0
            continue
        cur.append(line)
        depth += line.count("{") - line.count("}")
        if depth <= 0 and not line.strip().endswith("{"):
            blocks.append("\n".join(cur))
            cur = []
            depth = 0
    if cur:
        blocks.append("\n".join(cur))
    return blocks


def block_kind_and_name(block: str) -> tuple[str, str]:
    first = block.splitlines()[0].strip()
    m = re.match(r"^pub type ([A-Za-z0-9_]+)", first)
    if m:
        return "type", m.group(1)
    m = re.match(r"^pub enum ([A-Za-z0-9_]+)", first)
    if m:
        return "enum", m.group(1)
    m = re.match(r"^pub fun \([^)]*:\s*([A-Za-z0-9_]+)\)\s+([A-Za-z0-9_]+)", first)
    if m:
        return "method", f"{m.group(1)}.{m.group(2)}"
    m = re.match(r"^pub fun ([A-Za-z0-9_]+(?:\[[^\]]+\])?)", first)
    if m:
        return "fun", m.group(1)
    m = re.match(r'^pub asm "[^"]+" fun ([A-Za-z0-9_]+)', first)
    if m:
        return "fun", m.group(1)
    m = re.match(r"^pub let ([A-Za-z0-9_]+)", first)
    if m:
        return "const", m.group(1)
    return "decl", first


def run_doc(pkg: str, target: str) -> list[str]:
    proc = subprocess.run(
        [str(QI), "doc", pkg, "--target", target],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"dopant doc {pkg} --target {target} failed:\n{proc.stdout}\n{proc.stderr}")
    return split_blocks(proc.stdout)


def merge_target_blocks(win_blocks: list[str], lin_blocks: list[str]) -> list[tuple[str, str]]:
    """Return list of (block_text, platform_tag) where tag is '', 'windows', or 'linux'."""
    lin_set = set(lin_blocks)
    win_set = set(win_blocks)
    merged: list[tuple[str, str]] = []
    for b in win_blocks:
        merged.append((b, "" if b in lin_set else "windows"))
    for b in lin_blocks:
        if b not in win_set:
            merged.append((b, "linux"))
    return merged


def slug(pkg: str) -> str:
    return pkg.removeprefix("std/").replace("/", "-")


def build_html() -> str:
    if not QI.is_file():
        raise SystemExit(f"Missing compiler binary: {QI} (run `python build.py` first)")

    nav_parts: list[str] = []
    page_parts: list[str] = []
    total_pkgs = 0
    total_decls = 0

    for group_title, items in GROUPS:
        nav_parts.append(f'<div class="side-group"><div class="side-label">{escape(group_title)}</div>')
        for pkg, short, tagline, note in items:
            total_pkgs += 1
            pid = slug(pkg)
            decls = merge_target_blocks(run_doc(pkg, "windows"), run_doc(pkg, "linux"))
            total_decls += len(decls)
            active = " active" if total_pkgs == 1 else ""
            nav_parts.append(
                f'<a class="pkg-link{active}" data-pkg-link="{pid}" href="#{pid}">'
                f'<span class="pkg-name">{escape(pkg.removeprefix("std/"))}</span>'
                f'<span class="pkg-count">{len(decls)}</span></a>'
            )

            types_html: list[str] = []
            funs_html: list[str] = []
            chips_html: list[str] = []
            for block, plat in decls:
                kind, name = block_kind_and_name(block)
                sym_id = f"{pid}--{re.sub(r'[^A-Za-z0-9_.-]+', '-', name)}"
                plat_badge = f'<span class="plat-badge plat-{plat}">{plat} only</span>' if plat else ""
                card = (
                    f'<section class="api" id="{sym_id}" data-symbol="{escape(short + "." + name)}">'
                    f'<div class="api-head"><span class="kind kind-{kind}">{kind}</span>'
                    f'<h3><a href="#{sym_id}">{escape(name)}</a></h3>{plat_badge}</div>'
                    f'<pre class="sig"><code>{highlight_qi(block)}</code></pre>'
                    f'</section>'
                )
                chips_html.append(f'<a class="sym-chip" href="#{sym_id}">{escape(name)}</a>')
                if kind in ("type", "enum"):
                    types_html.append(card)
                else:
                    funs_html.append(card)

            sections = []
            if types_html:
                sections.append(f'<div class="decl-group"><h2>Types &amp; Enums</h2>{"".join(types_html)}</div>')
            if funs_html:
                sections.append(f'<div class="decl-group"><h2>Functions &amp; Methods</h2>{"".join(funs_html)}</div>')

            page_parts.append(
                f'<article class="page{active}" id="{pid}" data-package="{pid}" data-pkg-path="{escape(pkg)}">'
                f'<div class="page-hero">'
                f'<div class="eyebrow">PACKAGE · {escape(group_title)}</div>'
                f'<h1 class="pkg-title">{escape(pkg)} <small>{escape(tagline)}</small></h1>'
                f'<p class="lead">{escape(note)}</p>'
                f'<div class="meta-bar">'
                f'<code class="import-pill">import "{escape(pkg)}"</code>'
                f'<code class="cli-pill">$ dopant doc {escape(pkg)}</code>'
                f'<a class="src-link" href="{GH_BASE}{escape(pkg)}" target="_blank" rel="noopener">GitHub Source ↗</a>'
                f'</div>'
                f'<div class="sym-index">{"".join(chips_html)}</div>'
                f'</div>'
                f'{"".join(sections)}'
                f'</article>'
            )
        nav_parts.append("</div>")

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="Dopant Standard Library API Reference: extracted directly from source by dopant doc across all {total_pkgs} std/ packages.">
  <title>Standard Library · Dopant Documentation</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <style>
    :root {{
      --paper: #f1f0eb; --paper-2: #e7e6de; --panel: #faf9f5;
      --ink: #171b1b; --ink-soft: #434b48; --ink-muted: #5a6360;
      --accent: #6d9222; --accent-soft: rgba(183, 239, 72, 0.28);
      --green: #b7ef48; --green-soft: rgba(109, 146, 34, 0.14);
      --line: #d5d6ce;
      --code-bg: #171d1d; --code-surface: #202827; --code-border: #303a36; --code-fg: #e7eee8;
      --syn-kw: #d9a7fa; --syn-type: #9bc8ed; --syn-str: #b8dc83; --syn-fn: #f0b27d;
      --sans: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      --mono: "Cascadia Code", "SFMono-Regular", Consolas, monospace;
    }}
    html.dark {{
      --paper: #111515; --paper-2: #19201f; --panel: #151b1b;
      --ink: #eef2ee; --ink-soft: #b6c0ba; --ink-muted: #828e88;
      --accent: #b7ef48; --accent-soft: rgba(183, 239, 72, 0.16);
      --green: #b7ef48; --green-soft: rgba(183, 239, 72, 0.14);
      --line: #2a3330; --code-bg: #0c1010; --code-surface: #141a1a; --code-border: #26302d;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html {{ scroll-behavior: smooth; scroll-padding-top: 84px; }}
    body {{
      background: var(--paper); color: var(--ink); font: 15px/1.68 var(--sans);
      -webkit-font-smoothing: antialiased;
    }}
    a {{ color: inherit; text-decoration: none; }}
    .topline {{ height: 4px; background: var(--ink); }}
    .topbar {{
      position: sticky; top: 0; z-index: 40; height: 64px;
      background: var(--panel); border-bottom: 1px solid var(--line);
    }}
    .top-inner {{
      max-width: 1380px; height: 100%; margin: 0 auto; padding: 0 24px;
      display: flex; align-items: center; gap: 20px;
    }}
    .brand {{ display: flex; align-items: center; gap: 11px; font-weight: 780; white-space: nowrap; letter-spacing: -0.04em; }}
    .brand-mark {{
      width: 29px; height: 29px; background: var(--green); border: 1.5px solid #171b1b;
      display: grid; place-items: center;
    }}
    .brand-mark svg {{ width: 19px; height: 19px; }}
    .brand-name {{ font: 800 17px var(--sans); }}
    .brand-sub {{ font: 600 12px var(--mono); color: var(--ink-muted); padding-left: 11px; border-left: 1px solid var(--line); letter-spacing: 0; }}
    .search-shell {{ position: relative; flex: 1; max-width: 420px; }}
    .search {{
      width: 100%; height: 36px; padding: 0 36px 0 14px;
      border: 1px solid var(--line); background: var(--paper-2); color: var(--ink);
      font: 13px var(--mono); outline: 0;
    }}
    .search:focus {{ border-color: var(--ink); }}
    .search-kbd {{
      position: absolute; right: 10px; top: 8px; font: 11px var(--mono);
      color: var(--ink-muted); border: 1px solid var(--line); padding: 1px 6px;
    }}
    .search-results {{
      position: absolute; top: 40px; left: 0; right: 0; max-height: 380px; overflow-y: auto;
      background: var(--panel); border: 1.5px solid var(--ink);
      box-shadow: 6px 6px 0 rgba(23,27,27,0.18); padding: 6px; z-index: 60;
    }}
    .search-results[hidden] {{ display: none; }}
    .search-item {{ display: flex; justify-content: space-between; gap: 12px; padding: 8px 11px; font-size: 13px; }}
    .search-item:hover {{ background: var(--accent-soft); }}
    .search-item strong {{ font: 700 13px var(--mono); color: var(--ink); }}
    .search-item span {{ font-size: 12px; color: var(--ink-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    .search-empty {{ padding: 12px; font: 12.5px var(--mono); color: var(--ink-muted); }}
    .top-links {{ display: flex; align-items: center; gap: 18px; margin-left: auto; font-size: 13px; font-weight: 650; color: var(--ink-soft); white-space: nowrap; }}
    .top-links a:hover {{ color: var(--ink); }}
    .theme-btn {{
      border: 1px solid var(--line); background: var(--paper-2); color: var(--ink);
      padding: 5px 10px; cursor: pointer; font: 13px var(--mono);
    }}
    .layout {{
      max-width: 1380px; margin: 0 auto; padding: 0 24px;
      display: grid; grid-template-columns: 256px minmax(0, 1fr); gap: 36px; align-items: start;
    }}
    .sidebar {{
      position: sticky; top: 64px; height: calc(100vh - 64px); overflow-y: auto;
      padding: 24px 16px 36px 0; border-right: 1px solid var(--line);
    }}
    .side-group {{ margin-bottom: 18px; }}
    .side-label {{
      font: 700 11px var(--mono); text-transform: uppercase; letter-spacing: 0.08em;
      color: var(--ink-muted); margin: 0 0 6px 10px;
    }}
    .pkg-link {{
      display: flex; align-items: center; justify-content: space-between;
      padding: 6px 10px; font: 500 13px var(--mono); color: var(--ink-soft);
      border-left: 2px solid transparent;
    }}
    .pkg-link:hover {{ background: var(--paper-2); color: var(--ink); }}
    .pkg-link.active {{ background: var(--accent-soft); color: var(--ink); font-weight: 700; border-left-color: var(--accent); }}
    .pkg-count {{ font-size: 11px; color: var(--ink-muted); }}
    .pkg-link.active .pkg-count {{ color: var(--accent); }}
    .side-foot {{
      margin-top: 20px; padding: 14px 10px 0; border-top: 1px dashed var(--line);
      font: 11.5px/1.7 var(--mono); color: var(--ink-muted);
    }}
    main {{ min-width: 0; padding: 32px 0 96px; }}
    .js-enabled .page {{ display: none; }}
    .js-enabled .page.active {{ display: block; }}
    .page-hero {{ padding-bottom: 24px; border-bottom: 1px solid var(--line); margin-bottom: 28px; }}
    .eyebrow {{ font: 700 11px var(--mono); letter-spacing: 0.1em; text-transform: uppercase; color: var(--accent); margin-bottom: 8px; }}
    .pkg-title {{ font: 800 clamp(26px, 3.6vw, 36px)/1.2 var(--mono); letter-spacing: -0.03em; margin-bottom: 10px; }}
    .pkg-title small {{ font: 500 16px var(--sans); color: var(--ink-muted); margin-left: 10px; letter-spacing: 0; }}
    .lead {{ font-size: 15px; color: var(--ink-soft); max-width: 780px; margin-bottom: 16px; }}
    .meta-bar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 16px; }}
    .import-pill, .cli-pill {{
      font: 12.5px var(--mono); padding: 6px 11px;
      border: 1px solid var(--line); background: var(--paper-2); color: var(--ink);
    }}
    .src-link {{
      font: 700 12px var(--mono); color: #171b1b; padding: 6px 11px;
      background: var(--green); border: 1px solid #171b1b;
    }}
    .src-link:hover {{ opacity: 0.9; }}
    .sym-index {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .sym-chip {{
      font: 12px var(--mono); padding: 3px 9px;
      border: 1px solid var(--line); background: var(--panel); color: var(--ink-soft);
    }}
    .sym-chip:hover {{ border-color: var(--ink); color: var(--ink); background: var(--accent-soft); }}
    .decl-group {{ margin-top: 28px; }}
    .decl-group h2 {{
      font: 700 12px var(--mono); text-transform: uppercase; letter-spacing: 0.08em;
      color: var(--ink-muted); margin-bottom: 14px;
    }}
    .api {{ margin-bottom: 16px; scroll-margin-top: 88px; }}
    .api-head {{ display: flex; align-items: center; gap: 10px; margin-bottom: 7px; }}
    .api-head h3 {{ font: 700 15.5px var(--mono); color: var(--ink); }}
    .api-head h3 a:hover {{ color: var(--accent); }}
    .kind {{
      font: 700 10px var(--mono); text-transform: uppercase; padding: 2px 7px;
      letter-spacing: 0.05em; border: 1px solid var(--line);
    }}
    .kind-type, .kind-enum {{ background: var(--accent-soft); color: var(--ink); border-color: var(--accent); }}
    .kind-fun, .kind-method {{ background: var(--paper-2); color: var(--ink-soft); }}
    .plat-badge {{
      font: 700 10.5px var(--mono); padding: 2px 8px;
      border: 1px solid var(--line); background: var(--paper-2); color: var(--ink-soft);
    }}
    .sig {{
      background: var(--code-bg); color: var(--code-fg); border: 1px solid var(--code-border);
      padding: 13px 16px; font: 13px/1.68 var(--mono);
      white-space: pre; overflow-x: auto;
    }}
    .kw {{ color: var(--syn-kw); }}
    .ty {{ color: var(--syn-type); }}
    .st {{ color: var(--syn-str); }}
    .fn {{ color: var(--syn-fn); }}
    @media (max-width: 860px) {{
      .layout {{ grid-template-columns: 1fr; gap: 18px; }}
      .sidebar {{
        position: static; height: auto; border-right: 0; border-bottom: 1px solid var(--line);
        padding: 14px 0; display: flex; flex-wrap: wrap; gap: 6px;
      }}
      .side-group {{ display: contents; }}
      .side-label, .side-foot, .brand-sub, .top-links a:not(:last-of-type) {{ display: none; }}
      .pkg-link {{ border: 1px solid var(--line); padding: 4px 9px; font-size: 12px; }}
      .pkg-count {{ display: none; }}
    }}
  </style>
</head>
<body>
<div class="topline"></div>
<header class="topbar">
  <div class="top-inner">
    <a class="brand" href="/"><span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M5 3.5h6.4a8.5 8.5 0 1 1 0 17H5v-17Z" stroke="#171b1b" stroke-width="2.2"/><path d="M9 8v8" stroke="#171b1b" stroke-width="2.2"/></svg></span><span class="brand-name">DOPANT</span><span class="brand-sub">std/ · {total_pkgs} packages</span></a>
    <div class="search-shell">
      <input id="search" class="search" type="search" placeholder="Search {total_pkgs} packages, functions, types…" aria-label="Search standard library" autocomplete="off">
      <span class="search-kbd">/</span>
      <div id="search-results" class="search-results" hidden></div>
    </div>
    <nav class="top-links">
      <a href="/">Home</a>
      <a href="/AI_SPEC.md">AI_SPEC.md</a>
      <a href="https://github.com/picasso250/dopant" target="_blank" rel="noopener">GitHub ↗</a>
      <button id="theme" class="theme-btn" type="button" title="Toggle dark mode">◐</button>
    </nav>
  </div>
</header>
<div class="layout">
  <aside class="sidebar" aria-label="Standard library packages">
    {"".join(nav_parts)}
    <div class="side-foot">Generated by <code>dopant doc</code><br>{total_pkgs} packages · {total_decls} declarations<br>Zero drift · Win &amp; Linux</div>
  </aside>
  <main id="content">
    {"".join(page_parts)}
  </main>
</div>
<script>
(() => {{
  'use strict';
  const pages = [...document.querySelectorAll('.page')];
  const links = [...document.querySelectorAll('[data-pkg-link]')];
  const pkgIds = new Set(pages.map(p => p.dataset.package));
  const defaultPkg = pages[0]?.dataset.package || 'fs';
  const search = document.getElementById('search');
  const results = document.getElementById('search-results');
  const themeBtn = document.getElementById('theme');
  const root = document.documentElement;

  let stored = null;
  try {{ stored = localStorage.getItem('dopant-docs-theme'); }} catch (_) {{}}
  if (stored === 'dark' || (!stored && window.matchMedia?.('(prefers-color-scheme: dark)').matches)) {{
    root.classList.add('dark');
  }}
  themeBtn?.addEventListener('click', () => {{
    root.classList.toggle('dark');
    try {{ localStorage.setItem('dopant-docs-theme', root.classList.contains('dark') ? 'dark' : 'light'); }} catch (_) {{}}
  }});

  document.body.classList.add('js-enabled');

  const norm = s => (s || '').toLowerCase().replace(/\\s+/g, ' ').trim();
  const index = [];
  for (const page of pages) {{
    const pid = page.dataset.package;
    const pkgPath = page.dataset.pkgPath || pid;
    const lead = page.querySelector('.lead')?.textContent || '';
    index.push({{ href: '#' + pid, title: pkgPath, desc: lead, hay: norm(pkgPath + ' ' + lead) }});
    for (const api of page.querySelectorAll('.api')) {{
      const sym = api.dataset.symbol || api.querySelector('h3')?.textContent || '';
      const sig = api.querySelector('.sig')?.textContent || '';
      index.push({{ href: '#' + api.id, title: sym, desc: sig.split('\\n')[0], hay: norm(pkgPath + ' ' + sym + ' ' + sig) }});
    }}
  }}

  function closeSearch() {{ results.hidden = true; results.replaceChildren(); }}
  function renderSearch() {{
    const q = norm(search.value);
    if (!q) {{ closeSearch(); return; }}
    const terms = q.split(' ').filter(Boolean);
    const hits = index.filter(e => terms.every(t => e.hay.includes(t))).slice(0, 14);
    results.replaceChildren();
    if (!hits.length) {{
      const div = document.createElement('div');
      div.className = 'search-empty';
      div.textContent = 'No matching APIs. Try read_all, set_auto, unpack, or view.';
      results.append(div);
    }} else {{
      for (const hit of hits) {{
        const a = document.createElement('a');
        a.className = 'search-item';
        a.href = hit.href;
        const strong = document.createElement('strong'); strong.textContent = hit.title;
        const span = document.createElement('span'); span.textContent = hit.desc;
        a.append(strong, span);
        a.addEventListener('click', () => {{ search.value = ''; closeSearch(); }});
        results.append(a);
      }}
    }}
    results.hidden = false;
  }}

  search.addEventListener('input', renderSearch);
  search.addEventListener('keydown', e => {{
    if (e.key === 'Escape') {{ closeSearch(); search.blur(); }}
    if (e.key === 'Enter') {{
      const first = results.querySelector('a');
      if (first) {{ e.preventDefault(); location.hash = first.getAttribute('href'); search.value = ''; closeSearch(); }}
    }}
  }});
  document.addEventListener('keydown', e => {{
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {{
      e.preventDefault(); search.focus(); search.select();
    }}
    if (e.key === 'Escape') closeSearch();
  }});
  document.addEventListener('click', e => {{ if (!e.target.closest('.search-shell')) closeSearch(); }});

  function pkgForHash(hashId) {{
    if (pkgIds.has(hashId)) return hashId;
    const base = hashId.split('--')[0];
    return pkgIds.has(base) ? base : defaultPkg;
  }}

  function navigate(initial = false) {{
    const hashId = decodeURIComponent(location.hash.slice(1)) || defaultPkg;
    const pkg = pkgForHash(hashId);
    for (const p of pages) p.classList.toggle('active', p.dataset.package === pkg);
    for (const a of links) a.classList.toggle('active', a.dataset.pkgLink === pkg);
    const target = document.getElementById(hashId) || document.getElementById(pkg);
    if (target && (!initial || location.hash)) {{
      requestAnimationFrame(() => target.scrollIntoView({{ block: 'start', behavior: 'instant' }}));
    }}
  }}

  window.addEventListener('hashchange', () => navigate(false));
  navigate(true);
}})();
</script>
</body>
</html>
"""


def main() -> None:
    html = build_html()
    OUT.write_text(html, encoding="utf-8", newline="\n")
    print(f"Generated {OUT} ({len(html):,} bytes)")


if __name__ == "__main__":
    main()
