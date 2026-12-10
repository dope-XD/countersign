"""The server's judge for `/ws/listen`: Qwen3.5 4B with the scam LoRA (ml/judge_finetune.py), run by a local worker
(ml/judge_serve.py, in .venv-llm, started by run.ps1) on the laptop's GPU. It scores the options scam / unsure / ok
and a scam type for the end of the call so far (the phone's ~1,500 characters and its signal ids), in about 0.3 s;
it never writes text. The reason the owner reads is a fixed sentence per type in English and Hindi (REASONS), the
same ones it was trained on.

It runs once the call has MIN_WORDS words, then at most every EVERY_S seconds, one check at a time per call; a check
that takes longer than TIMEOUT_S is dropped. Its verdict rides along in `listen_verdict.llm`; the server's own level
leaves it out, so the phone counts it once (docs/agents/CONTRACT.md, `/ws/listen`).

Without the worker every check returns None and the socket works as before; after a failed connection the judge
rests for RETRY_S seconds, so a missing worker costs nothing per call.

    COUNTERSIGN_JUDGE=off                       # no judge
    COUNTERSIGN_JUDGE_URL=http://127.0.0.1:8765
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from functools import cache

from engine.callcheck import SCAM_TYPES
from engine.listener.llm import VERDICTS, LlmVerdict, tail

log = logging.getLogger(__name__)

MODE = os.environ.get("COUNTERSIGN_JUDGE", "on")
URL = os.environ.get("COUNTERSIGN_JUDGE_URL", "http://127.0.0.1:8765").rstrip("/")
MIN_WORDS = 25
EVERY_S = 5.0
TIMEOUT_S = 10.0
RETRY_S = 30.0

REASONS = {
    "digital_arrest": (
        "The caller claims to be police or an officer and threatens arrest to get money or details.",
        "कॉल करने वाला खुद को पुलिस या अफ़सर बताकर गिरफ़्तारी की धमकी दे रहा है और पैसे या जानकारी माँग रहा है।",
    ),
    "bank_kyc": (
        "The caller pretends to be your bank and asks for details or a payment to keep your account open.",
        "कॉल करने वाला बैंक बनकर खाता चालू रखने के नाम पर जानकारी या पैसे माँग रहा है।",
    ),
    "otp_upi": ("The caller is after an OTP, PIN or a UPI payment.", "कॉल करने वाला OTP, PIN या UPI पेमेंट माँग रहा है।"),
    "remote_access": (
        "The caller wants you to install an app or share your screen so they can control your phone.",
        "कॉल करने वाला ऐप डलवाकर या स्क्रीन शेयर करवाकर आपका फ़ोन चलाना चाहता है।",
    ),
    "family_emergency": ("The caller uses a family emergency to rush you into sending money.", "कॉल करने वाला परिवार की मुसीबत बताकर जल्दी पैसे भिजवाना चाहता है।"),
    "courier_customs": (
        "The caller says a parcel is held and asks for money or details to release it.",
        "कॉल करने वाला पार्सल रुका बताकर उसे छुड़ाने के लिए पैसे या जानकारी माँग रहा है।",
    ),
    "trai_sim": ("The caller threatens to block your SIM or number unless you act now.", "कॉल करने वाला सिम या नंबर बंद करने की धमकी देकर अभी कुछ करवाना चाहता है।"),
    "job_task": ("The caller offers a job or task that needs money from you first.", "कॉल करने वाला नौकरी या टास्क के बदले पहले आपसे पैसे माँग रहा है।"),
    "investment": ("The caller promises high returns and asks you to invest money now.", "कॉल करने वाला ज़्यादा मुनाफ़े का लालच देकर अभी पैसे लगवाना चाहता है।"),
    "reward": (
        "The caller offers a prize or refund but asks for money or details first.",
        "कॉल करने वाला इनाम या रिफ़ंड का लालच देकर पहले पैसे या जानकारी माँग रहा है।",
    ),
    "boss_payment": ("The caller acts as your boss and orders an urgent, secret payment.", "कॉल करने वाला आपका बॉस बनकर जल्दी और चुपचाप पेमेंट करवाना चाहता है।"),
    "impersonation": ("The caller pretends to be an official and asks for money or private details.", "कॉल करने वाला अफ़सर बनकर पैसे या निजी जानकारी माँग रहा है।"),
    "unknown": ("The caller is asking for money or private details under pressure.", "कॉल करने वाला दबाव डालकर पैसे या निजी जानकारी माँग रहा है।"),
}
OK = ("This sounds like a normal call; nothing private or no money was asked for.", "यह सामान्य कॉल लगती है; कोई निजी जानकारी या पैसे नहीं माँगे गए।")
UNSURE = ("It's too early to tell; the caller hasn't asked for anything yet.", "अभी कहना मुश्किल है; कॉल करने वाले ने अभी कुछ नहीं माँगा है।")

# the worker's answer: {"p": {"scam": .., "unsure": .., "ok": ..}, "type": "...", "p_type": .., "ms": ..}
Ask = Callable[[str, str], Awaitable[dict]]


def http_ask(url: str = URL) -> Ask:
    """One check by the local worker (ml/judge_serve.py)."""

    def post(text: str, signals: str) -> dict:
        body = json.dumps({"text": text, "signals": signals}).encode()
        req = urllib.request.Request(f"{url}/judge", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return json.loads(r.read())

    async def ask(text: str, signals: str) -> dict:
        return await asyncio.to_thread(post, text, signals)

    return ask


def verdict(out: dict) -> LlmVerdict:
    """The most likely option, its type (scam only) and the fixed sentence for it."""
    p = {k: float(out["p"][k]) for k in VERDICTS}
    v = max(p, key=p.get)
    if v != "scam":
        return LlmVerdict(v, "unknown", *(OK if v == "ok" else UNSURE))
    t = out.get("type")
    t = t if t in SCAM_TYPES and t in REASONS else "unknown"
    return LlmVerdict("scam", t, *REASONS[t])


class Judge:
    """Shared by every call on this server: knows whether the worker is reachable."""

    def __init__(self, ask: Ask, clock: Callable[[], float] = time.monotonic):
        self.ask, self.clock = ask, clock
        self.down_until = 0.0

    async def check(self, transcript: str, signals: set[str]) -> LlmVerdict | None:
        if self.clock() < self.down_until:
            return None
        try:
            out = await asyncio.wait_for(self.ask(tail(transcript), ", ".join(sorted(signals)) or "nothing"), TIMEOUT_S)
        except TimeoutError:
            log.warning("judge took over %.0f s; skipped", TIMEOUT_S)
            return None
        except (OSError, urllib.error.URLError, ValueError) as e:
            log.warning("judge unavailable for %.0f s: %s", RETRY_S, e)
            self.down_until = self.clock() + RETRY_S
            return None
        try:
            return verdict(out)
        except (KeyError, TypeError, ValueError, AttributeError):
            log.warning("judge answer not usable: %r", str(out)[:120])
            return None


class CallJudge:
    """One call's use of the judge: when it is due, and its latest verdict."""

    def __init__(self, judge: Judge, clock: Callable[[], float] = time.monotonic):
        self.judge, self.clock = judge, clock
        self.verdict: LlmVerdict | None = None
        self.busy = False
        self.last = float("-inf")

    def due(self, transcript: str) -> bool:
        return not self.busy and len(transcript.split()) >= MIN_WORDS and self.clock() - self.last >= EVERY_S

    async def run(self, transcript: str, signals: set[str]) -> bool:
        """Check the call now; True if the verdict changed."""
        self.busy, self.last = True, self.clock()
        try:
            v = await self.judge.check(transcript, signals)
        finally:
            self.busy = False
        if v is None or v == self.verdict:
            return False
        self.verdict = v
        return True


@cache
def judge() -> Judge | None:
    """The server's judge, or None when COUNTERSIGN_JUDGE=off."""
    return None if MODE in ("", "off", "none", "0") else Judge(http_ask())


def as_json(v: LlmVerdict) -> dict:
    return {"verdict": v.verdict, "type": v.type, "reason_en": v.reason_en, "reason_hi": v.reason_hi}
