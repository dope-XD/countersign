"""How long one utterance takes to transcribe, on the GPU and on the CPU: the number that decides how fast a live call
gets its verdict. Standalone (no repo imports), for the sherpa-onnx CUDA build in its own environment:

    py -3.11 -m venv .venv-sherpa-gpu
    .venv-sherpa-gpu/Scripts/python -m pip install "sherpa-onnx==2.0.1+cuda12.cudnn9" soundfile numpy -f https://k2-fsa.github.io/sherpa/onnx/cuda.html
    PATH="$PWD/.venv-llm/Lib/site-packages/torch/lib:$PATH" .venv-sherpa-gpu/Scripts/python ml/eval/asr_gpu_speed.py --provider cuda

(CUDA 12 and cuDNN 9 come from PyTorch's own copy in .venv-llm.) The audio is the comparison's rendered test calls
(data/datasets/tts_calls), cut into 8 s utterances, the longest a server utterance gets (engine/listener/live.py).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
ASR = ROOT / "data" / "datasets" / "asr"
TTS = ROOT / "data" / "datasets" / "tts_calls"
MODELS = {
    "omnilingual_1b": "sherpa-onnx-omnilingual-asr-1600-languages-1B-ctc-v2-int8-2026-02-05",
    "qwen3_asr_0.6b_onnx": "sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25",
}


def recognizer(name: str, provider: str, threads: int):
    import sherpa_onnx as so

    d = ASR / MODELS[name]
    if name.startswith("qwen3"):
        f = {p.name: str(p) for p in d.iterdir()}
        pick = lambda key: next(v for k, v in f.items() if key in k and k.endswith(".onnx"))  # noqa: E731
        return so.OfflineRecognizer.from_qwen3_asr(
            conv_frontend=pick("conv"), encoder=pick("encoder"), decoder=pick("decoder"), tokenizer=str(d / "tokenizer"),
            num_threads=threads, provider=provider, max_new_tokens=256,
        )  # fmt: skip
    return so.OfflineRecognizer.from_omnilingual_asr_ctc(model=str(d / "model.int8.onnx"), tokens=str(d / "tokens.txt"), num_threads=threads, provider=provider)


def utterances(n: int, seconds: float = 8.0) -> list[np.ndarray]:
    out = []
    for p in sorted(TTS.glob("*.mp3")):
        x, sr = sf.read(str(p), dtype="float32", always_2d=False)
        x = x.mean(axis=1) if x.ndim > 1 else x
        x = np.interp(np.arange(0, len(x), sr / 16000), np.arange(len(x)), x).astype(np.float32)
        step = int(seconds * 16000)
        out += [x[i : i + step] for i in range(0, len(x) - step + 1, step)]
        if len(out) >= n:
            break
    return out[:n]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="cuda")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--models", nargs="*", default=list(MODELS))
    a = ap.parse_args()
    utts = utterances(a.n)
    res = {}
    for m in a.models:
        rec = recognizer(m, a.provider, a.threads)
        for x in utts[:2]:  # warm-up
            s = rec.create_stream()
            s.accept_waveform(16000, x)
            rec.decode_stream(s)
        ms = []
        for x in utts:
            s = rec.create_stream()
            s.accept_waveform(16000, x)
            t = time.perf_counter()
            rec.decode_stream(s)
            ms.append(1000 * (time.perf_counter() - t))
        ms.sort()
        res[m] = {
            "provider": a.provider,
            "utterances": len(ms),
            "seconds_each": 8.0,
            "ms_median": round(ms[len(ms) // 2]),
            "ms_p90": round(ms[int(0.9 * len(ms))]),
            "rtf": round(statistics.mean(ms) / 8000, 3),
        }
        print(m, res[m], flush=True)
    out = ROOT / "models" / "eval" / f"asr_speed_{a.provider}.json"
    out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
