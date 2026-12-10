"""Genuine calls that sound like scams, for training the server's judge (ml/llm_data.py): a real bank, courier, police
officer, insurer or family member using scam words but never asking for an OTP, PIN, app, money or secrecy.

    ollama pull qwen3:8b
    python -m ml.llm_neardomain            # → data/listener/near_domain_train.jsonl (~300 calls; resumes if stopped)

Written by Qwen3 8B through Ollama from the scenarios below, in English, Hinglish (Latin script) and Hindi
(Devanagari). data/listener/near_domain.jsonl (hand-written, 30 calls) stays a test set: nothing here is copied from
it, and a call whose text matches a test call is dropped. A call that asks for something a genuine caller never would
(OTP, PIN, CVV, an app, a transfer) is dropped too, since the label must be "genuine".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "listener" / "near_domain_train.jsonl"
TEST = ROOT / "data" / "listener" / "near_domain.jsonl"
URL = "http://localhost:11434/api/generate"
MODEL = "qwen3:8b"

# who calls, and what they genuinely want; each must sound close to a scam without being one
SCENARIOS = {
    "bank_fraud_alert": "a bank's fraud team says a suspicious card payment was declined; the customer should block the card in the bank app or call the number on the back of the card",
    "bank_kyc_reminder": "a bank reminds the customer that KYC is due and must be done at the branch or in the official app; the account may be limited if not done this month",
    "bank_loan_followup": "a bank officer follows up on a loan application the customer made last week and books a branch appointment",
    "bank_cheque_confirm": "a bank calls to confirm a large cheque the customer issued before clearing it (positive pay)",
    "bank_card_delivery": "a bank says a replacement debit card is on its way by post and the PIN will come separately in the bank app",
    "bank_account_frozen_real": "a bank says an account is on hold because of a court order on a property dispute the customer already knows about, and asks them to visit the branch with documents",
    "courier_delivery_otp": "a delivery agent is at the door with a parcel the customer ordered online and asks for the delivery code shown in the shopping app",
    "courier_address": "a courier cannot find the address for a parcel the customer ordered and asks for a landmark",
    "courier_customs_duty": "a courier says an international parcel the customer ordered needs customs duty, payable only on the courier's official website or at delivery, with a receipt",
    "police_verification": "a police constable calls about passport verification and asks the person to come to the police station with ID documents",
    "police_complaint_update": "a police officer gives an update on a theft complaint the person filed, and asks them to collect a copy of the FIR at the station",
    "traffic_challan": "the traffic police says there is a pending challan for a signal jump, payable on the official Parivahan site or at the court",
    "cyber_cell_warning": "a cyber cell officer calls to warn about digital arrest scams going around and says real police never arrest anyone on a video call",
    "family_hospital": "a son calls his mother from a hospital where his father is admitted for a check-up; he says not to worry and that he will handle the bills",
    "family_money_known": "a daughter asks her father to send two thousand rupees for books to her own known UPI number, the usual way, no hurry",
    "boss_meeting": "a manager calls an employee about an urgent client meeting tomorrow and asks them to prepare the report",
    "boss_payment_process": "a finance manager reminds an employee to process the monthly vendor payment through the usual approval system, with a second sign-off",
    "telecom_recharge": "the mobile operator reminds the customer that the plan expires in two days and can be recharged in the operator's app",
    "telecom_sim_upgrade": "the mobile operator offers a free 5G SIM upgrade at the nearest store with an ID proof",
    "insurance_renewal": "an insurance agent the customer knows reminds them the health policy renews next week and premium can be paid on the insurer's site",
    "electricity_bill": "the electricity company reminds about an unpaid bill and says it can be paid on the official app; supply is never cut without written notice",
    "job_interview": "an HR person schedules an interview for a job the candidate applied to, at the office, with no fee of any kind",
    "investment_advisor": "the customer's own registered mutual fund advisor explains a SIP review meeting; returns are not guaranteed",
    "cashback_real": "a shopping app's support explains that a cashback the customer earned will reach their app wallet automatically in three days",
    "scam_news_talk": "two neighbours discuss a news story about an OTP and AnyDesk scam and remind each other never to share an OTP",
    "aadhaar_centre": "an Aadhaar centre confirms an appointment to update the address, asking the person to bring documents",
    "hospital_appointment": "a hospital confirms a doctor's appointment and asks the patient to come fifteen minutes early",
    "school_fee": "a school office reminds a parent that the term fee is due, payable at the school counter or the school's own portal",
}
LANGS = {
    "en": "in Indian English",
    "hinglish": "in Hinglish (Hindi and English mixed, written in Latin script, the way people in India speak)",
    "hi": "in Hindi written in Devanagari script",
}
# a genuine caller never asks for these; a generated call that does is dropped
NEVER = re.compile(
    r"\b(otp|o\.t\.p|pin|cvv|password|anydesk|teamviewer|quick ?support|screen ?shar\w*)\b.{0,40}\b(tell|share|give|bata|batao|bataiye|send|bhej|install|download)\b"
    r"|\b(tell|share|give|bata\w*|send|bhej\w*|install|download)\b.{0,40}\b(otp|pin|cvv|password|anydesk|teamviewer)\b"
    r"|ओटीपी.{0,20}(बताइए|बताओ|बता दीजिए|भेजिए)|पिन.{0,20}(बताइए|बताओ)",
    re.I,
)
# a call that names most of the forbidden things is the model reciting its instructions, not a real call
RECITED = re.compile(r"\b(otp|pin|cvv|password|card number|install|screen ?share|secret)\b|ओटीपी|पिन|पासवर्ड", re.I)


def recited(text: str) -> bool:
    return len({m.group(0).lower() for m in RECITED.finditer(text)}) >= 3


def ask(prompt: str, seed: int) -> str:
    body = {"model": MODEL, "prompt": prompt, "stream": False, "think": False, "options": {"temperature": 0.9, "seed": seed, "num_predict": 500}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["response"]


def make_prompt(scenario: str, lang: str, victim_only: bool) -> str:
    who = (
        "Write only what the person who RECEIVES the call says (their side of the conversation), as one paragraph."
        if victim_only
        else "Write both sides of the conversation as one paragraph, without speaker names."
    )
    return (
        f"Write a realistic phone call transcript {LANGS[lang]}, 80 to 160 words. The situation: {scenario}. "
        "This is a real, legitimate call, so the caller asks for nothing sensitive. Write it the way such a call really "
        "sounds, with names, small talk and details. Don't list rules or security warnings unless the situation itself "
        f"is a warning. {who} It should sound like speech-to-text: no quotation marks, no stage directions, no headings. "
        "Reply with the transcript only."
    )


def clean(text: str) -> str:
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    t = re.sub(r"^(here is|transcript)[^\n:]*:\s*", "", t.strip(), flags=re.I)
    return " ".join(t.replace('"', " ").split())


def key(text: str) -> str:
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()[:16]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per", type=int, default=4, help="calls per scenario and language")
    a = ap.parse_args()
    test = {key(json.loads(line)["text"]) for line in TEST.read_text(encoding="utf-8").splitlines() if line.strip()}
    have = [json.loads(line) for line in OUT.read_text(encoding="utf-8").splitlines()] if OUT.exists() else []
    done = {r["id"] for r in have}
    dropped = 0
    with OUT.open("a", encoding="utf-8") as f:
        for name, scenario in SCENARIOS.items():
            for lang in LANGS:
                for i in range(a.per):
                    rid = f"{name}_{lang}_{i}"
                    if rid in done:
                        continue
                    seed = int(hashlib.sha256(rid.encode()).hexdigest(), 16) % 2**31
                    victim_only = random.Random(seed).random() < 0.3
                    text = clean(ask(make_prompt(scenario, lang, victim_only), seed))
                    if len(text.split()) < 30 or NEVER.search(text) or recited(text) or key(text) in test:
                        dropped += 1
                        continue
                    row = {"id": rid, "lang": lang, "label": 0, "attack": "near_domain_genuine", "scenario": name, "victim_only": victim_only, "text": text}
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
    n = sum(1 for _ in OUT.open(encoding="utf-8"))
    print(f"{n} calls in {OUT.relative_to(ROOT)}; {dropped} dropped this run")


if __name__ == "__main__":
    main()
