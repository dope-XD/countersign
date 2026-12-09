"""The laptop's AI-voice check: DF-Arena 1B (XLS-R 1B + Conformer, Idiap 2026) with our own head on top.

    windows of speech (4 s, 16 kHz) ──► DF-Arena 1B ──► P(AI) from its own classifier
                                              └─► its 1280-d call embedding ──► our head (models/voiceguard/head.json)

Why this model: on the Speech DF Arena leaderboard it is the strongest open detector with published numbers, and it
was trained on today's generators (MLAAD's multilingual TTS, Codecfake's codec-language-model voices, SpoofCeleb),
not only ASVspoof 2019's old TTS that the phone's small model learned. Our head (ml/voiceguard.py) is fitted on top
of its embedding with Indian speakers and modern clones, each sent through a phone line, so that a real person on a
crackly G.711 call doesn't read as AI.

A call is flagged only when several windows agree (CallVoice), never on one window.

Weights: Speech-Arena-2025/DF_Arena_1B_V_1 in models/hf/df_arena_1b (non-commercial licence: research and demo use).
Its code is loaded from that folder as it was reviewed (no `trust_remote_code` download at run time).
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
ARENA = ROOT / "models" / "hf" / "df_arena_1b"
XLSR_CONFIG = ROOT / "models" / "hf" / "xls-r-1b"
HEAD = ROOT / "models" / "voiceguard" / "head.json"
RATE = 16000
WINDOW = 64600  # ~4 s, what DF-Arena was trained on
DEFAULT_THRESHOLD = 0.5


def _load_package(path: Path):
    """The model's own code (backbone.py, conformer.py) as a package, with its XLS-R config read from disk."""
    name = "df_arena_1b_code"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path / "__init__.py", submodule_search_locations=[str(path)])
    if not (path / "__init__.py").exists():
        (path / "__init__.py").write_text("", encoding="utf-8")
    pkg = importlib.util.module_from_spec(spec)
    sys.modules[name] = pkg
    spec.loader.exec_module(pkg)
    backbone = importlib.import_module(f"{name}.backbone")
    from transformers import Wav2Vec2Config

    class _LocalConfig:  # Wav2Vec2Config.from_pretrained("facebook/wav2vec2-xls-r-1b") without the network
        @staticmethod
        def from_pretrained(_name, **kw):
            return Wav2Vec2Config.from_pretrained(str(XLSR_CONFIG), **kw)

    backbone.Wav2Vec2Config = _LocalConfig
    return backbone


class ArenaModel:
    """DF-Arena 1B. `score(windows)` -> [(p_ai, embedding)]; batches on the GPU in half precision when there is one."""

    def __init__(self, path: Path = ARENA, device: str | None = None):
        import torch

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        # GPU: half precision. CPU: 8-bit weights in the linear layers (a quarter of the memory, fast integer maths),
        # unless COUNTERSIGN_CPU_FP32=1
        import os

        self.dtype = torch.float16 if self.device == "cuda" else torch.float32
        int8 = self.device == "cpu" and os.environ.get("COUNTERSIGN_CPU_FP32") != "1"
        backbone = _load_package(path)
        t0 = time.time()
        with torch.device("meta"):
            net = backbone.DF_Arena_1B()
        sd = torch.load(path / "pytorch_model.bin", map_location="cpu", mmap=True, weights_only=True)
        sd = {k.removeprefix("backbone."): v for k, v in sd.items() if k.startswith("backbone.")}
        missing, unexpected = net.load_state_dict(sd, strict=False, assign=True)
        if missing or unexpected:
            raise RuntimeError(f"DF-Arena weights don't match its code: missing {missing[:5]}, unexpected {unexpected[:5]}")
        if int8:
            net = torch.ao.quantization.quantize_dynamic(net.eval(), {torch.nn.Linear}, dtype=torch.qint8)
            del sd
        self.net = net.to(self.device, self.dtype).eval()
        self.lock = threading.Lock()
        self.version = "df-arena-1b-v1" + ("-int8" if int8 else "")
        log.info("DF-Arena 1B on %s (%s) in %.0f s", self.device, self.dtype, time.time() - t0)

    @staticmethod
    def fit(x: np.ndarray) -> np.ndarray:
        """Exactly WINDOW samples, as the model's feature extractor does: cut, or repeat a short clip."""
        if len(x) >= WINDOW:
            return x[:WINDOW]
        return np.tile(x, WINDOW // max(1, len(x)) + 1)[:WINDOW]

    def _forward(self, x):
        """The model's forward for a batch (its own forward takes one clip), also returning the class-token embedding."""
        net, torch = self.net, self.torch
        out = net.ssl_model(x)
        y0, full = net.get_attenF1D(out.hidden_states)
        y0 = net.sig(net.fc0(y0))
        y0 = y0.view(y0.shape[0], y0.shape[1], y0.shape[2], -1)
        full = torch.sum(full * y0, 1).unsqueeze(1)
        full = net.selu(net.first_bn(full)).squeeze(1)
        c = net.conformer
        h = full + c.positional_emb[:, : full.size(1), :]
        h = torch.cat([c.class_token.expand(h.shape[0], 1, -1), h], dim=1)
        for layer in c.encoder_blocks:
            h, _ = layer(h)
        emb = h[:, 0, :]
        return c.fc5(emb), emb

    def score(self, windows: list[np.ndarray], batch: int = 8) -> list[tuple[float, np.ndarray]]:
        torch = self.torch
        res: list[tuple[float, np.ndarray]] = []
        with self.lock, torch.inference_mode():
            for i in range(0, len(windows), batch):
                x = np.stack([self.fit(w.astype(np.float32)) for w in windows[i : i + batch]])
                logits, emb = self._forward(torch.from_numpy(x).to(self.device, self.dtype))
                p = torch.softmax(logits.float(), dim=-1)[:, 0]  # label 0 = spoof
                res += [(float(a), e) for a, e in zip(p.cpu().numpy(), emb.float().cpu().numpy(), strict=False)]
        return res


@dataclass
class Head:
    """Our head on DF-Arena's embedding: standardise, logistic. Without a fitted head, DF-Arena's own P(AI) is used."""

    mu: np.ndarray | None = None
    sd: np.ndarray | None = None
    w: np.ndarray | None = None
    b: float = 0.0
    threshold: float = DEFAULT_THRESHOLD
    sure: float = 0.9
    about: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = HEAD) -> Head:
        if not path.exists():
            return cls()
        j = json.loads(path.read_text(encoding="utf-8"))
        return cls(np.array(j["mu"], np.float32), np.array(j["sd"], np.float32), np.array(j["w"], np.float32), float(j["b"]),
                   float(j["threshold"]), float(j.get("sure", 0.9)), j.get("about", {}))  # fmt: skip

    @property
    def fitted(self) -> bool:
        return self.w is not None

    def p(self, arena_p: float, emb: np.ndarray) -> float:
        if not self.fitted:
            return arena_p
        z = (np.append(emb, logit(arena_p)) - self.mu) / self.sd
        return float(1 / (1 + np.exp(-(z @ self.w + self.b))))


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return float(np.log(p / (1 - p)))


class CallVoice:
    """The call's AI-voice state from its window scores. Flagged when 3 of the last 5 windows (about 12 s of speech)
    are over the threshold and their median is too, or when two windows in a row are near-certain (`sure`)."""

    def __init__(self, threshold: float = DEFAULT_THRESHOLD, sure: float = 0.9):
        self.threshold, self.sure = threshold, sure
        self.scores: list[float] = []
        self.flagged = False

    def add(self, ps: list[float]) -> bool:
        self.scores += ps
        last = self.scores[-5:]
        over = [p for p in last if p >= self.threshold]
        if len(over) >= 3 and float(np.median(last)) >= self.threshold:
            self.flagged = True
        if len(self.scores) >= 2 and all(p >= self.sure for p in self.scores[-2:]):
            self.flagged = True
        return self.flagged

    @property
    def score(self) -> float | None:
        return round(float(np.median(self.scores[-5:])), 3) if self.scores else None


class VoiceGuard:
    """DF-Arena + head, loaded once. `windows(audio)` cuts speech into the model's 4 s windows."""

    def __init__(self, device: str | None = None):
        self.model = ArenaModel(device=device)
        self.head = Head.load()
        self.version = self.model.version + ("+head" if self.head.fitted else "")

    def score(self, windows: list[np.ndarray]) -> list[float]:
        return [self.head.p(p, e) for p, e in self.model.score(windows)]

    @staticmethod
    def windows(audio: np.ndarray, hop: int = WINDOW) -> list[np.ndarray]:
        if len(audio) < RATE * 2:
            return []
        if len(audio) < WINDOW:
            return [audio]
        return [audio[i : i + WINDOW] for i in range(0, len(audio) - WINDOW + 1, hop)]

    def check(self, audio: np.ndarray) -> dict:
        """A whole recording: every window's score, and the answer (recording_flagged; a live call uses CallVoice)."""
        ps = self.score(self.windows(audio))
        return {"ai_voice": recording_flagged(ps, self.head.threshold, self.head.sure), "score": round(float(np.median(ps)), 3) if ps else None,
                "windows": [round(p, 3) for p in ps], "threshold": self.head.threshold, "model": self.version}  # fmt: skip


def recording_flagged(ps: list[float], threshold: float, sure: float) -> bool:
    """A whole recording is all the audio there will be, so it needn't wait for 3 windows: its median window is over
    the threshold, and either there are 2 or more windows or the one there is is near-certain. Long recordings must
    also pass the live rule (CallVoice), so a short stretch can't decide a long one."""
    if not ps or float(np.median(ps)) < threshold or (len(ps) == 1 and ps[0] < sure):
        return False
    if len(ps) >= 5:
        cv = CallVoice(threshold, sure)
        cv.add(ps)
        return cv.flagged
    return True
