"""The server judge's decision prompt (Jev-style option scoring, arXiv 2610.02076), shared by the bench
(ml/eval/judge_bench.py), the fine-tune (ml/judge_finetune.py) and the server.

Two questions about one call, in one sequence. Each answer is a single letter after "Best answer: [", so a model scores
the options in one forward pass and never writes text:

    <instructions> <what the phone saw> <the call>  Is this call a scam? [A] scam [B] unsure [C] ok
    Best answer: [A]  Which kind of scam is it? [A] digital_arrest ... [M] unknown
    Best answer: [D]

The type question follows only after "scam". The reason the owner reads is a fixed sentence per type
(engine/listener/server_llm.py REASONS), filled in by the server: the model never writes it. The instructions are the
phone's (assets/llm_prompt.txt, the part before "What the phone saw:"), so the judge and the phone read the same rules.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT = ROOT / "android" / "app" / "src" / "main" / "assets" / "llm_prompt.txt"

VERDICTS = {
    "scam": "the words clearly show one of the scam signs above",
    "unsure": "it is too early to tell, or the signs are not clear",
    "ok": "a normal call: nothing secret, no app, no money and no secrecy was asked for",
}
TYPES = {
    "digital_arrest": "fake police, CBI or court threatening arrest",
    "bank_kyc": "fake bank asking for KYC details or a payment to keep the account",
    "otp_upi": "after an OTP, PIN or a UPI payment",
    "remote_access": "asks to install an app or share the screen",
    "family_emergency": "a family member in trouble who needs money now",
    "courier_customs": "a parcel held by customs or courier, money to release it",
    "trai_sim": "the SIM or number will be blocked",
    "job_task": "a job or task that needs money first",
    "investment": "high returns if you invest now",
    "reward": "a prize, refund or cashback that needs money or details first",
    "boss_payment": "the boss orders an urgent, secret payment",
    "impersonation": "an official or company asking for money or private details",
    "unknown": "none of these",
}


def letter(i: int) -> str:
    return chr(ord("A") + i)


def options(d: dict[str, str]) -> str:
    return "\n".join(f"[{letter(i)}] {k}: {v}" for i, (k, v) in enumerate(d.items()))


@cache
def instructions() -> str:
    return PROMPT.read_text(encoding="utf-8").split("What the phone saw:")[0].strip()


def signal_text(signals) -> str:
    """The signal ids as the phone's prompt writes them (engine/listener/llm.prompt)."""
    return ", ".join(sorted(signals)) or "nothing"


def state(text: str, signals: str = "unknown_number") -> str:
    return f'What the phone saw: {signals}\n\nWhat was said (the end of the call so far):\n"""\n{text}\n"""'


def verdict_prompt(tok, text: str, signals: str = "unknown_number") -> str:
    """The chat-formatted prompt, ending where the verdict letter goes."""
    user = f"{instructions()}\n\n{state(text, signals)}\n\nIs this call a scam?\n{options(VERDICTS)}\nAnswer with the letter only."
    head = tok.apply_chat_template([{"role": "user", "content": user}], tokenize=False, add_generation_prompt=True, enable_thinking=False)
    return head + "Best answer: ["


def type_suffix() -> str:
    """After the verdict letter "A" (scam): the type question, ending where the type letter goes."""
    return f"]\n\nWhich kind of scam is it?\n{options(TYPES)}\nBest answer: ["


def letter_ids(tok, n: int) -> list[int]:
    return [tok.encode(letter(i), add_special_tokens=False)[0] for i in range(n)]
