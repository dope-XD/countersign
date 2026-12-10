"""The server judge's training data (ml/llm_data.py) and its genuine look-alike calls (ml/llm_neardomain.py)."""

import json
import random

from engine.callcheck import SCAM_TYPES
from engine.listener.llm import MAX_REASON, parse
from ml import llm_data
from ml.llm_neardomain import NEVER, recited


def test_every_answer_parses_as_the_server_reads_it():
    for kind in SCAM_TYPES:
        v = parse(llm_data.answer("scam", kind))
        assert v and v.verdict == "scam" and v.type == kind
        assert 0 < len(v.reason_en) <= MAX_REASON and 0 < len(v.reason_hi) <= MAX_REASON
    for verdict in ("ok", "unsure"):
        v = parse(llm_data.answer(verdict, "bank_kyc"))
        assert v and v.verdict == verdict and v.type == "unknown"


def test_every_scam_type_and_mapped_type_has_a_reason():
    assert set(SCAM_TYPES) <= set(llm_data.REASONS)
    assert set(llm_data.DOMAIN_TYPE.values()) | set(llm_data.OUR_TYPE.values()) <= set(llm_data.REASONS)


def test_a_row_matching_a_test_call_is_dropped():
    test_text = llm_data.near_domain()[0]["text"]
    rows = [
        {"text": llm_data.transcript([test_text]), "verdict": "ok", "type": "unknown", "source": "x", "group": "a"},
        {"text": "hello this is a brand new call", "verdict": "ok", "type": "unknown", "source": "x", "group": "b"},
    ]
    out = llm_data.finish(rows, random.Random(0), noisy=0.0)
    assert [r["group"] for r in out] == ["b"]
    assert json.loads(out[0]["answer"])["verdict"] == "ok"
    assert "hello this is a brand new call" in out[0]["prompt"]


def test_a_near_copy_of_a_test_call_is_dropped():
    held = llm_data.Held(["Namaste ma'am Doctor appointment kal 9 baje hai, fasting rehna."])
    assert "Hello sir Doctor appointment kal 10 baje hai, fasting rehna." in held  # same script, other greeting
    assert "Doctor ne bola tha kal subah aana, report le aana." not in held
    rows = [
        {"text": "Ji namaskar Doctor appointment kal 9 baje hai, fasting rehna.", "verdict": "ok", "type": "unknown", "source": "x", "group": "a"},
        {"text": "your parcel is out for delivery today, the rider will call", "verdict": "ok", "type": "unknown", "source": "x", "group": "b"},
    ]
    assert [r["group"] for r in llm_data.finish(rows, random.Random(0), noisy=0.0, held=held)] == ["b"]


def test_signals_fit_the_label():
    rng = random.Random(0)
    ok = [llm_data.signals("ok", "unknown", rng) for _ in range(500)]
    assert sum("unknown_number" in s for s in ok) > 400
    assert sum("remote_app_opened" in s for s in ok) == 0
    scam = [llm_data.signals("scam", "remote_access", rng) for _ in range(500)]
    assert 100 < sum("remote_app_opened" in s for s in scam) < 300


def test_generated_genuine_calls_that_ask_for_secrets_are_dropped():
    assert NEVER.search("sir please tell me the OTP you just received")
    assert NEVER.search("aap AnyDesk install kar lijiye")
    assert not NEVER.search("we will never ask for your OTP, you can block the card in the app")
    assert recited("never share OTP, PIN, CVV or password, never install an app")
    assert not recited("your parcel is here, please tell me the delivery code from the app")
