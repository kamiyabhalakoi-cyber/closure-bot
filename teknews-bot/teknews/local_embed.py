# -*- coding: utf-8 -*-
"""embedding چندزبانهٔ سبک — ONNX کوانتیزه (int8) بدون torch؛ مناسب رم ~۲ گیگ.

مدل: paraphrase-multilingual-MiniLM-L12-v2 (≈۵۰ زبان از جمله فارسی) — ۳۸۴ بُعد.
"""
from __future__ import annotations

import threading

_MODEL_ID = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"
_lock = threading.Lock()
_sess = None
_tok = None


def _load():
    global _sess, _tok
    if _sess is None:
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer
        import onnxruntime as ort
        model = hf_hub_download(_MODEL_ID, "onnx/model_quantized.onnx")
        tok_path = hf_hub_download(_MODEL_ID, "tokenizer.json")
        _tok = Tokenizer.from_file(tok_path)
        _tok.enable_truncation(max_length=256)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1          # مصرف CPU/RAM کنترل‌شده
        opts.enable_cpu_mem_arena = False      # سقف رم پایین‌تر (مهم: sandbox 2GB)
        opts.enable_mem_pattern = False
        _sess = ort.InferenceSession(model, opts,
                                     providers=["CPUExecutionProvider"])
    return _sess, _tok


def embed_texts(texts: list) -> list:
    """بردارهای L2-نرمال‌شدهٔ ۳۸۴ بُعدی برای هر متن."""
    import numpy as np
    with _lock:
        sess, tok = _load()
        encs = tok.encode_batch([t[:1000] for t in texts])
        ids = [e.ids for e in encs]
        mask = [e.attention_mask for e in encs]
        max_len = max(len(i) for i in ids)
        pad_ids, pad_mask, pad_type = [], [], []
        for i, m in zip(ids, mask):
            k = max_len - len(i)
            pad_ids.append(i + [0] * k)
            pad_mask.append(m + [0] * k)
            pad_type.append([0] * max_len)
        names = {inp.name for inp in sess.get_inputs()}
        feed = {"input_ids": np.array(pad_ids, dtype=np.int64),
                "attention_mask": np.array(pad_mask, dtype=np.int64)}
        if "token_type_ids" in names:
            feed["token_type_ids"] = np.array(pad_type, dtype=np.int64)
        out = sess.run(None, feed)[0]          # [B, L, 384]
        m = np.array(pad_mask, dtype=np.float32)[..., None]
        vecs = (out * m).sum(axis=1) / m.sum(axis=1).clip(min=1e-9)
        vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True).clip(min=1e-9)
        return [v.tolist() for v in vecs]


def embed_one(text: str) -> list:
    return embed_texts([text])[0]
