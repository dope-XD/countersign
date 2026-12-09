"""The laptop check's call-level AI-voice rule and how a flagged voice raises a call (no model needed)."""

from engine.listener.fusion import Verdict
from engine.listener.live import ai_voice_policy
from engine.voiceguard import CallVoice, Head, VoiceGuard


def test_one_loud_window_is_not_enough():
    cv = CallVoice(threshold=0.6, sure=0.97)
    assert not cv.add([0.9])
    assert not cv.add([0.2, 0.3])  # 1 of 3 over


def test_three_of_five_windows_flag_the_call():
    cv = CallVoice(threshold=0.6, sure=0.97)
    cv.add([0.7, 0.2])
    assert not cv.flagged
    assert cv.add([0.8, 0.9])  # 3 of the last 4 over, median over
    assert cv.score >= 0.6


def test_two_near_certain_windows_flag_at_once():
    cv = CallVoice(threshold=0.6, sure=0.97)
    assert cv.add([0.98, 0.99])


def test_real_voice_stays_clear_over_a_long_call():
    cv = CallVoice(threshold=0.6, sure=0.97)
    for _ in range(20):
        cv.add([0.1, 0.65, 0.2])  # the odd window over the line, never 3 of 5
    assert not cv.flagged


def test_ai_voice_alone_is_amber_never_red():
    v = ai_voice_policy(Verdict("none", "unknown", [], []))
    assert (v.level, v.type) == ("warn", "ai_voice")
    assert "synthetic_voice" in v.cues and "voice" in v.sources


def test_ai_voice_with_an_ask_is_red():
    v = ai_voice_policy(Verdict("warn", "family_emergency", ["family_emergency", "money_ask"], ["cues"]))
    assert (v.level, v.type) == ("scam", "family_emergency")


def test_ai_voice_with_talk_but_no_ask_stays_amber():
    v = ai_voice_policy(Verdict("warn", "bank_kyc", ["authority"], ["cues"]))
    assert v.level == "warn"


def test_without_a_fitted_head_the_model_score_is_used():
    h = Head()
    assert not h.fitted and h.p(0.83, None) == 0.83


def test_windows():
    import numpy as np

    assert VoiceGuard.windows(np.zeros(16000)) == []  # under 2 s: nothing to judge
    assert len(VoiceGuard.windows(np.zeros(40000))) == 1
    assert len(VoiceGuard.windows(np.zeros(64600 * 3 + 100))) == 3
