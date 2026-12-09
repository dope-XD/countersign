"""The laptop check's server (engine/lab.py) end to end, with a stand-in for DF-Arena: the key, a call streamed as
16 kHz PCM, and the verdict that comes back once the voice is flagged."""

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from engine import lab
from engine.voiceguard import Head, VoiceGuard

KIT = Path(__file__).resolve().parents[2] / "data" / "kit"


class StubGuard:
    """Scores every window as AI (0.99), as DF-Arena would score a clone it is sure of."""

    head = Head(threshold=0.6, sure=0.97)
    version = "stub"
    windows = staticmethod(VoiceGuard.windows)

    class model:
        device = "cpu"

    def score(self, windows):
        return [0.99 for _ in windows]

    def check(self, audio):
        ps = self.score(self.windows(audio))
        return {"ai_voice": len(ps) >= 2, "score": 0.99 if ps else None, "windows": ps, "threshold": 0.6, "model": "stub"}


@pytest.fixture()
def client():
    lab.state.update(guard=StubGuard(), asr=False, calls=0, key="k" * 24)
    return TestClient(lab.app)


def speech() -> bytes:
    from ml.eval.kit import load_audio

    x = load_audio(KIT / "voice_ai_01.wav")
    x = np.concatenate([x, x, x])[: 16000 * 20]  # ~20 s of a voice
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def test_health_shows_details_only_with_the_key(client):
    assert "model" not in client.get("/health").json()
    assert client.get("/health", headers={"X-Lab-Key": "k" * 24}).json()["model"] == "stub"


def test_a_phone_without_the_key_is_refused(client):
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect("/ws/listen?call_id=c1", headers={"X-Lab-Key": "wrong"}) as ws, pytest.raises(WebSocketDisconnect) as e:
        ws.receive_text()
    assert e.value.code == 4401


@pytest.mark.skipif(not (KIT / "voice_ai_01.wav").exists(), reason="the spot-check kit isn't here")
def test_an_ai_voice_turns_the_call_amber(client):
    pcm = speech()
    with client.websocket_connect("/ws/listen?call_id=c2&lang=en", headers={"X-Lab-Key": "k" * 24}) as ws:
        for i in range(0, len(pcm), 3200):  # 100 ms messages, as the phone sends them
            ws.send_bytes(pcm[i : i + 3200])
        ws.send_bytes(b"\x00\x00" * 16000)  # a second of silence closes the last utterance
        seen = []
        for _ in range(30):
            m = json.loads(ws.receive_text())
            seen.append(m)
            if m["level"] == "warn":
                break
    last = seen[-1]
    assert last["type"] == "listen_verdict" and last["level"] == "warn" and last["scam_type"] == "ai_voice"
    assert "synthetic_voice" in last["cues"] and last["voice"] >= 0.6


def test_check_a_recording(client):
    import io

    import soundfile as sf

    buf = io.BytesIO()
    sf.write(buf, np.random.RandomState(0).randn(16000 * 9).astype(np.float32) * 0.1, 16000, format="WAV")
    r = client.post("/api/check", content=buf.getvalue(), headers={"X-Lab-Key": "k" * 24})
    assert r.status_code == 200 and r.json()["ai_voice"] and r.json()["seconds"] == 9.0
    assert client.post("/api/check", content=buf.getvalue()).status_code == 401
