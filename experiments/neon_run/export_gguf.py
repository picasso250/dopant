#!/usr/bin/env python3
"""Zero-dependency GGUF -> .nbin lossless exporter for neon_run (supports Qwen3 / Llama Q8_0 & F16/F32).

Reads a GGUF file (e.g. Qwen3-0.6B-Q8_0.gguf) directly so `neon_run` and `llama.cpp`
can be benchmarked apples-to-apples on the exact same quantized Q8_0 weights!
"""

from __future__ import annotations

import argparse
import pathlib
import struct
import time

import numpy as np

MAGIC = b"NEON"
VERSION = 1
QUANT_F32 = 0
QUANT_Q8_0 = 1
Q8_GROUP = 32

# GGUF value types
GGUF_TYPE_UINT8 = 0
GGUF_TYPE_INT8 = 1
GGUF_TYPE_UINT16 = 2
GGUF_TYPE_INT16 = 3
GGUF_TYPE_UINT32 = 4
GGUF_TYPE_INT32 = 5
GGUF_TYPE_FLOAT32 = 6
GGUF_TYPE_BOOL = 7
GGUF_TYPE_STRING = 8
GGUF_TYPE_ARRAY = 9
GGUF_TYPE_UINT64 = 10
GGUF_TYPE_INT64 = 11
GGUF_TYPE_FLOAT64 = 12

# GGML tensor types
GGML_TYPE_F32 = 0
GGML_TYPE_F16 = 1
GGML_TYPE_Q8_0 = 8
GGML_TYPE_BF16 = 30


def gpt2_unicode_to_bytes() -> dict[str, int]:
    bs = (
        list(range(ord("!"), ord("~") + 1))
        + list(range(ord("¡"), ord("¬") + 1))
        + list(range(ord("®"), ord("ÿ") + 1))
    )
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return {chr(c): b for b, c in zip(bs, cs)}


def decode_gpt2_piece(piece: str, u2b: dict[str, int]) -> bytes:
    out = bytearray()
    for ch in piece:
        b = u2b.get(ch)
        if b is not None:
            out.append(b)
        else:
            out.extend(ch.encode("utf-8"))
    return bytes(out)


def read_gguf_string(f) -> str:
    (n,) = struct.unpack("<Q", f.read(8))
    return f.read(n).decode("utf-8", errors="surrogateescape")


def read_gguf_value(f, vtype: int):
    if vtype == GGUF_TYPE_UINT8:
        return struct.unpack("<B", f.read(1))[0]
    if vtype == GGUF_TYPE_INT8:
        return struct.unpack("<b", f.read(1))[0]
    if vtype == GGUF_TYPE_UINT16:
        return struct.unpack("<H", f.read(2))[0]
    if vtype == GGUF_TYPE_INT16:
        return struct.unpack("<h", f.read(2))[0]
    if vtype == GGUF_TYPE_UINT32:
        return struct.unpack("<I", f.read(4))[0]
    if vtype == GGUF_TYPE_INT32:
        return struct.unpack("<i", f.read(4))[0]
    if vtype == GGUF_TYPE_FLOAT32:
        return struct.unpack("<f", f.read(4))[0]
    if vtype == GGUF_TYPE_BOOL:
        return struct.unpack("<?", f.read(1))[0]
    if vtype == GGUF_TYPE_STRING:
        return read_gguf_string(f)
    if vtype == GGUF_TYPE_UINT64:
        return struct.unpack("<Q", f.read(8))[0]
    if vtype == GGUF_TYPE_INT64:
        return struct.unpack("<q", f.read(8))[0]
    if vtype == GGUF_TYPE_FLOAT64:
        return struct.unpack("<d", f.read(8))[0]
    if vtype == GGUF_TYPE_ARRAY:
        elem_type, count = struct.unpack("<IQ", f.read(12))
        if elem_type == GGUF_TYPE_STRING:
            return [read_gguf_string(f) for _ in range(count)]
        fmts = {
            GGUF_TYPE_UINT8: ("B", 1),
            GGUF_TYPE_INT8: ("b", 1),
            GGUF_TYPE_UINT16: ("H", 2),
            GGUF_TYPE_INT16: ("h", 2),
            GGUF_TYPE_UINT32: ("I", 4),
            GGUF_TYPE_INT32: ("i", 4),
            GGUF_TYPE_FLOAT32: ("f", 4),
            GGUF_TYPE_BOOL: ("?", 1),
            GGUF_TYPE_UINT64: ("Q", 8),
            GGUF_TYPE_INT64: ("q", 8),
            GGUF_TYPE_FLOAT64: ("d", 8),
        }
        ch, sz = fmts[elem_type]
        raw = f.read(count * sz)
        return list(struct.unpack(f"<{count}{ch}", raw))
    raise ValueError(f"Unsupported GGUF value type: {vtype}")


def parse_gguf(path: pathlib.Path):
    with path.open("rb") as f:
        magic = f.read(4)
        assert magic == b"GGUF", f"Bad GGUF magic: {magic!r}"
        version, tensor_count, kv_count = struct.unpack("<IQQ", f.read(20))
        meta = {}
        for _ in range(kv_count):
            k = read_gguf_string(f)
            (vtype,) = struct.unpack("<I", f.read(4))
            meta[k] = read_gguf_value(f, vtype)
        tensors = {}
        for _ in range(tensor_count):
            name = read_gguf_string(f)
            (n_dims,) = struct.unpack("<I", f.read(4))
            dims = list(struct.unpack(f"<{n_dims}Q", f.read(8 * n_dims)))
            ttype, offset = struct.unpack("<IQ", f.read(12))
            tensors[name] = (dims, ttype, offset)
        alignment = int(meta.get("general.alignment", 32))
        pos = f.tell()
        rem = pos % alignment
        data_offset = pos + ((alignment - rem) % alignment)
    return version, meta, tensors, data_offset


def quantize_f32_to_nbin_q8(arr: np.ndarray) -> bytes:
    flat = np.ascontiguousarray(arr, dtype=np.float32).reshape(-1, Q8_GROUP)
    max_abs = np.max(np.abs(flat), axis=1)
    scales = np.where(max_abs > 0.0, max_abs / 127.0, 0.0).astype(np.float32)
    inv_scales = np.where(scales > 0.0, 1.0 / scales, 0.0).astype(np.float32)
    q = np.clip(np.rint(flat * inv_scales[:, None]), -127, 127).astype(np.int8)
    block_dtype = np.dtype([("scale", "<f4"), ("qs", "i1", (Q8_GROUP,))])
    out = np.empty(flat.shape[0], dtype=block_dtype)
    out["scale"] = scales
    out["qs"] = q
    return out.tobytes()


def read_tensor_f32(f, data_offset: int, info) -> np.ndarray:
    dims, ttype, off = info
    n_elems = 1
    for d in dims:
        n_elems *= d
    f.seek(data_offset + off)
    if ttype == GGML_TYPE_F32:
        return np.frombuffer(f.read(n_elems * 4), dtype="<f4").copy()
    if ttype == GGML_TYPE_F16:
        return np.frombuffer(f.read(n_elems * 2), dtype="<f2").astype("<f4")
    if ttype == GGML_TYPE_BF16:
        u16 = np.frombuffer(f.read(n_elems * 2), dtype="<u2").astype("<u4")
        return (u16 << 16).view("<f4")
    if ttype == GGML_TYPE_Q8_0:
        n_blocks = n_elems // Q8_GROUP
        src_dtype = np.dtype([("scale", "<f2"), ("qs", "i1", (Q8_GROUP,))])
        blocks = np.frombuffer(f.read(n_blocks * 34), dtype=src_dtype)
        scales = blocks["scale"].astype("<f4")[:, None]
        return (blocks["qs"].astype("<f4") * scales).reshape(-1)
    raise ValueError(f"Unsupported GGML tensor type for F32 read: {ttype}")


def read_tensor_nbin_q8(f, data_offset: int, info) -> bytes:
    dims, ttype, off = info
    n_elems = 1
    for d in dims:
        n_elems *= d
    assert n_elems % Q8_GROUP == 0
    f.seek(data_offset + off)
    if ttype == GGML_TYPE_Q8_0:
        # Exact lossless conversion: GGUF [f16 scale, 32 x i8] -> nbin [f32 scale, 32 x i8]
        n_blocks = n_elems // Q8_GROUP
        src_dtype = np.dtype([("scale", "<f2"), ("qs", "i1", (Q8_GROUP,))])
        dst_dtype = np.dtype([("scale", "<f4"), ("qs", "i1", (Q8_GROUP,))])
        src = np.frombuffer(f.read(n_blocks * 34), dtype=src_dtype)
        dst = np.empty(n_blocks, dtype=dst_dtype)
        dst["scale"] = src["scale"].astype("<f4")
        dst["qs"] = src["qs"]
        return dst.tobytes()
    arr = read_tensor_f32(f, data_offset, info)
    return quantize_f32_to_nbin_q8(arr)


def pad64(f) -> None:
    pos = f.tell()
    rem = pos & 63
    if rem:
        f.write(b"\x00" * (64 - rem))


def convert_gguf(gguf_path: pathlib.Path, out_path: pathlib.Path) -> None:
    t0 = time.perf_counter()
    ver, meta, tensors, data_offset = parse_gguf(gguf_path)
    arch = meta["general.architecture"]
    print(f"Parsed GGUF v{ver}: arch={arch}, tensors={len(tensors)}, data_offset={data_offset}")

    dim = int(meta[f"{arch}.embedding_length"])
    n_layers = int(meta[f"{arch}.block_count"])
    n_heads = int(meta[f"{arch}.attention.head_count"])
    n_kv_heads = int(meta[f"{arch}.attention.head_count_kv"])
    head_dim = int(meta.get(f"{arch}.attention.key_length", dim // n_heads))
    ffn_dim = int(meta[f"{arch}.feed_forward_length"])
    eps = float(meta[f"{arch}.attention.layer_norm_rms_epsilon"])
    rope_theta = float(meta.get(f"{arch}.rope.freq_base", 1000000.0))

    raw_tokens: list[str] = meta["tokenizer.ggml.tokens"]
    raw_merges: list[str] = meta.get("tokenizer.ggml.merges", [])
    token_types: list[int] = meta.get("tokenizer.ggml.token_type", [])
    vocab_size = len(raw_tokens)
    bos_id = int(meta.get("tokenizer.ggml.bos_token_id", 151643))
    eos_id = int(meta.get("tokenizer.ggml.eos_token_id", 151645))

    print(
        f"Config: dim={dim}, layers={n_layers}, heads={n_heads}/{n_kv_heads}, "
        f"head_dim={head_dim}, ffn={ffn_dim}, vocab={vocab_size}, eps={eps}, rope={rope_theta}, eos={eos_id}"
    )

    u2b = gpt2_unicode_to_bytes()
    tok_to_id = {s: i for i, s in enumerate(raw_tokens)}

    id_to_bytes: list[bytes] = []
    added: list[tuple[int, bytes]] = []
    for i, s in enumerate(raw_tokens):
        ttype = token_types[i] if i < len(token_types) else 1
        # Control / user-defined special tokens (GGUF token_type 3 = control, 4 = user_defined)
        if ttype in (3, 4) or (s.startswith("<|") and s.endswith("|>")):
            b = s.encode("utf-8")
            id_to_bytes.append(b)
            added.append((i, b))
        else:
            id_to_bytes.append(decode_gpt2_piece(s, u2b))

    merges: list[tuple[int, int, int]] = []
    for m in raw_merges:
        parts = m.split(" ", 1)
        if len(parts) != 2:
            continue
        a_s, b_s = parts
        ab_s = a_s + b_s
        ia = tok_to_id.get(a_s)
        ib = tok_to_id.get(b_s)
        iab = tok_to_id.get(ab_s)
        if ia is not None and ib is not None and iab is not None:
            merges.append((ia, ib, iab))

    print(f"Tokenizer: vocab={len(id_to_bytes)}, merges={len(merges)}, added={len(added)}")

    # Check if output.weight exists (untied) or tied to token_embd.weight
    has_output = "output.weight" in tensors
    print(f"Tied embeddings: {not has_output}")
    assert not has_output, "Untied output.weight not yet wired in .nbin v1"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with gguf_path.open("rb") as fin, out_path.open("wb") as fout:
        header = struct.pack(
            "<4sIIIIIIIIIIIIIff",
            MAGIC,
            VERSION,
            QUANT_Q8_0,
            dim,
            n_layers,
            n_heads,
            n_kv_heads,
            head_dim,
            1,  # n_experts = 1 (dense)
            1,  # top_k = 1
            ffn_dim,
            vocab_size,
            bos_id,
            eos_id,
            eps,
            rope_theta,
        )
        assert len(header) == 64
        fout.write(header)

        fout.write(struct.pack("<III", len(id_to_bytes), len(merges), len(added)))
        for b in id_to_bytes:
            fout.write(struct.pack("<H", len(b)))
            fout.write(b)
        for a, b, ab in merges:
            fout.write(struct.pack("<III", a, b, ab))
        for tid, b in added:
            fout.write(struct.pack("<IH", tid, len(b)))
            fout.write(b)

        pad64(fout)
        # 1) embed_tokens (also used as lm_head)
        fout.write(read_tensor_nbin_q8(fin, data_offset, tensors["token_embd.weight"]))

        # 2) Per-layer weights matching neon_run's exact layout
        ones_hd = np.ones(head_dim, dtype="<f4").tobytes()
        zero_router = np.zeros(dim, dtype="<f4").tobytes()
        for l in range(n_layers):
            p = f"blk.{l}"
            fout.write(read_tensor_f32(fin, data_offset, tensors[f"{p}.attn_norm.weight"]).astype("<f4").tobytes())
            fout.write(read_tensor_f32(fin, data_offset, tensors[f"{p}.ffn_norm.weight"]).astype("<f4").tobytes())
            if f"{p}.attn_q_norm.weight" in tensors:
                fout.write(read_tensor_f32(fin, data_offset, tensors[f"{p}.attn_q_norm.weight"]).astype("<f4").tobytes())
                fout.write(read_tensor_f32(fin, data_offset, tensors[f"{p}.attn_k_norm.weight"]).astype("<f4").tobytes())
            else:
                fout.write(ones_hd)
                fout.write(ones_hd)

            fout.write(read_tensor_nbin_q8(fin, data_offset, tensors[f"{p}.attn_q.weight"]))
            fout.write(read_tensor_nbin_q8(fin, data_offset, tensors[f"{p}.attn_k.weight"]))
            fout.write(read_tensor_nbin_q8(fin, data_offset, tensors[f"{p}.attn_v.weight"]))
            fout.write(read_tensor_nbin_q8(fin, data_offset, tensors[f"{p}.attn_output.weight"]))
            fout.write(zero_router)  # unused router placeholder (n_experts=1)
            fout.write(read_tensor_nbin_q8(fin, data_offset, tensors[f"{p}.ffn_gate.weight"]))
            fout.write(read_tensor_nbin_q8(fin, data_offset, tensors[f"{p}.ffn_up.weight"]))
            fout.write(read_tensor_nbin_q8(fin, data_offset, tensors[f"{p}.ffn_down.weight"]))

        # 3) Final norm
        fout.write(read_tensor_f32(fin, data_offset, tensors["output_norm.weight"]).astype("<f4").tobytes())

    dt = time.perf_counter() - t0
    sz = out_path.stat().st_size
    print(f"Converted {out_path}: {sz:,} bytes ({sz / (1024*1024):.1f} MiB) in {dt:.2f}s")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("gguf", type=pathlib.Path)
    ap.add_argument("out", type=pathlib.Path)
    args = ap.parse_args()
    convert_gguf(args.gguf, args.out)


if __name__ == "__main__":
    main()
