#!/usr/bin/env python3
"""Export Neon-LM (MiniMind 193M Top-1 MoE) checkpoints into a single self-contained
flat .nbin file (F32 or Q8_0) for Dopant's zero-dependency native runtime `neon_run`,
and generate a PyTorch CPU golden reference (tokens, logits, tok/s).
"""

from __future__ import annotations

import argparse
import json
import pathlib
import struct
import sys
import time

import numpy as np
import torch

NEON_LM_REPO = pathlib.Path(r"C:\Users\MECHREV\projects\neon-lm\workspace\neon-lm")
DEFAULT_CKPT = NEON_LM_REPO / "out" / "e02b_grpo_v21_160.pth"
DEFAULT_CFG = NEON_LM_REPO / "configs" / "neon_v16k_193m_moe.json"
DEFAULT_TOK = NEON_LM_REPO / "model" / "tokenizer.json"

MAGIC = b"NEON"
VERSION = 1
QUANT_F32 = 0
QUANT_Q8_0 = 1
Q8_GROUP = 32


def pad64(f) -> None:
    pos = f.tell()
    rem = pos & 63
    if rem:
        f.write(b"\x00" * (64 - rem))


def quantize_q8_0(arr: np.ndarray) -> bytes:
    """Quantize a contiguous float32 array (last dim multiple of 32) into Q8_0 blocks:
    each 32 values -> 4-byte float32 scale + 32 signed int8 values = 36 bytes.
    """
    flat = np.ascontiguousarray(arr, dtype=np.float32).reshape(-1, Q8_GROUP)
    max_abs = np.max(np.abs(flat), axis=1)
    scales = np.where(max_abs > 0.0, max_abs / 127.0, 0.0).astype(np.float32)
    inv_scales = np.where(scales > 0.0, 1.0 / scales, 0.0).astype(np.float32)
    q = np.clip(np.rint(flat * inv_scales[:, None]), -127, 127).astype(np.int8)
    # Pack [f32 scale, 32 x i8] per block using a structured numpy dtype (fast!)
    block_dtype = np.dtype([("scale", "<f4"), ("qs", "i1", (Q8_GROUP,))])
    out = np.empty(flat.shape[0], dtype=block_dtype)
    out["scale"] = scales
    out["qs"] = q
    return out.tobytes()


def write_tensor(f, tensor: torch.Tensor, quant: int) -> None:
    arr = tensor.detach().cpu().float().contiguous().numpy()
    if quant == QUANT_Q8_0:
        assert arr.shape[-1] % Q8_GROUP == 0, f"bad shape for Q8_0: {arr.shape}"
        f.write(quantize_q8_0(arr))
    else:
        f.write(arr.astype("<f4").tobytes())


def write_f32_tensor(f, tensor: torch.Tensor) -> None:
    arr = tensor.detach().cpu().float().contiguous().numpy()
    f.write(arr.astype("<f4").tobytes())


def load_tokenizer_data(tok_path: pathlib.Path, vocab_size: int):
    tok = json.loads(tok_path.read_text(encoding="utf-8"))
    vocab_map: dict[str, int] = tok["model"]["vocab"]
    id_to_piece = [""] * vocab_size
    for piece, idx in vocab_map.items():
        if 0 <= idx < vocab_size:
            id_to_piece[idx] = piece

    # Decode <0xHH> byte-fallback tokens into raw bytes for fast runtime output,
    # while keeping exact UTF-8 pieces for encoding.
    id_to_bytes = []
    for i in range(vocab_size):
        p = id_to_piece[i]
        if len(p) == 6 and p.startswith("<0x") and p.endswith(">"):
            id_to_bytes.append(bytes([int(p[3:5], 16)]))
        else:
            id_to_bytes.append(p.encode("utf-8"))

    # Parse BPE merges into (left_id, right_id, merged_id)
    merges_raw = tok["model"]["merges"]
    merges: list[tuple[int, int, int]] = []
    for m in merges_raw:
        if isinstance(m, str):
            a_str, b_str = m.split(" ", 1)
        else:
            a_str, b_str = m[0], m[1]
        ab = a_str + b_str
        if a_str in vocab_map and b_str in vocab_map and ab in vocab_map:
            merges.append((vocab_map[a_str], vocab_map[b_str], vocab_map[ab]))

    added: list[tuple[int, bytes]] = []
    for item in tok.get("added_tokens", []):
        tid = int(item["id"])
        if 0 <= tid < vocab_size:
            added.append((tid, item["content"].encode("utf-8")))

    return id_to_bytes, merges, added


def export_model(ckpt_path: pathlib.Path, cfg_path: pathlib.Path, tok_path: pathlib.Path, out_path: pathlib.Path, quant: int) -> None:
    t0 = time.perf_counter()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    sd = torch.load(ckpt_path, map_location="cpu", weights_only=True)

    dim = int(cfg["hidden_size"])
    n_layers = int(cfg["num_hidden_layers"])
    n_heads = int(cfg["num_attention_heads"])
    n_kv_heads = int(cfg["num_key_value_heads"])
    head_dim = int(cfg["head_dim"])
    n_experts = int(cfg["num_experts"]) if cfg.get("use_moe") else 1
    top_k = int(cfg["num_experts_per_tok"]) if cfg.get("use_moe") else 1
    ffn_dim = int(cfg["moe_intermediate_size"] if cfg.get("use_moe") else cfg["intermediate_size"])
    vocab_size = int(cfg["vocab_size"])
    bos_id = int(cfg["bos_token_id"])
    eos_id = int(cfg["eos_token_id"])
    eps = float(cfg["rms_norm_eps"])
    rope_theta = float(cfg["rope_theta"])

    # Verify tie_word_embeddings holds in checkpoint
    emb = sd["model.embed_tokens.weight"]
    lm = sd["lm_head.weight"]
    tied = int(torch.equal(emb, lm))
    assert tied == 1, "Expected tied embed_tokens and lm_head weights"

    id_to_bytes, merges, added = load_tokenizer_data(tok_path, vocab_size)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        # 64-byte header (16 x 4 bytes)
        header = struct.pack(
            "<4sIIIIIIIIIIIIIff",
            MAGIC,
            VERSION,
            quant,
            dim,
            n_layers,
            n_heads,
            n_kv_heads,
            head_dim,
            n_experts,
            top_k,
            ffn_dim,
            vocab_size,
            bos_id,
            eos_id,
            eps,
            rope_theta,
        )
        assert len(header) == 64
        f.write(header)

        # Tokenizer section: vocab pieces, merges, added_tokens
        f.write(struct.pack("<III", len(id_to_bytes), len(merges), len(added)))
        for b in id_to_bytes:
            f.write(struct.pack("<H", len(b)))
            f.write(b)
        for a, b, ab in merges:
            f.write(struct.pack("<III", a, b, ab))
        for tid, b in added:
            f.write(struct.pack("<IH", tid, len(b)))
            f.write(b)

        pad64(f)
        # Weight section:
        # 1) embed_tokens (vocab_size, dim) -- also used as lm_head (tied)
        #    Store F32 copy for fast row lookup AND quantized/F32 matrix for lm_head.
        #    Wait: for Q8_0, storing embed_tokens in Q8_0 (36B/32) is tiny and fast to dequant 1 row!
        write_tensor(f, emb, quant)

        # 2) Per-layer weights in strict fixed order:
        #    input_layernorm (f32, dim)
        #    post_attention_layernorm (f32, dim)
        #    q_norm (f32, head_dim)
        #    k_norm (f32, head_dim)
        #    q_proj (quant, n_heads*head_dim, dim)
        #    k_proj (quant, n_kv_heads*head_dim, dim)
        #    v_proj (quant, n_kv_heads*head_dim, dim)
        #    o_proj (quant, dim, n_heads*head_dim)
        #    router gate (f32, n_experts, dim) -- tiny (4*512*4 = 8 KB), keep F32 for exact routing!
        #    for each expert e in 0..n_experts:
        #        gate_proj (quant, ffn_dim, dim)
        #        up_proj   (quant, ffn_dim, dim)
        #        down_proj (quant, dim, ffn_dim)
        for l in range(n_layers):
            p = f"model.layers.{l}"
            write_f32_tensor(f, sd[f"{p}.input_layernorm.weight"])
            write_f32_tensor(f, sd[f"{p}.post_attention_layernorm.weight"])
            write_f32_tensor(f, sd[f"{p}.self_attn.q_norm.weight"])
            write_f32_tensor(f, sd[f"{p}.self_attn.k_norm.weight"])
            write_tensor(f, sd[f"{p}.self_attn.q_proj.weight"], quant)
            write_tensor(f, sd[f"{p}.self_attn.k_proj.weight"], quant)
            write_tensor(f, sd[f"{p}.self_attn.v_proj.weight"], quant)
            write_tensor(f, sd[f"{p}.self_attn.o_proj.weight"], quant)
            write_f32_tensor(f, sd[f"{p}.mlp.gate.weight"])
            for e in range(n_experts):
                ep = f"{p}.mlp.experts.{e}"
                write_tensor(f, sd[f"{ep}.gate_proj.weight"], quant)
                write_tensor(f, sd[f"{ep}.up_proj.weight"], quant)
                write_tensor(f, sd[f"{ep}.down_proj.weight"], quant)

        # 3) Final norm (f32, dim)
        write_f32_tensor(f, sd["model.norm.weight"])

    dt = time.perf_counter() - t0
    sz = out_path.stat().st_size
    qname = "Q8_0" if quant == QUANT_Q8_0 else "F32"
    print(f"Exported {out_path} ({qname}): {sz:,} bytes ({sz / (1024*1024):.1f} MiB) in {dt:.2f}s")


@torch.no_grad()
def run_reference(ckpt_path: pathlib.Path, cfg_path: pathlib.Path, prompt_text: str, max_new: int, out_json: pathlib.Path) -> None:
    if str(NEON_LM_REPO) not in sys.path:
        sys.path.insert(0, str(NEON_LM_REPO))
    from transformers import AutoTokenizer
    from model.model_minimind import MiniMindConfig, MiniMindForCausalLM

    t_load0 = time.perf_counter()
    tok = AutoTokenizer.from_pretrained(str(NEON_LM_REPO / "model"))
    cfg_dict = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg = MiniMindConfig(**{k: v for k, v in cfg_dict.items() if k not in ("transformers_version", "model_type")})
    model = MiniMindForCausalLM(cfg)
    sd = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    model.load_state_dict(sd, strict=True)
    model.float().eval()
    load_s = time.perf_counter() - t_load0

    # Format chat prompt matching chat_server.py
    chat_prompt = f"<|im_start|>user\n{prompt_text}<|im_end|>\n<|im_start|>assistant\n"
    input_ids = tok.encode(chat_prompt, add_special_tokens=False)
    x = torch.tensor([input_ids], dtype=torch.long)

    # Prefill + greedy decode with KV cache
    t_gen0 = time.perf_counter()
    out = model(input_ids=x, use_cache=True)
    logits0 = out.logits[0, -1].float()
    top5_vals, top5_ids = torch.topk(logits0, 5)
    past = out.past_key_values
    next_id = int(torch.argmax(logits0).item())
    gen_ids = [next_id]
    for _ in range(max_new - 1):
        if next_id == cfg.eos_token_id:
            break
        out = model(input_ids=torch.tensor([[next_id]], dtype=torch.long), past_key_values=past, use_cache=True)
        past = out.past_key_values
        next_id = int(torch.argmax(out.logits[0, -1]).item())
        gen_ids.append(next_id)
    gen_s = time.perf_counter() - t_gen0

    decoded = tok.decode(gen_ids, skip_special_tokens=False)
    ref = {
        "prompt_text": prompt_text,
        "chat_prompt": chat_prompt,
        "input_ids": input_ids,
        "gen_ids": gen_ids,
        "decoded": decoded,
        "first_top5_ids": [int(i) for i in top5_ids.tolist()],
        "first_top5_vals": [round(float(v), 5) for v in top5_vals.tolist()],
        "pytorch_cpu_load_s": round(load_s, 3),
        "pytorch_cpu_gen_s": round(gen_s, 3),
        "pytorch_cpu_tok_per_s": round(len(gen_ids) / max(gen_s, 1e-6), 2),
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(ref, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"PyTorch CPU load: {load_s:.2f}s | decode {len(gen_ids)} tok in {gen_s:.2f}s ({ref['pytorch_cpu_tok_per_s']} tok/s)")
    print(f"input_ids ({len(input_ids)}): {input_ids}")
    print(f"first top5: {list(zip(ref['first_top5_ids'], ref['first_top5_vals']))}")
    print(f"gen_ids: {gen_ids}")
    print(f"decoded: {decoded!r}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", type=pathlib.Path, default=DEFAULT_CKPT)
    ap.add_argument("--cfg", type=pathlib.Path, default=DEFAULT_CFG)
    ap.add_argument("--tok", type=pathlib.Path, default=DEFAULT_TOK)
    ap.add_argument("--out-dir", type=pathlib.Path, default=pathlib.Path(r"C:\Users\MECHREV\projects\dopant\build\neon_run"))
    ap.add_argument("--prompt", default="写一个Python函数计算斐波那契数列")
    ap.add_argument("--max-new", type=int, default=48)
    ap.add_argument("--skip-f32", action="store_true")
    ap.add_argument("--skip-ref", action="store_true")
    args = ap.parse_args()

    export_model(args.ckpt, args.cfg, args.tok, args.out_dir / "neon-e02b-q8.nbin", QUANT_Q8_0)
    if not args.skip_f32:
        export_model(args.ckpt, args.cfg, args.tok, args.out_dir / "neon-e02b-f32.nbin", QUANT_F32)
    if not args.skip_ref:
        run_reference(args.ckpt, args.cfg, args.prompt, args.max_new, args.out_dir / "pytorch_ref.json")


if __name__ == "__main__":
    main()
