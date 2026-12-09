"""Train and test the laptop check's AI-voice detector: DF-Arena 1B with our head (engine/voiceguard.py).

    python -m ml.voiceguard refs             # real FLEURS speakers to clone, and what each clone says
    (tools/lab.ps1 runs ml/clone_gen.py: F5-TTS and Chatterbox clone them, on the GPU)
    python -m ml.voiceguard embed            # DF-Arena on every clip, through phone lines (GPU: ~20 min; CPU: hours)
    python -m ml.voiceguard fit              # head + threshold, the held-out report, models/voiceguard/head.json
    python -m ml.voiceguard eval data/kit    # any folder of recordings through the finished check

    python -m ml.voiceguard embed --limit 25 --only test   # a quick baseline on a CPU: DF-Arena alone, few clips

The data (ml/voice_head.py's sets, plus clones):
  real      FLEURS speakers in Hindi, English, Marathi, Tamil (train) and other Hindi / English speakers plus Bengali
            (test), ASVspoof 2019 bona fide.
  AI        edge-tts neural voices (some held out), IndicSynth, ASVspoof 2019 spoofs, gTTS (calibration only), Piper
            (test only), and voice clones of real FLEURS speakers: F5-TTS and Chatterbox Multilingual, made from
            different speakers for training and for testing.
  phone     every clip goes through a phone path (clean, G.711, loudspeaker + room + G.711), real and AI alike, so
            "sounds like a phone call" can't mean "real" or "AI".

The honest test: the head is first fitted with Chatterbox left out completely, and tested on it (a cloner it never
saw), on Piper, on held-out edge-tts voices, on clones of speakers it never heard, and on real speakers it never heard.
The threshold is set on calibration data only: the score that 1% of real speakers' windows reach. Then the head that
ships is fitted again on everything (Chatterbox included) with the same rule.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "data" / "clips" / "voiceguard"
OUT = ROOT / "models" / "voiceguard"
REPORT = ROOT / "models" / "eval" / "voiceguard.json"
SR = 16000
WIN = 64600
SEED = 31
REAL_FPR = 0.01  # the share of real speakers' windows allowed over the threshold
HELD_OUT_ENGINE = "chatterbox"

SCAM_EN = [
    "This is calling from the cyber crime branch. Your Aadhaar number has been used in a money laundering case.",
    "Mummy, I have had an accident, please don't tell papa, just send twenty thousand on this number right now.",
    "Sir, your KYC has expired, your account will be blocked today. Please tell me the OTP you just received.",
    "Hello, your parcel from customs has been seized. To release it, you have to pay the fine immediately.",
    "Beta, it's me, my phone fell in water, I'm calling from a friend's phone. Can you send money on UPI quickly?",
    "Please install the app I am sending, our technician will fix the problem on your phone remotely.",
    "This is your branch manager. I need you to approve the transfer I am sending, it's urgent and confidential.",
    "You have won a lucky draw from the company. Just pay the processing fee and the prize is yours today.",
]
SCAM_HI = [
    "मैं साइबर क्राइम ब्रांच से बोल रहा हूँ, आपके आधार नंबर से मनी लॉन्ड्रिंग हुई है।",
    "मम्मी, मेरा एक्सीडेंट हो गया है, पापा को मत बताना, बस अभी बीस हज़ार भेज दो।",
    "आपका केवाईसी खत्म हो गया है, आज आपका खाता बंद हो जाएगा। अभी आया ओटीपी बताइए।",
    "आपका पार्सल कस्टम में पकड़ा गया है, छुड़ाने के लिए अभी जुर्माना भरना होगा।",
    "बेटा मैं बोल रहा हूँ, मेरा फ़ोन पानी में गिर गया, दोस्त के फ़ोन से कॉल कर रहा हूँ, जल्दी पैसे भेज दो।",
    "मैं जो ऐप भेज रहा हूँ उसे इंस्टॉल कीजिए, हमारा टेक्नीशियन आपका फ़ोन ठीक कर देगा।",
]


# ------------------------------------------------------------------ refs: who gets cloned, saying what
def refs() -> None:
    import soundfile as sf

    from ml import voice_head as vh

    TEXT_EN, TEXT_HI, TEXT_HINGLISH = vh._tts_sets("TEXT_EN", "TEXT_HI", "TEXT_HINGLISH")
    pools = {"en": SCAM_EN + TEXT_EN + TEXT_HINGLISH, "hi": SCAM_HI + TEXT_HI}
    rng = random.Random(SEED)
    plan = [  # (FLEURS language, its split, our split, language, how many speakers, lines each, engines)
        ("en_us", "validation", "train", "en", 24, 6, ["f5", "chatterbox"]),
        ("hi_in", "test", "train", "hi", 20, 6, ["chatterbox"]),
        ("en_us", "test", "test", "en", 10, 4, ["f5", "chatterbox"]),
        ("hi_in", "validation", "test", "hi", 12, 4, ["chatterbox"]),
    ]
    out = []
    for lang_ds, split_ds, split, lang, n, k, engines in plan:
        rows = vh.parquet(vh.fleurs(lang_ds, split_ds))
        rng.shuffle(rows)
        took = 0
        for r in rows:
            a = r["audio"]
            x = vh.decode(a["bytes"] if isinstance(a, dict) else a)
            if x is None or not 5 * SR <= len(x) <= 12 * SR or not r.get("raw_transcription"):
                continue
            rid = f"{lang_ds}-{r['id']}"
            p = WORK / "refs" / f"{rid}.wav"
            p.parent.mkdir(parents=True, exist_ok=True)
            sf.write(p, x, SR)
            out.append({"id": rid, "wav": str(p), "text": r["raw_transcription"], "lang": lang, "split": split,
                        "engines": engines, "lines": rng.sample(pools[lang], k)})  # fmt: skip
            took += 1
            if took >= n:
                break
    (WORK / "refs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} reference speakers -> {WORK / 'refs.json'}")


# ------------------------------------------------------------------ the item list
def items() -> list[dict]:
    from ml import voice_head as vh

    its = vh.items()
    for p in sorted((WORK / "clones").rglob("*.flac")):
        engine, split, ref = p.parts[-4], p.parts[-3], p.parts[-2]
        its.append({"id": f"clone-{engine}/{ref}/{p.stem}", "src": f"clone-{engine}", "label": 1, "split": split,
                    "ref": {"file": str(p.relative_to(ROOT))}, "group": ref})  # fmt: skip
    # a clone's training speakers: one in ten for choosing the head's settings
    for it in its:
        if it["src"].startswith("clone-") and it["split"] == "train" and zlib.crc32(it["group"].encode()) % 10 == 0:
            it["split"] = "dev"
    return its


# ------------------------------------------------------------------ embed
def embed(limit: int | None, only: list[str] | None, quick: bool = False) -> None:
    from engine.voiceguard import ArenaModel
    from ml import voice_head as vh
    from ml.augment.telephony import channel

    its = items()
    if only:
        its = [it for it in its if it["split"] in only]
    if limit:  # a quick run: the first `limit` of each source and split
        seen: dict = {}
        keep = []
        for it in sorted(its, key=lambda it: zlib.crc32(it["id"].encode())):  # a fixed random sample of each
            k = (it["src"], it["split"])
            if seen.get(k, 0) < limit:
                seen[k] = seen.get(k, 0) + 1
                keep.append(it)
        its = keep
    out = WORK / "arena.npz"
    done: dict = {}
    if out.exists():
        z = np.load(out, allow_pickle=True)
        done = {k: (p, e) for k, p, e in zip(z["keys"], z["p"], z["emb"], strict=False)}
    model = ArenaModel()
    keys, ps, embs = list(done), [done[k][0] for k in done], [done[k][1] for k in done]
    cache: dict = {}
    its.sort(key=lambda it: str(it["ref"].get("parquet", "")))
    t0, n_new = time.time(), 0

    def save():
        WORK.mkdir(parents=True, exist_ok=True)
        np.savez(out, keys=np.array(keys), p=np.array(ps, np.float32), emb=np.stack(embs).astype(np.float16))

    for n, it in enumerate(its):
        chans = vh.CHANNELS if it["split"] == "test" else ("g711u", "ota+g711u") if it["split"] == "cal" else (None,)
        if quick and it["split"] in ("test", "cal"):  # a CPU baseline: one phone path per clip, chosen by its id
            chans = (("g711u", "ota+g711u")[zlib.crc32(it["id"].encode()) % 2],)
        if all(any(k.startswith(f"{it['id']}|{c}|") for k in done) for c in chans):
            continue
        x = vh.audio(it, cache)
        if x is None or len(x) < SR * 2:
            continue
        rng = random.Random(f"{SEED}{it['id']}")
        if it["split"] in ("train", "dev") and len(x) > WIN:  # one random 4 s window per training clip
            st = rng.randrange(0, len(x) - WIN)
            x = x[st : st + WIN]
        else:
            x = x[: (1 if quick else 3) * WIN]  # up to 3 windows (~12 s) for test and calibration
        for c in chans:
            ch = c or rng.choice(vh.CHANNELS)
            y = x if ch == "clean" else channel(x, ch, seed=rng.randrange(1 << 30), genuine=False).astype(np.float32)
            y = vh.gate(y)  # the phone sends speech, as it hears it
            wins = [y[i : i + WIN] for i in range(0, max(1, len(y) - WIN + 1), WIN)] or [y]
            for w, (p, e) in enumerate(model.score(wins)):
                keys.append(f"{it['id']}|{c}|{w}")
                ps.append(p)
                embs.append(e.astype(np.float16))
                n_new += 1
        if n % 50 == 0:
            el = time.time() - t0
            print(f"  {n}/{len(its)} {it['src']:<16} {n_new} windows, {el / max(1, n_new):.2f} s each", flush=True)
            save()
    save()
    print(f"embedded: {len(keys)} windows in {out} ({n_new} new, {time.time() - t0:.0f} s)", flush=True)


# ------------------------------------------------------------------ fit + report
def load(limit_ids: set | None = None):
    z = np.load(WORK / "arena.npz", allow_pickle=True)
    meta = {it["id"]: it for it in items()}
    rows = []
    for i, k in enumerate(z["keys"]):
        iid, ch, w = str(k).rsplit("|", 2)
        it = meta.get(iid)
        if it is None:
            continue
        rows.append({"i": i, "id": iid, "ch": ch, "w": int(w), **{x: it[x] for x in ("src", "label", "split", "group")}})
    return rows, z["p"].astype(np.float64), z["emb"].astype(np.float32)


def eer(y: np.ndarray, s: np.ndarray) -> float:
    from sklearn.metrics import roc_curve

    if len(set(y)) < 2:
        return float("nan")
    fpr, tpr, _ = roc_curve(y, s)
    i = int(np.nanargmin(np.abs(fpr - (1 - tpr))))
    return float((fpr[i] + 1 - tpr[i]) / 2)


def features(p: np.ndarray, emb: np.ndarray) -> np.ndarray:
    lg = np.log(np.clip(p, 1e-6, 1 - 1e-6) / np.clip(1 - p, 1e-6, 1))
    return np.concatenate([emb, lg[:, None]], axis=1)


def train_head(X, y, Xdev, ydev):
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score

    mu, sd = X.mean(0), X.std(0) + 1e-6
    best = None
    for C in (0.003, 0.01, 0.03, 0.1, 0.3):
        m = LogisticRegression(C=C, class_weight="balanced", max_iter=3000).fit((X - mu) / sd, y)
        auc = roc_auc_score(ydev, m.decision_function((Xdev - mu) / sd)) if len(set(ydev)) > 1 else 0
        if best is None or auc > best[0]:
            best = (auc, C, m)
    auc, C, m = best
    return mu, sd, m.coef_[0], float(m.intercept_[0]), C, auc


def sig(z):
    return 1 / (1 + np.exp(-z))


def report(rows, score, thr, name) -> dict:
    """Per test source: share of windows over the threshold, and of clips whose median window is (as a call is)."""
    out = {}
    test = [r for r in rows if r["split"] == "test"]
    by_src: dict = {}
    for r in test:
        by_src.setdefault(r["src"], []).append(r)
    y_all, s_all = [], []
    for src, rs in sorted(by_src.items()):
        s = np.array([score[r["i"]] for r in rs])
        clips: dict = {}
        for r, v in zip(rs, s, strict=False):
            clips.setdefault((r["id"], r["ch"]), []).append(v)
        cs = np.array([np.median(v) for v in clips.values()])
        lab = rs[0]["label"]
        y_all += [lab] * len(cs)
        s_all += list(cs)
        out[src] = {
            "label": "AI" if lab else "real",
            "clips": len(cs),
            "flagged": round(float((cs >= thr).mean()), 3),
            "windows_flagged": round(float((s >= thr).mean()), 3),
        }
    y_all, s_all = np.array(y_all), np.array(s_all)
    real = s_all[y_all == 0]
    ai = s_all[y_all == 1]
    out["_summary"] = {
        "model": name, "threshold": round(float(thr), 4),
        "ai_clips_caught": round(float((ai >= thr).mean()), 3) if len(ai) else None,
        "real_clips_flagged": round(float((real >= thr).mean()), 3) if len(real) else None,
        "eer_clips": round(eer(y_all, s_all), 4),
    }  # fmt: skip
    return out


def print_report(r: dict) -> None:
    s = r["_summary"]
    print(f"\n{s['model']}  threshold {s['threshold']}  AI caught {s['ai_clips_caught']}  real flagged {s['real_clips_flagged']}  EER {s['eer_clips']}")
    for src, v in r.items():
        if src != "_summary":
            print(f"  {src:<24} {v['label']:<4} {v['clips']:>5} clips  flagged {100 * v['flagged']:5.1f}%")


def fit() -> int:
    rows, p, emb = load()
    X = features(p, emb)
    split = np.array([r["split"] for r in rows])
    y = np.array([r["label"] for r in rows])
    src = np.array([r["src"] for r in rows])
    cal_real = (split == "cal") & (y == 0)
    if not cal_real.any():
        print("no calibration windows: run `embed` without --only")
        return 1
    res = {}
    # DF-Arena alone, its threshold set the same way
    thr0 = float(np.quantile(p[cal_real], 1 - REAL_FPR))
    res["df_arena"] = report(rows, p, thr0, "DF-Arena 1B alone")
    print_report(res["df_arena"])
    if not (split == "train").any():
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(res, indent=1), encoding="utf-8")
        print("\n(no training windows: only the baseline)")
        return 0
    # 1) the honest test: Chatterbox left out of training entirely
    held = src == f"clone-{HELD_OUT_ENGINE}"
    tr, dv = (split == "train") & ~held, (split == "dev") & ~held
    mu, sd, w, b, C, auc = train_head(X[tr], y[tr], X[dv], y[dv])
    s = sig(((X - mu) / sd) @ w + b)
    thr = float(np.quantile(s[cal_real], 1 - REAL_FPR))
    res["held_out"] = report(rows, s, thr, f"DF-Arena + head, {HELD_OUT_ENGINE} never seen (C={C}, dev AUC {auc:.3f})")
    print_report(res["held_out"])
    # 2) the head that ships: everything but calibration and test
    tr, dv = split == "train", split == "dev"
    mu, sd, w, b, C, auc = train_head(X[tr], y[tr], X[dv], y[dv])
    s = sig(((X - mu) / sd) @ w + b)
    thr = float(np.quantile(s[cal_real], 1 - REAL_FPR))
    sure = max(0.95, float(np.quantile(s[cal_real], 0.999)))
    res["final"] = report(rows, s, thr, f"DF-Arena + head, all generators (C={C}, dev AUC {auc:.3f})")
    print_report(res["final"])
    OUT.mkdir(parents=True, exist_ok=True)
    head = {"mu": mu.tolist(), "sd": sd.tolist(), "w": w.tolist(), "b": b, "threshold": round(thr, 4), "sure": round(sure, 4),
            "about": {"backbone": "Speech-Arena-2025/DF_Arena_1B_V_1", "features": "class-token embedding (1280) + logit of its P(AI)",
                      "threshold_rule": f"{100 * (1 - REAL_FPR):.0f}th percentile of real speakers' calibration windows (G.711, loudspeaker)",
                      "trained": time.strftime("%Y-%m-%d"), "windows": int(tr.sum())}}  # fmt: skip
    (OUT / "head.json").write_text(json.dumps(head), encoding="utf-8")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"\nhead -> {OUT / 'head.json'}, report -> {REPORT}")
    return 0


# ------------------------------------------------------------------ eval: any folder
def evaluate(folder: Path) -> int:
    from engine.lab import decode
    from engine.voiceguard import VoiceGuard

    g = VoiceGuard()
    exts = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".amr", ".aac", ".opus", ".webm"}
    print(f"{g.version}, threshold {g.head.threshold}\n")
    for f in sorted(p for p in folder.rglob("*") if p.suffix.lower() in exts):
        r = g.check(decode(f.read_bytes()))
        mark = "AI VOICE" if r["ai_voice"] else "-"
        print(f"  {str(f.relative_to(folder)):<40} {mark:<9} score {r['score']}  windows {r['windows']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("refs")
    e = sub.add_parser("embed")
    e.add_argument("--limit", type=int, default=None)
    e.add_argument("--only", nargs="*", default=None, help="splits: train dev cal test")
    e.add_argument("--quick", action="store_true", help="one phone path and one window per test clip (a CPU baseline)")
    sub.add_parser("fit")
    v = sub.add_parser("eval")
    v.add_argument("folder", type=Path)
    a = ap.parse_args()
    if a.cmd == "refs":
        refs()
    elif a.cmd == "embed":
        embed(a.limit, a.only, a.quick)
    elif a.cmd == "fit":
        return fit()
    elif a.cmd == "eval":
        return evaluate(a.folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
