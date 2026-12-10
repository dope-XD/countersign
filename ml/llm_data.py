"""Training data for the server's judge (Qwen3.5 4B with a LoRA; ml/judge_finetune.py): the phone's prompt
(assets/llm_prompt.txt through engine/listener/llm.prompt) and the JSON answer the contract expects, from which the
fine-tune reads the verdict and the type.

    python -m ml.llm_data           # → data/llm/{train,dev}.jsonl

Each row is a call so far, as the server's speech-to-text would give it (no speaker names, lower case, no punctuation:
ml/conv_data.turn_text), with the signals the phone would send, and one answer:
- `scam` once the caller has made a scam move (ICFD's verdict at that chunk; our scam calls; a victim-only cut whose
  owner's words show it, by the cue rules);
- `unsure` early in an ICFD fraud call, before the scam move, and for victim-only cuts that don't show it yet;
- `ok` for genuine calls: ICFD's "Clear Normal" and "Ambiguous but Ultimately Normal" calls, our genuine calls, and
  the genuine calls that sound like scams (data/listener/near_domain_train.jsonl, from ml/llm_neardomain.py).
Reasons are one fixed sentence per type in English and Hindi (engine/listener/server_llm.REASONS, which the server uses too), so the model never learns to make up Hindi.

Splits: ICFD's train split by conversation id, as ml/conv_data.part does (its dev part is our dev; its test part, its
test and cross_domain splits, and every held-out set of ml/listener_data.py are never used here). A row whose text
matches a test row is dropped.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path

import pandas as pd

from engine.listener.llm import prompt
from engine.listener.rules import score_text
from engine.listener.server_llm import OK, REASONS, UNSURE
from ml import listener_data
from ml.conv_data import ICFD, icfd_turns, part, turn_text
from ml.eval.hybrid_eval import near_domain
from ml.listener_clf import typos

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "llm"
NEAR_TRAIN = ROOT / "data" / "listener" / "near_domain_train.jsonl"
SEED = 11

# ICFD's domains as our scam types (engine/callcheck.SCAM_TYPES)
DOMAIN_TYPE = {
    "bank_payment_fraud": "bank_kyc",
    "ecommerce_marketplace": "otp_upi",
    "tech_support_account": "remote_access",
    "loan_shark_harassment": "impersonation",
    "government_impersonation": "digital_arrest",
    "personal_emergency_extortion": "family_emergency",
    "utility_bill_service": "impersonation",
    "job_employment": "job_task",
    "insurance_healthcare": "impersonation",
    "travel_lottery": "reward",
}
# our sets' type labels as scam types
OUR_TYPE = {
    "police_digital_arrest": "digital_arrest",
    "police_blackmail": "digital_arrest",
    "lottery": "reward",
    "relative": "family_emergency",
    "amazon": "otp_upi",
    "aadhaar": "bank_kyc",
    "refund": "otp_upi",
    "support": "remote_access",
    "delivery": "courier_customs",
    "ssn": "impersonation",
    "electricity": "impersonation",
}


def answer(verdict: str, kind: str = "unknown") -> str:
    en, hi = REASONS.get(kind, REASONS["unknown"]) if verdict == "scam" else OK if verdict == "ok" else UNSURE
    t = kind if verdict == "scam" else "unknown"
    return json.dumps({"verdict": verdict, "type": t, "reason_en": en, "reason_hi": hi}, ensure_ascii=False)


def signals(verdict: str, kind: str, rng: random.Random) -> set[str]:
    """What the phone would send: unknown_number on almost every call it streams, plus now and then a phone signal
    that fits the call (and, rarely, one on a genuine call, so the judge reads the words and not only the signals)."""
    s = {"unknown_number"} if rng.random() < 0.9 else set()
    if verdict == "scam":
        if kind == "remote_access" and rng.random() < 0.4:
            s.add("remote_app_opened")
        if kind in ("otp_upi", "bank_kyc") and rng.random() < 0.2:
            s.add("digits_read_out")
        if kind == "digital_arrest" and rng.random() < 0.2:
            s.add("video_call_unknown")
    elif rng.random() < 0.05:
        s.add(rng.choice(["payment_app_opened", "digits_read_out", "long_call"]))
    return s


def key(text: str) -> str:
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()[:16]


def transcript(turns: list[str]) -> str:
    return " ".join(x for x in (turn_text(t) for t in turns) if x)


def victim_shows_it(text: str) -> bool:
    """The owner's own words show the scam (the cue rules' victim and action categories)."""
    cats = set(score_text(text).categories)
    return bool(cats & {"victim_says", "credentials", "remote_access", "money_ask", "payment_redirect"})


def icfd_rows(keep: str, n_genuine: int, n_fraud: int, rng: random.Random) -> list[dict]:
    files = sorted(ICFD.glob("train-*.parquet"))
    cols = ["conversation_uid", "chunk_timestamp", "final_verdict", "cumulative_text", "cumulative_transcript_json", "case_type", "domain"]
    df = pd.concat([pd.read_parquet(f, columns=cols) for f in files], ignore_index=True)
    df = df[df["conversation_uid"].map(part) == keep]
    df["t"] = pd.to_numeric(df["chunk_timestamp"], errors="coerce").fillna(0)
    out = []
    convs = list(df.groupby("conversation_uid", sort=True))
    rng.shuffle(convs)
    genuine = [c for c in convs if c[1]["final_verdict"].eq("NO").all()]
    fraud = [c for c in convs if c[1]["final_verdict"].eq("YES").any()]
    # the ambiguous genuine calls are the hard ones: half the genuine rows
    amb = [c for c in genuine if c[1]["case_type"].iloc[0].startswith("Ambiguous")]
    clear = [c for c in genuine if not c[1]["case_type"].iloc[0].startswith("Ambiguous")]
    for uid, g in amb[: n_genuine // 2] + clear[: n_genuine - n_genuine // 2]:
        g = g.sort_values("t")
        picks = [g.iloc[-1]] + ([g.iloc[len(g) // 2]] if rng.random() < 0.25 else [])
        for r in picks:
            out.append(row_from_icfd(r, "ok", "unknown", uid, rng))
    for uid, g in fraud[:n_fraud]:
        g = g.sort_values("t").reset_index(drop=True)
        kind = DOMAIN_TYPE.get(g["domain"].iloc[0], "unknown")
        first = int(g.index[g["final_verdict"].eq("YES")][0])
        later = rng.randint(first, len(g) - 1)
        out.append(row_from_icfd(g.iloc[later], "scam", kind, uid, rng))
        if first >= 3 and rng.random() < 0.4:  # the opening, before the scam move
            out.append(row_from_icfd(g.iloc[rng.randint(first // 2, first - 1)], "unsure", kind, uid, rng))
    return [r for r in out if r]


def row_from_icfd(r, verdict: str, kind: str, uid: str, rng: random.Random) -> dict | None:
    raw = json.loads(r["cumulative_transcript_json"]) if r["cumulative_transcript_json"] else []
    turns = [t["text"] for t in raw] if raw else icfd_turns(r)
    source = "icfd"
    if raw and rng.random() < 0.25:  # the phone often hears only its owner
        mine = [t["text"] for t in raw if str(t.get("speaker", "")).lower() in ("customer", "receiver", "user")]
        if len(mine) >= 2:
            turns, source = mine, "icfd_victim_only"
            if verdict == "scam" and not victim_shows_it(transcript(turns)):
                verdict = "unsure"
    text = transcript(turns)
    return {"text": text, "verdict": verdict, "type": kind, "source": source, "group": uid} if text else None


def our_rows(split: str, rng: random.Random) -> list[dict]:
    out = []
    for r in listener_data.load():
        if r["split"] != split or r["source"] not in ("hinglish_calls", "bothbosu", "team_synth"):
            continue
        if r["source"] == "bothbosu" and rng.random() < 0.5:  # US-style calls: half is plenty
            continue
        kind = OUR_TYPE.get(r["type"], r["type"] if r["type"] in REASONS else "unknown")
        out.append({"text": transcript([r["text"]]), "verdict": "scam" if r["label"] else "ok", "type": kind, "source": r["source"], "group": r["id"]})
    return out


def near_rows() -> list[dict]:
    if not NEAR_TRAIN.exists():
        return []
    rows = [json.loads(line) for line in NEAR_TRAIN.read_text(encoding="utf-8").splitlines() if line.strip()]
    one = [{"text": transcript([r["text"]]), "verdict": "ok", "type": "unknown", "source": "near_domain_train", "group": r["id"]} for r in rows]
    return one + one  # twice: they are few, and the exact mistake the untrained model makes


def grams(text: str, n: int = 4) -> set[str]:
    """Word 4-grams with digits folded: what two lines of one script still share after a greeting, a name or a
    number is swapped ("Namaste ma'am, doctor appointment kal 9 baje" vs "Hello ma'am, doctor appointment kal 10 baje")."""
    w = re.findall(r"\w+", re.sub(r"\d+", "0", text.lower()))
    return {" ".join(w[i : i + n]) for i in range(len(w) - n + 1)}


class Held:
    """The test calls. A training row is held out if it is one of them, or a near-copy: half or more of the shorter
    text's 4-grams appear in the other. (The Hinglish call set is templated, and its split is by exact text, so
    near-copies of a test line sit in its train split.)"""

    SHARE = 0.5

    def __init__(self, texts: list[str]):
        self.keys = {key(t) for t in texts}
        self.size: list[int] = []
        self.index: dict[str, list[int]] = {}
        for t in texts:
            g = grams(t)
            self.size.append(len(g))
            for x in g:
                self.index.setdefault(x, []).append(len(self.size) - 1)

    def __contains__(self, text: str) -> bool:
        if key(text) in self.keys:
            return True
        g = grams(text)
        hits: dict[int, int] = {}
        for x in g:
            for i in self.index.get(x, ()):
                hits[i] = hits.get(i, 0) + 1
        return any(n >= self.SHARE * min(len(g), self.size[i]) for i, n in hits.items())


def test_texts() -> list[str]:
    rows = [r for r in listener_data.load() if r["split"].startswith("test")] + near_domain()
    return [transcript([r["text"]]) for r in rows]


def finish(rows: list[dict], rng: random.Random, noisy: float, held: Held | None = None) -> list[dict]:
    held = held or Held(test_texts())
    out = []
    for r in rows:
        if r["text"] in held:
            continue
        text = typos(r["text"], rng) if rng.random() < noisy else r["text"]
        sig = signals(r["verdict"], r["type"], rng)
        out.append(
            {"prompt": prompt(text, sig), "answer": answer(r["verdict"], r["type"]), "verdict": r["verdict"], "source": r["source"], "group": r["group"]}
        )
    rng.shuffle(out)
    return out


def main() -> None:
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    held = Held(test_texts())
    train = finish(icfd_rows("train", n_genuine=4000, n_fraud=2600, rng=rng) + our_rows("train", rng) + near_rows(), rng, noisy=0.25, held=held)
    dev = finish(icfd_rows("dev", n_genuine=500, n_fraud=300, rng=rng) + our_rows("dev", rng), rng, noisy=0.0, held=held)
    for name, rows in (("train", train), ("dev", dev)):
        (OUT / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        counts = pd.DataFrame(rows).groupby(["source", "verdict"]).size().unstack(fill_value=0)
        print(f"{name}: {len(rows)} rows\n{counts}\n")


if __name__ == "__main__":
    main()
