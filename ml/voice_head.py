"""Retrain the on-phone voice-clone check's head so it catches today's neural TTS, keeping the shipped backbone.

    python -m ml.voice_head gen      # AI voices: edge-tts (training voices + held-out voices), Piper (held-out), gTTS (calibration)
    python -m ml.voice_head embed    # pooled layer features of every clip, through the shipped int8 backbone (CPU, ~1.5 h)
    python -m ml.voice_head fit      # fit, calibrate, export models/voice_clone/voice.int8.onnx + voice.json, score held-out sets

Why: the head ml/voice_clone.py trained (layer-6 mean -> logistic) learned ASVspoof 2019's old TTS and IndicSynth, and
gives modern neural voices the same score as real people: edge-tts English 0.00-0.03, real FLEURS speakers 0.00-0.07.
No threshold separates those. The backbone (first 6 layers of AntiDeepfake W2V-Large, int8) is kept as it ships; only
the head changes, so no checkpoint or GPU is needed:
  features   mean and spread over time of every layer's output (6 x 2 x 1024), not only the last layer's mean
  data       the original sources (ASVspoof 2019 LA train, IndicSynth Hindi) plus edge-tts neural voices, against real
             FLEURS speakers in Hindi, English, Marathi and Tamil. Every clip goes through one random phone path, and
             on the speakerphone path real and AI voices both come out of a loudspeaker: on a live speakerphone call
             every caller does, so "sounds like a loudspeaker" must not mean "AI" (ml/voice_clone.py let it).
  held out   edge-tts voices never trained on (en-IN Prabhat, NeerjaExpressive, hi-IN Swara, ...), Piper VITS (a
             generator never trained on), FLEURS Bengali (a language never trained on), FLEURS Hindi validation and
             English test speakers, the spot-check kit and the demo's TTS lines.
  threshold  the equal-error point on gTTS vs real speakers set aside from training (as ml/voice_calibrate.py), so
             no test set chooses anything.

Data: data/datasets/vhead (FLEURS hi/en/mr/ta/bn parquet, IndicSynth Hindi shard 0, ASVspoof 2019 LA train), fetched
with huggingface_hub; clips and features in data/clips/voice_head (git-ignored). Licence of the weights unchanged:
CC BY-NC-SA 4.0 (AntiDeepfake), research and demo use.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import random
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import onnxruntime as ort  # first: imported after pyarrow or onnx, its DLLs crash on Windows

# isort: split
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
DS = ROOT / "data" / "datasets" / "vhead"
WORK = ROOT / "data" / "clips" / "voice_head"
VOICE = ROOT / "models" / "voice_clone"
EVAL = ROOT / "models" / "eval" / "voice_head.json"
PACK = ROOT / "data" / "pack" / "countersign-pack-v2.zip"
SR = 16000
SEED = 23
TRAIN_S = 6.0
TEST_S = 12.0
LAYERS = 6
CHANNELS = ("clean", "g711u", "ota+g711u")

EDGE_TRAIN = [
    "en-IN-NeerjaNeural", "hi-IN-MadhurNeural", "en-US-AriaNeural", "en-US-GuyNeural", "en-US-JennyNeural",
    "en-US-ChristopherNeural", "en-US-EricNeural", "en-US-MichelleNeural", "en-US-RogerNeural", "en-US-SteffanNeural",
    "en-US-AndrewMultilingualNeural", "en-US-BrianMultilingualNeural", "en-GB-LibbyNeural", "en-GB-RyanNeural",
    "en-GB-ThomasNeural", "en-AU-NatashaNeural", "bn-IN-BashkarNeural", "ta-IN-PallaviNeural", "mr-IN-AarohiNeural",
    "te-IN-MohanNeural", "gu-IN-DhwaniNeural", "kn-IN-GaganNeural", "ml-IN-SobhanaNeural", "ur-IN-GulNeural",
]  # fmt: skip
EDGE_DEV = {"en-US-GuyNeural", "ta-IN-PallaviNeural"}  # choose the head's settings, never fitted on
EDGE_TEST = [
    "en-IN-PrabhatNeural", "en-IN-NeerjaExpressiveNeural", "hi-IN-SwaraNeural", "en-US-AvaMultilingualNeural",
    "en-US-EmmaMultilingualNeural", "en-GB-SoniaNeural", "ta-IN-ValluvarNeural", "mr-IN-ManoharNeural",
]  # fmt: skip
PIPER_TEST = ["hi/hi_IN/pratham/medium/hi_IN-pratham-medium", "hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium", "en/en_US/lessac/high/en_US-lessac-high"]
GTTS_CAL = {"en-co.in": ("en", "co.in"), "en-com": ("en", "com"), "hi-co.in": ("hi", "co.in"), "hi-com": ("hi", "com")}


# ------------------------------------------------------------------ audio
def decode(b: bytes) -> np.ndarray | None:
    from engine.audio.codec import resample

    try:
        x, sr = sf.read(io.BytesIO(b), dtype="float32", always_2d=True)
    except Exception:
        return None
    x = x.mean(axis=1)
    return (resample(x, sr, SR) if sr != SR else x).astype(np.float32)


def trim(x: np.ndarray, frame: int = 320) -> np.ndarray:
    """Leading and trailing silence off (TTS pads both ends; the phone's speech gate drops it too)."""
    n = len(x) // frame
    if n == 0:
        return x
    e = (x[: n * frame].reshape(n, frame) ** 2).mean(axis=1)
    on = np.where(e > max(1e-6, 0.01 * e.max()))[0]
    return x[on[0] * frame : (on[-1] + 1) * frame] if len(on) else x


def gate(x: np.ndarray, frame: int = 320, rms: float = 300 / 32768) -> np.ndarray:
    """Loud-enough 20 ms frames only, as the phone keeps them (CallListener.collectVoice, VoiceCheck.speech): pauses
    and silence out, so "has pauses" can't stand in for "real". Unchanged if under 1 s of audio would be left."""
    n = len(x) // frame
    f = x[: n * frame].reshape(n, frame)
    keep = np.sqrt((f**2).mean(axis=1)) >= rms
    return f[keep].reshape(-1) if keep.sum() * frame >= SR else x


def parquet(rel: str) -> list[dict]:
    import pyarrow.parquet as pq

    return pq.read_table(DS / rel).to_pylist()


def fleurs(lang: str, split: str) -> str:
    return f"google__fleurs/parquet-data/{lang}/{split}-00000-of-00001.parquet"


# ------------------------------------------------------------------ gen: the AI voices
def _texts(lang: str, split: str, n: int) -> list[str]:
    rows = parquet(fleurs({"hi": "hi_in", "en": "en_us"}[lang], split))
    out = [r["raw_transcription"] for r in rows if 40 <= len(r["raw_transcription"] or "") <= 220]
    random.Random(SEED).shuffle(out)
    return out[:n]


def _tts_sets(*names: str) -> list:
    """Constants from ml/tts_sets.py without importing it (it pulls in torch, whose DLLs fail next to onnxruntime on Windows)."""
    import ast

    tree = ast.parse((ROOT / "ml" / "tts_sets.py").read_text(encoding="utf-8"))
    vals = {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name) and t.id in names}
    return [vals[n] for n in names]


def _edge_lang(voice: str) -> str:
    return "hi" if voice.startswith("hi-") else "en"


def gen() -> None:
    import edge_tts

    TEXT_EN, TEXT_HI, TEXT_HINGLISH, PIPER_WORKER = _tts_sets("TEXT_EN", "TEXT_HI", "TEXT_HINGLISH", "PIPER_WORKER")
    # training voices read FLEURS sentences from the training-real splits; held-out voices read our call lines
    train_txt = {"en": _texts("en", "validation", 24) + TEXT_HINGLISH[:2], "hi": _texts("hi", "test", 26)}
    test_txt = {"en": TEXT_EN + TEXT_HINGLISH + _texts("en", "test", 6), "hi": TEXT_HI + _texts("hi", "validation", 10)}
    jobs = [(v, i, t, "train") for v in EDGE_TRAIN for i, t in enumerate(train_txt[_edge_lang(v)])]
    jobs += [(v, i, t, "test") for v in EDGE_TEST for i, t in enumerate(test_txt[_edge_lang(v)][:20])]
    rng = random.Random(SEED)

    async def one(sem, v, i, t, _split):
        p = WORK / "edge-tts" / v / f"{i}.flac"
        if p.exists():
            return
        rate, pitch = f"{rng.randint(-12, 12):+d}%", f"{rng.randint(-8, 8):+d}Hz"
        async with sem:
            for _ in range(3):
                try:
                    buf = io.BytesIO()
                    async for c in edge_tts.Communicate(t, v, rate=rate, pitch=pitch).stream():
                        if c["type"] == "audio":
                            buf.write(c["data"])
                    x = decode(buf.getvalue())
                    if x is not None and len(x) > SR:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        sf.write(p, trim(x), SR)
                        return
                except Exception as e:
                    print(f"  edge {v} {i}: {type(e).__name__}", flush=True)
                await asyncio.sleep(2)

    async def run():
        sem = asyncio.Semaphore(6)
        await asyncio.gather(*(one(sem, *j) for j in jobs))

    asyncio.run(run())
    print(f"edge-tts: {sum(1 for _ in (WORK / 'edge-tts').rglob('*.flac'))} clips", flush=True)

    # Piper in its own process (its onnxruntime and torch don't mix on Windows; ml/tts_sets.py)
    for v in PIPER_TEST:
        name = v.rsplit("/", 1)[1]
        d = WORK / "piper" / name
        if d.exists() and any(d.iterdir()):
            continue
        todo = test_txt["hi" if name.startswith("hi_") else "en"][:20]
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, "-c", PIPER_WORKER, v, tmp], input=json.dumps(todo), text=True, encoding="utf-8", check=True)
            d.mkdir(parents=True, exist_ok=True)
            for i in range(len(todo)):
                x = decode(Path(f"{tmp}/{i}.wav").read_bytes())
                if x is not None:
                    sf.write(d / f"{i}.flac", trim(x), SR)
    print("piper: done", flush=True)

    from gtts import gTTS

    cal_txt = {"en": TEXT_EN + TEXT_HINGLISH, "hi": TEXT_HI + _texts("hi", "test", 5)[-5:]}
    for v, (lang, tld) in GTTS_CAL.items():
        for i, t in enumerate(cal_txt[lang][:15]):
            p = WORK / "gtts" / v / f"{i}.flac"
            if p.exists():
                continue
            buf = io.BytesIO()
            gTTS(t, lang=lang, tld=tld).write_to_fp(buf)
            x = decode(buf.getvalue())
            if x is not None:
                p.parent.mkdir(parents=True, exist_ok=True)
                sf.write(p, trim(x), SR)
    print("gtts: done", flush=True)


# ------------------------------------------------------------------ the item list
def items() -> list[dict]:
    """Every clip: id, where its audio is, label (1 = AI), group (speaker or voice), source, split."""
    rng = random.Random(SEED)
    out: list[dict] = []

    def add(src, label, split, ref, group):
        key = ref["file"] if "file" in ref else f"{ref['parquet']}#{ref['row']}"
        out.append({"id": f"{src}/{key}", "src": src, "label": label, "split": split, "ref": ref, "group": group})

    # real people
    for lang, split, use, n in (("hi_in", "test", "train", 418), ("en_us", "validation", "train", 394), ("mr_in", "validation", "train", 300),
                                ("ta_in", "validation", "train", 300), ("hi_in", "validation", "test", 239), ("en_us", "test", "test", 250),
                                ("bn_in", "validation", "test", 200)):  # fmt: skip
        rel = fleurs(lang, split)
        import pyarrow.parquet as pq

        idx = list(range(pq.ParquetFile(DS / rel).metadata.num_rows))
        rng.shuffle(idx)
        for k, i in enumerate(idx[:n]):
            s = use
            if use == "train":  # the tail of each training split: calibration (40 hi, 20 en) or dev (10%)
                if (lang == "hi_in" and k >= n - 40) or (lang == "en_us" and k >= n - 20):
                    s = "cal"
                elif k % 10 == 0:
                    s = "dev"
            add(f"fleurs_{lang}", 0, s, {"parquet": rel, "row": i}, f"fleurs_{lang}")
    # the original training sources
    asv = "Bisher__ASVspoof_2019_LA/data/train-00000-of-00001.parquet"
    if (DS / asv).exists():
        import pyarrow.parquet as pq

        meta = pq.read_table(DS / asv, columns=[c for c in pq.ParquetFile(DS / asv).schema_arrow.names if c != "audio"]).to_pylist()
        bona = [i for i, r in enumerate(meta) if str(r.get("system_id")) == "-" or r.get("key") == 0]
        spoof = sorted(set(range(len(meta))) - set(bona))
        for lab, pool in ((0, bona), (1, spoof)):
            for k, i in enumerate(rng.sample(pool, min(500, len(pool)))):
                add("asv19", lab, "dev" if k % 10 == 0 else "train", {"parquet": asv, "row": i}, "asv19")
    ind = "vdivyasharma__IndicSynth/Hindi/train-00000-of-00107.parquet"
    for k, i in enumerate(rng.sample(range(1925), 450)):
        add("indicsynth", 1, "dev" if k % 10 == 0 else "train", {"parquet": ind, "row": i}, "indicsynth")
    # generated
    for v in EDGE_TRAIN + EDGE_TEST:
        s = "test" if v in EDGE_TEST else "dev" if v in EDGE_DEV else "train"
        for p in sorted((WORK / "edge-tts" / v).glob("*.flac")):
            add("edge-tts", 1, s, {"file": str(p.relative_to(ROOT))}, v)
    for p in sorted((WORK / "piper").rglob("*.flac")):
        add("piper", 1, "test", {"file": str(p.relative_to(ROOT))}, p.parent.name)
    for p in sorted((WORK / "gtts").rglob("*.flac")):
        add("gtts", 1, "cal", {"file": str(p.relative_to(ROOT))}, p.parent.name)
    for p in sorted((ROOT / "data" / "kit").glob("voice_*.wav")):
        add("kit", int("_ai_" in p.name), "test", {"file": str(p.relative_to(ROOT))}, "kit")
    for p in sorted((ROOT / "data" / "demo" / "tts").glob("*.mp3")):
        add("demo-tts", 1, "test", {"file": str(p.relative_to(ROOT))}, "demo")
    return out


def audio(it: dict, cache: dict) -> np.ndarray | None:
    r = it["ref"]
    if "file" in r:
        return decode((ROOT / r["file"]).read_bytes())
    if r["parquet"] not in cache:
        import pyarrow.parquet as pq

        cache.clear()  # one parquet in memory at a time
        cache[r["parquet"]] = pq.read_table(DS / r["parquet"], columns=["audio"])
    a = cache[r["parquet"]].slice(r["row"], 1).to_pylist()[0]["audio"]
    return decode(a["bytes"] if isinstance(a, dict) else a)


# ------------------------------------------------------------------ embed
def backbone_path() -> Path:
    p = VOICE / "voice.int8.onnx"
    base = WORK / "backbone.int8.onnx"  # the shipped model as it was before this head: never overwritten
    if not base.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        if p.exists() and "head" not in json.loads((VOICE / "voice.json").read_text(encoding="utf-8")):
            base.write_bytes(p.read_bytes())
        else:
            with zipfile.ZipFile(PACK) as z:
                base.write_bytes(z.read("voice.int8.onnx"))
    return base


def layer_names() -> list[str]:
    return [f"/layers.{i}/Add_1_output_0" for i in range(LAYERS)]


def feature_session():
    import onnx

    m = onnx.load(str(backbone_path()))
    for n in layer_names():
        m.graph.output.append(onnx.helper.make_tensor_value_info(n, onnx.TensorProto.FLOAT, None))
    o = ort.SessionOptions()
    o.intra_op_num_threads = 8
    return ort.InferenceSession(m.SerializeToString(), o, providers=["CPUExecutionProvider"])


def pooled(s, x: np.ndarray) -> tuple[float, np.ndarray]:
    """(the old head's P(AI), [mean of layer 0..5, std of layer 0..5]) for one clip; the graph normalises the audio."""
    r = s.run(None, {"audio": x[None].astype(np.float32)})
    hs = [h[0] for h in r[1:]]
    return float(np.asarray(r[0]).reshape(-1)[0]), np.concatenate([h.mean(0) for h in hs] + [np.sqrt(h.var(0) + 1e-6) for h in hs])


def embed() -> None:
    from ml.augment.telephony import channel

    its = items()
    out = WORK / "feats.npz"
    done: dict = {}
    if out.exists():
        z = np.load(out, allow_pickle=True)
        done = {k: (o, f) for k, o, f in zip(z["keys"], z["old"], z["feats"], strict=False)}
    s = feature_session()
    cache: dict = {}
    keys, old, feats = list(done), [done[k][0] for k in done], [done[k][1] for k in done]
    its.sort(key=lambda it: str(it["ref"].get("parquet", "")))  # one parquet at a time
    for n, it in enumerate(its):
        chans = CHANNELS if it["split"] == "test" else ("g711u", "ota+g711u") if it["split"] == "cal" else (None,)
        todo = [c for c in chans if f"{it['id']}|{c}" not in done]
        if not todo:
            continue
        x = audio(it, cache)
        if x is None or len(x) < SR:
            continue
        rng = random.Random(f"{SEED}{it['id']}")
        if it["split"] in ("train", "dev"):
            n_ = int(TRAIN_S * SR)
            if len(x) > n_:
                st = rng.randrange(0, len(x) - n_)
                x = x[st : st + n_]
        else:
            x = x[: int(TEST_S * SR)]
        for c in todo:
            ch = c or rng.choice(CHANNELS)
            # genuine=False for everyone: on the speakerphone path real voices come out of a loudspeaker too
            y = x if ch == "clean" else channel(x, ch, seed=rng.randrange(1 << 30), genuine=False).astype(np.float32)
            o, f = pooled(s, gate(y))  # the phone gates what it receives, after the line
            keys.append(f"{it['id']}|{c}")
            old.append(o)
            feats.append(f.astype(np.float16))
        if n % 200 == 0:
            print(f"  {n}/{len(its)} {it['src']}", flush=True)
            np.savez(out, keys=np.array(keys), old=np.array(old), feats=np.stack(feats))
    np.savez(out, keys=np.array(keys), old=np.array(old), feats=np.stack(feats))
    print(f"embedded {len(keys)} clip-channels", flush=True)


# ------------------------------------------------------------------ fit + export
FEATURE_SETS = {  # name -> indices into the 12 pooled blocks (0-5 means, 6-11 stds)
    "last_mean": [5],
    "all_mean": list(range(6)),
    "all_mean_std": list(range(12)),
    "top3_mean_std": [3, 4, 5, 9, 10, 11],
}


def cols(blocks: list[int]) -> np.ndarray:
    return np.concatenate([np.arange(b * 1024, (b + 1) * 1024) for b in blocks])


def export(blocks: list[int], mu, sd, w, b, path: Path) -> None:
    """The shipped backbone, its old head cut off, then pooling + standardise + logistic, all fp32."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    m = onnx.load(str(backbone_path()))
    g = m.graph
    head = {"/ReduceMean_2", "/Sub_1", "/Div_1", "/Sigmoid"}
    keep = [n for n in g.node if n.name not in head and not n.name.startswith(("/lin/", "/Div_1_output_0"))]
    del g.node[:]
    g.node.extend(keep)
    used = {i for n in keep for i in n.input}
    for init in [i for i in g.initializer if i.name not in used]:
        g.initializer.remove(init)
    del g.output[:]
    nodes, parts = [], []
    for blk in blocks:
        h = layer_names()[blk % 6]
        if blk < 6:
            nodes.append(helper.make_node("ReduceMean", [h], [f"hm{blk}"], axes=[1], keepdims=0))
            parts.append(f"hm{blk}")
        else:
            nodes += [
                helper.make_node("ReduceMean", [h], [f"hk{blk}"], axes=[1], keepdims=1),
                helper.make_node("Sub", [h, f"hk{blk}"], [f"hd{blk}"]),
                helper.make_node("Mul", [f"hd{blk}", f"hd{blk}"], [f"hq{blk}"]),
                helper.make_node("ReduceMean", [f"hq{blk}"], [f"hv{blk}"], axes=[1], keepdims=0),
                helper.make_node("Add", [f"hv{blk}", "eps"], [f"he{blk}"]),
                helper.make_node("Sqrt", [f"he{blk}"], [f"hs{blk}"]),
            ]
            parts.append(f"hs{blk}")
    nodes += [
        helper.make_node("Concat", parts, ["pooled"], axis=1),
        helper.make_node("Sub", ["pooled", "head_mu"], ["zc"]),
        helper.make_node("Div", ["zc", "head_sd"], ["z"]),
        helper.make_node("MatMul", ["z", "head_w"], ["logit0"]),
        helper.make_node("Add", ["logit0", "head_b"], ["logit"]),
        helper.make_node("Sigmoid", ["logit"], ["p_ai"]),
    ]
    g.node.extend(nodes)
    g.initializer.extend(
        [
            numpy_helper.from_array(mu.astype(np.float32), "head_mu"),
            numpy_helper.from_array(sd.astype(np.float32), "head_sd"),
            numpy_helper.from_array(w.reshape(-1, 1).astype(np.float32), "head_w"),
            numpy_helper.from_array(np.array([b], dtype=np.float32), "head_b"),
        ]
    )
    if any(blk >= 6 for blk in blocks):
        g.initializer.append(numpy_helper.from_array(np.array(1e-6, dtype=np.float32), "eps"))
    g.output.append(helper.make_tensor_value_info("p_ai", TensorProto.FLOAT, [1, 1]))
    onnx.checker.check_model(m)
    onnx.save(m, str(path))


def fit() -> int:
    from sklearn.linear_model import LogisticRegression

    from ml.eval.metrics import eer, wilson

    z = np.load(WORK / "feats.npz", allow_pickle=True)
    its = {it["id"]: it for it in items()}
    rows = []
    for k, o, f in zip(z["keys"], z["old"], z["feats"], strict=False):
        iid, ch = str(k).rsplit("|", 1)
        if iid in its:
            rows.append((its[iid], ch, float(o), f))
    X = np.stack([r[3] for r in rows]).astype(np.float32)
    split = np.array([r[0]["split"] for r in rows])
    y = np.array([r[0]["label"] for r in rows])
    src = np.array([r[0]["src"] for r in rows])
    old = np.array([r[2] for r in rows])
    tr, dv, cal = split == "train", split == "dev", split == "cal"
    # each source counts the same in total, and real and AI weigh the same
    w = np.zeros(len(rows))
    for s_ in np.unique(src[tr]):
        for lab in (0, 1):
            m_ = tr & (src == s_) & (y == lab)
            if m_.any():
                w[m_] = 1.0 / m_.sum()
    for lab in (0, 1):
        w[tr & (y == lab)] *= 0.5 / w[tr & (y == lab)].sum()
    w *= tr.sum()

    def fit_one(c_, C):
        mu, sd = X[tr][:, c_].mean(0), X[tr][:, c_].std(0) + 1e-4
        lr = LogisticRegression(C=C, max_iter=3000)
        lr.fit((X[tr][:, c_] - mu) / sd, y[tr], sample_weight=w[tr])
        p = lambda m_: lr.predict_proba((X[m_][:, c_] - mu) / sd)[:, 1]  # noqa: E731
        return lr, mu, sd, p

    sweep = {}
    for name, blocks in FEATURE_SETS.items():
        for C in (0.0003, 0.001, 0.003, 0.01):
            _, _, _, p = fit_one(cols(blocks), C)
            pd_, pc = p(dv), p(cal)
            e_dev, e_cal = eer(pd_[y[dv] == 0], pd_[y[dv] == 1])[0], eer(pc[y[cal] == 0], pc[y[cal] == 1])[0]
            sweep[f"{name}@{C}"] = {"dev_eer": round(e_dev, 4), "cal_eer": round(e_cal, 4)}
            print(f"  {name:14s} C={C:<7} dev EER {100 * e_dev:5.1f}%  calibration EER {100 * e_cal:5.1f}%", flush=True)
    best = min(sweep, key=lambda k: (sweep[k]["dev_eer"] + sweep[k]["cal_eer"], FEATURE_SETS[k.split("@")[0]].__len__()))
    name, C = best.split("@")
    blocks = FEATURE_SETS[name]
    lr, mu, sd, p = fit_one(cols(blocks), float(C))
    pc = p(cal)
    e_cal, thr = eer(pc[y[cal] == 0], pc[y[cal] == 1])
    print(f"chose {name}, C={C}; threshold {thr:.3f} (calibration EER {100 * e_cal:.1f}%)", flush=True)

    # export, then check the ONNX model gives what numpy gives on a few held-out clips
    path = VOICE / "voice.int8.onnx"
    VOICE.mkdir(parents=True, exist_ok=True)
    export(blocks, mu, sd, lr.coef_[0], float(lr.intercept_[0]), path)
    s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    fs = feature_session()
    cache: dict = {}
    probe = [it for it in its.values() if it["split"] == "test"][::97][:6]
    gap = 0.0
    for it in probe:
        x = gate(audio(it, cache))[: int(TEST_S * SR)]
        got = float(s.run(None, {"audio": x[None]})[0].reshape(-1)[0])
        _, f = pooled(fs, x)
        ref = float(lr.predict_proba(((f[cols(blocks)] - mu) / sd)[None])[0, 1])
        gap = max(gap, abs(got - ref))
    assert gap < 0.02, f"exported head differs from the fitted one by {gap:.3f}"

    # held-out sets: old head vs new head, same clips, same channels
    te = split == "test"
    pt = p(te)
    groups = {
        "edge-tts, held-out voices": lambda it: it["src"] == "edge-tts",
        "Piper VITS (never trained on)": lambda it: it["src"] == "piper",
        "demo TTS lines": lambda it: it["src"] == "demo-tts",
        "kit AI voices": lambda it: it["src"] == "kit" and it["label"] == 1,
        "real: FLEURS Hindi validation": lambda it: it["src"] == "fleurs_hi_in",
        "real: FLEURS English test": lambda it: it["src"] == "fleurs_en_us",
        "real: FLEURS Bengali (never trained on)": lambda it: it["src"] == "fleurs_bn_in",
        "kit real voices": lambda it: it["src"] == "kit" and it["label"] == 0,
    }
    old_thr = 0.1
    tit = [r for r, t in zip(rows, te, strict=False) if t]
    res = {"sets": {}, "sweep": sweep}
    lines = [
        f"Head: {name} pooled over the 6 backbone layers, logistic C={C}; flagged at P(AI) >= {thr:.3f} (equal-error point on gTTS vs",
        f"real speakers set aside from training; EER there {100 * e_cal:.1f}%). Old head: layer-6 mean, flagged at >= {old_thr}.",
        "",
        "| Held-out set | Channel | Clips | Old head: flagged as AI | New head: flagged as AI |",
        "|---|---|---|---|---|",
    ]
    for gname, f_ in groups.items():
        for ch in CHANNELS:
            m_ = np.array([f_(r[0]) and r[1] == ch for r in tit])
            if not m_.any():
                continue
            po, pn = old[te][m_], pt[m_]
            ko, kn, n_ = int((po >= old_thr).sum()), int((pn >= thr).sum()), int(m_.sum())
            res["sets"][f"{gname} | {ch}"] = {
                "n": n_, "old_flagged": [ko, [round(v, 3) for v in wilson(ko, n_)]], "new_flagged": [kn, [round(v, 3) for v in wilson(kn, n_)]],
                "scores_new": [round(float(v), 4) for v in pn], "scores_old": [round(float(v), 4) for v in po],
            }  # fmt: skip
            lines.append(f"| {gname} | {ch} | {n_} | {100 * ko / n_:.0f}% ({ko}) | {100 * kn / n_:.0f}% ({kn}) |")
    for ch in CHANNELS:
        m_ = np.array([r[1] == ch for r in tit])
        yy = y[te][m_]
        eo = eer(old[te][m_][yy == 0], old[te][m_][yy == 1])[0]
        en = eer(pt[m_][yy == 0], pt[m_][yy == 1])[0]
        res["sets"][f"all held-out | {ch}"] = {"eer_old": round(eo, 4), "eer_new": round(en, 4)}
        lines.append(f"| all held-out (EER) | {ch} | {int(m_.sum())} | {100 * eo:.1f}% | {100 * en:.1f}% |")
    res["markdown"] = "\n".join(lines)

    meta = json.loads((VOICE / "voice.json").read_text(encoding="utf-8"))
    meta.update(
        {
            "threshold": round(float(thr), 4),
            "head": {
                "features": name, "C": float(C), "dims": int(len(mu)), "script": "ml/voice_head.py",
                "trained_on": sorted({str(s_) for s_ in src[tr]}), "train_clips": int(tr.sum()),
                "export_gap": round(gap, 5),
            },
            "calibration": {"set": "gTTS (en/hi, co.in/com) vs FLEURS hi/en speakers set aside, G.711 + speakerphone", "clips": int(cal.sum()), "eer": round(e_cal, 4), "rule": "equal-error point"},
            "size_mb": round(path.stat().st_size / 1e6, 1),
        }
    )  # fmt: skip
    (VOICE / "voice.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    res["model"] = meta
    EVAL.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(res["markdown"])
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["gen", "embed", "fit"])
    a = ap.parse_args()
    return {"gen": gen, "embed": embed, "fit": fit}[a.stage]() or 0


if __name__ == "__main__":
    raise SystemExit(main())
