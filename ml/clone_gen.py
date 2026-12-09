"""Clone real speakers' voices with today's open voice-cloning models: the AI voices the laptop check must catch.

Runs inside one cloning engine's own environment (tools/lab.ps1 makes them; their packages clash with each other):

    python ml/clone_gen.py --engine f5 --refs data/clips/voiceguard/refs.json --out data/clips/voiceguard/clones
    python ml/clone_gen.py --engine chatterbox --refs ... --out ...

refs.json (written by `python -m ml.voiceguard refs`): reference clips of real FLEURS speakers with their transcripts,
the language, the split (train / test speakers) and the lines each clone must say. Standalone on purpose: it imports
nothing from this repo, so it runs in an environment that only has the cloning engine.

    f5          F5-TTS v1 (SWivid, flow matching): English. Zero-shot from a 5-10 s clip and its transcript.
    chatterbox  Chatterbox Multilingual (Resemble AI, MIT): Hindi and English, from a reference clip alone.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 16000


def resample(x: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR:
        return x.astype(np.float32)
    n = int(round(len(x) * SR / sr))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


class F5:
    langs = {"en"}

    def __init__(self, device: str):
        from f5_tts.api import F5TTS

        self.tts = F5TTS(device=device)

    def say(self, ref: dict, text: str, seed: int) -> tuple[np.ndarray, int]:
        wav, sr, _ = self.tts.infer(ref_file=ref["wav"], ref_text=ref["text"], gen_text=text, seed=seed, show_info=lambda *a, **k: None)
        return np.asarray(wav, dtype=np.float32), sr


class Chatterbox:
    langs = {"en", "hi"}

    def __init__(self, device: str):
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        self.tts = ChatterboxMultilingualTTS.from_pretrained(device=device)

    def say(self, ref: dict, text: str, seed: int) -> tuple[np.ndarray, int]:
        import torch

        torch.manual_seed(seed)
        wav = self.tts.generate(text, language_id=ref["lang"], audio_prompt_path=ref["wav"])
        return wav.squeeze().cpu().numpy().astype(np.float32), self.tts.sr


ENGINES = {"f5": F5, "chatterbox": Chatterbox}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=sorted(ENGINES))
    ap.add_argument("--refs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--device", default=None)
    a = ap.parse_args()
    import torch

    device = a.device or ("cuda" if torch.cuda.is_available() else "cpu")
    refs = json.loads(Path(a.refs).read_text(encoding="utf-8"))
    eng = ENGINES[a.engine](device)
    out = Path(a.out) / a.engine
    jobs = [(r, i, t) for r in refs if r["lang"] in eng.langs and a.engine in r["engines"] for i, t in enumerate(r["lines"])]
    print(f"{a.engine} on {device}: {len(jobs)} clips", flush=True)
    t0, done = time.time(), 0
    for r, i, text in jobs:
        p = out / r["split"] / r["id"] / f"{i}.flac"
        if p.exists():
            continue
        try:
            wav, sr = eng.say(r, text, seed=hash((r["id"], i)) & 0xFFFF)
        except Exception as e:  # noqa: BLE001 - one bad line must not stop the run
            print(f"  {r['id']} {i}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            continue
        x = resample(wav, sr)
        if len(x) < SR:
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        sf.write(p, x / max(1e-6, float(np.abs(x).max())) * 0.9, SR)
        done += 1
        if done % 20 == 0:
            print(f"  {done}/{len(jobs)} ({(time.time() - t0) / done:.1f} s each)", flush=True)
    print(f"{a.engine}: {done} new clips in {time.time() - t0:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
