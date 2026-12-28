# Experiment index

Keep negative results, cancellations and incomplete runs alongside successful experiments. This is the inventory located on 2026-12-09, not a guarantee that every past trial has been recovered.

## Agent productivity

- [Tiny agent harness: pilot, A/B rounds 1–2, spec R3 and guidance R4](agent-harness/README.md) — seven runs, including permission and quota failures, and independent Qi R3/Go R4 acceptance.

## Earlier local reports

These reports are indexed, not copied or revalidated. Paths are relative to the projects directory (parent of this repository). Retain original directories or privately back them up.

| Experiment | Report | SHA-256 |
|---|---|---|
| JSON zero-shot | `qi-json-bench/REPORT.md` | `1cb136b16c64abd52b212c3990e1f0f54397d9d6bec1013dfad23e0d58f1b7e3` |
| JSON R2 | `qi-json-bench-r2/REPORT.md` | `673726abe7c5d0b486bbeb4a4aaa7005a8d9824a84aa355d2745606e1f22d474` |
| JSON R2 DS | `qi-json-bench-r2-ds/REPORT.md` | `262f1be29ce5baed5bc2a09e4d597af74da6fd862801e04cc97a0a6ee414f6a5` |
| JSON R3 | `qi-json-bench-r3/REPORT.md` | `f622e6b5be0339375da72772c353076676a80c784e0df68e0340dbb71b5c0e73` |
| Agent Search | `qi-agent-search/FRICTION_REPORT.md` | `061c4732a7cb25fc71f00672e342e8393f04b9693e68f5d4f2946cadc55ab4d1` |
| Go stdlib port | `dopant-go-std-port/experiments/go_std_port/report.md` | `078d59ca01751183f2130c17992820a5875a530b6a7092206a39ae899e32d1a2` |

## Compiler and runtime experiments

- [dbrowse — 463 KB native Windows HTML + CSS + image + L1 JS browser (Flex + Inline layout)](dbrowse/README.md)
- [dgrep — original AVX2 fixed-string log search vs ripgrep 16.0.0 -F](dgrep/README.md)
- [Typed IR](typed-ir.md)
- [AES-GCM](aes_gcm/README.md)
- [AI quota GUI](ai_quota_gui/README.md)
- [Error effects](error-effects/README.md)
- [GPU SM89](gpu_sm89/README.md)
- [Lazyguard ETW](lazyguard_etw/README.md)
- [Win32 callbacks](dopant_win32_callback/README.md)
- [SSD dashboard (retired; historical results)](ssd_dashboard/README.md)
- [Direct Win32/GDI smoke test](gui_smoke/smoke.py)

## Minimum record

Before running: hypothesis, exact task and prompts, comparison groups, acceptance criteria, compiler/library revision or hashes, model/tool configuration and resource limits. After running: actual timing, token usage including cache, tool events, artifacts, independent acceptance and stop reason. Keep private raw logs with paths and hashes. Do not publish credentials or private transcripts. Mark missing data unknown. Separate provider status, actual deliverables and independent correctness. Separate observation from interpretation.

Use a new directory for each trial, preserve actual inputs as immutable snapshots, and never silently overwrite failed or cancelled runs. A short README or manifest plus machine-readable metrics is enough.
