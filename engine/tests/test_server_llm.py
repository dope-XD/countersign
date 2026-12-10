"""The server's judge on /ws/listen (engine/listener/server_llm.py): optional, never inside the level, safe to lose."""

import asyncio

from engine.listener import server_llm
from engine.listener.live import ListenSession
from engine.listener.llm import LlmVerdict
from engine.listener.server_llm import CallJudge, Judge

SCAM = {"p": {"scam": 0.9, "unsure": 0.08, "ok": 0.02}, "type": "digital_arrest", "p_type": 0.8, "ms": 280.0}
CALM = "hello aunty this is ravi from the school office just reminding you about the parent teacher meeting on saturday morning at ten please bring the report card and the fee receipt thank you so much see you then bye"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def fixed(reply: dict, calls: list | None = None):
    async def ask(text: str, signals: str) -> dict:
        if calls is not None:
            calls.append((text, signals))
        return reply

    return ask


def run(coro):
    return asyncio.run(coro)


def test_the_most_likely_option_wins_with_its_fixed_reason():
    calls = []
    v = run(Judge(fixed(SCAM, calls)).check("aap   arrest honge", {"unknown_number", "digits_read_out"}))
    assert v == LlmVerdict("scam", "digital_arrest", *server_llm.REASONS["digital_arrest"])
    assert calls == [("aap arrest honge", "digits_read_out, unknown_number")]  # the phone's tail and signal list


def test_unsure_and_ok_carry_no_type():
    unsure = {"p": {"scam": 0.3, "unsure": 0.6, "ok": 0.1}, "type": "bank_kyc"}
    v = run(Judge(fixed(unsure)).check("x", set()))
    assert v == LlmVerdict("unsure", "unknown", *server_llm.UNSURE)
    v = run(Judge(fixed({"p": {"scam": 0.0, "unsure": 0.1, "ok": 0.9}, "type": "reward"})).check("x", set()))
    assert v.verdict == "ok" and v.type == "unknown" and v.reason_hi == server_llm.OK[1]


def test_an_unknown_type_is_unknown():
    v = run(Judge(fixed({**SCAM, "type": "not_a_type"})).check("x", set()))
    assert v.verdict == "scam" and v.type == "unknown" and v.reason_en == server_llm.REASONS["unknown"][0]


def test_a_bad_answer_gives_no_verdict():
    assert run(Judge(fixed({"error": "bad"})).check("x", set())) is None
    assert run(Judge(fixed({"p": {"scam": "high"}})).check("x", set())) is None


def test_no_worker_gives_no_verdict_and_rests():
    clock, calls = Clock(), []

    async def down(text: str, signals: str) -> dict:
        calls.append(text)
        raise ConnectionRefusedError("no worker")

    j = Judge(down, clock)
    assert run(j.check("x", set())) is None
    assert run(j.check("x", set())) is None and len(calls) == 1  # resting: not asked again
    clock.t += server_llm.RETRY_S + 1
    run(j.check("x", set()))
    assert len(calls) == 2


def test_a_slow_judge_is_dropped(monkeypatch):
    monkeypatch.setattr(server_llm, "TIMEOUT_S", 0.05)

    async def slow(text: str, signals: str) -> dict:
        await asyncio.sleep(1)
        return SCAM

    assert run(Judge(slow).check("x", set())) is None


def test_a_call_is_checked_after_enough_words_and_not_too_often():
    clock = Clock()
    cj = CallJudge(Judge(fixed(SCAM)), clock)
    assert not cj.due("too few words here")
    assert cj.due(CALM)
    assert run(cj.run(CALM, set())) is True and cj.verdict.verdict == "scam"
    clock.t += server_llm.EVERY_S - 1
    assert not cj.due(CALM)
    clock.t += 2
    assert cj.due(CALM)
    assert run(cj.run(CALM, set())) is False  # same verdict: nothing new to send


def session(judge):
    sent = []

    async def send(msg):
        sent.append(msg)
        return True

    s = ListenSession("c_test", "call1", "en", lambda a, lang: "", None, send, judge=judge)
    s.conv = None  # basic mode: the cue rules and the small classifier, quick and predictable
    return s, sent


async def say(s, text):
    await s.on_text(text)
    await asyncio.gather(*list(s._tasks))


def test_the_judge_rides_along_but_never_sets_the_level():
    s, sent = session(Judge(fixed(SCAM)))
    run(say(s, CALM))
    last = sent[-1]
    assert last["llm"]["verdict"] == "scam" and last["llm"]["reason_en"]
    assert "llm" in last["sources"]
    assert last["level"] in ("none", "watch")  # a calm call stays calm on the server's own level
    run(s.close())


def test_without_a_judge_there_is_no_llm_field():
    s, sent = session(None)
    run(say(s, CALM))
    assert sent and all("llm" not in m for m in sent)
    assert all("llm" not in m["sources"] for m in sent)
    assert isinstance(sent[-1]["sources"], list)
    run(s.close())
