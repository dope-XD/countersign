"""Qwen3-ASR (Alibaba Qwen, Apache 2.0) for ml/eval/asr_bakeoff.py. It runs in its own environment, .venv-asr, because
the qwen-asr package pins an older transformers than the training environment's. It is standalone: no repo imports.

    py -3.12 -m venv .venv-asr
    .venv-asr/Scripts/python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
    .venv-asr/Scripts/python -m pip install qwen-asr
    .venv-asr/Scripts/python ml/eval/qwen_asr_worker.py --model Qwen/Qwen3-ASR-0.6B --inp segs.npz --out texts.json

Input: an .npz of 16 kHz float32 speech segments, one array per key. Output: {"texts": {key: text}, "languages":
{key: language}, "decode_seconds": s}, where decode_seconds leaves out loading the model. The language is detected
per segment (Qwen3-ASR's own detection), as the server would have to: a call can be Hindi, English or both.
"""

from __future__ import annotations

import argparse
import json
import time

import numpy as np
import torch


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--device", default="cpu", help="cpu, or cuda when the GPU is free")
    ap.add_argument("--dtype", default="bfloat16", choices=["bfloat16", "float32"], help="bf16 halves the RAM; Zen 4 / AVX-512 runs it natively")
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    from qwen_asr import Qwen3ASRModel

    model = Qwen3ASRModel.from_pretrained(a.model, dtype=getattr(torch, a.dtype), device_map=a.device, max_inference_batch_size=a.batch, max_new_tokens=256)
    segs = dict(np.load(a.inp))
    keys = sorted(segs, key=lambda k: len(segs[k]))  # similar lengths together: less padding per batch
    texts, langs = {}, {}
    t0 = time.perf_counter()
    for i in range(0, len(keys), a.batch):
        chunk = keys[i : i + a.batch]
        out = model.transcribe(audio=[(segs[k].astype(np.float32), 16000) for k in chunk], language=None)
        for k, r in zip(chunk, out, strict=True):
            texts[k], langs[k] = r.text.strip(), getattr(r, "language", "")
        print(f"{min(i + a.batch, len(keys))}/{len(keys)} segments", flush=True)
    secs = time.perf_counter() - t0
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"texts": texts, "languages": langs, "decode_seconds": secs}, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
