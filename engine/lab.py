"""The laptop check: a stronger AI-voice and scam check the phones use over the same Wi-Fi.

    python -m engine.lab                     # GPU if there is one; prints the pairing code for the phones
    python -m engine.lab --no-asr            # the AI-voice check only (no speech-to-text, much lighter)
    tools/lab.ps1                            # first-time setup on the RTX laptop, then this

What it does, per call the phone streams to it (`/ws/listen`, 16 kHz PCM, from the first second of the call):
  - DF-Arena 1B + our head on every 4 s of speech (engine/voiceguard.py). Several windows must agree before the
    call is flagged, and a flagged voice raises the call by itself (engine/listener/live.ai_voice_policy).
  - the same conversation check as the phone, on a larger speech-to-text model (engine/listener/live.py), when the
    speech-to-text model is on this laptop.
`POST /api/check` takes a recording (wav / mp3 / m4a ...) and answers with the same AI-voice check.

Who may use it: anyone holding the pairing key (shown as a QR code at start, kept in data/runtime/lab_key.txt). The
phone sends it as `X-Lab-Key`. Audio stays in memory and is dropped when the call ends; nothing is written to disk.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import secrets
import socket
import time
from pathlib import Path

import numpy as np
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

log = logging.getLogger("countersign.lab")
ROOT = Path(__file__).resolve().parents[1]
KEY_FILE = ROOT / "data" / "runtime" / "lab_key.txt"
PORT = 8800
MAX_CALLS = 4
MAX_UPLOAD = 25 * 1024 * 1024

state: dict = {"guard": None, "asr": False, "calls": 0, "started": time.time(), "key": ""}
app = FastAPI(title="Countersign laptop check")


def lab_key() -> str:
    if KEY_FILE.exists():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
        if k:
            return k
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    k = secrets.token_urlsafe(18)
    KEY_FILE.write_text(k, encoding="utf-8")
    return k


def allowed(key: str | None) -> bool:
    return bool(key) and secrets.compare_digest(key, state["key"])


def lan_address() -> str:
    """This laptop's address on the Wi-Fi, the one the phones can reach."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; it only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def decode(data: bytes) -> np.ndarray:
    """Any common audio file to 16 kHz mono float32 (soundfile first; ffmpeg via the phone kit's loader otherwise)."""
    import soundfile as sf

    from engine.audio.codec import resample

    try:
        x, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        x = x.mean(axis=1)
    except Exception:
        import tempfile

        from ml.eval.kit import load_audio

        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            f.write(data)
        try:
            return load_audio(Path(f.name)).astype(np.float32)
        finally:
            Path(f.name).unlink(missing_ok=True)
    return (resample(x, sr, 16000) if sr != 16000 else x).astype(np.float32)


@app.get("/health")
def health(request: Request) -> JSONResponse:
    g = state["guard"]
    body = {"ok": g is not None, "name": "Countersign laptop check", "calls": state["calls"], "asr": state["asr"]}
    if allowed(request.headers.get("x-lab-key")):  # details only for paired phones
        body.update(model=g.version if g else None, device=g.model.device if g else None,
                    threshold=g.head.threshold if g else None, up_s=int(time.time() - state["started"]))  # fmt: skip
    return JSONResponse(body)


@app.post("/api/check")
async def check(request: Request) -> JSONResponse:
    if not allowed(request.headers.get("x-lab-key")):
        return JSONResponse({"error": "pair this phone with the laptop first"}, status_code=401)
    data = await request.body()
    if not data or len(data) > MAX_UPLOAD:
        return JSONResponse({"error": "send one recording, under 25 MB"}, status_code=400)
    try:
        audio = await asyncio.to_thread(decode, data)
    except Exception:
        return JSONResponse({"error": "couldn't read that recording"}, status_code=400)
    res = await asyncio.to_thread(state["guard"].check, audio)
    res["seconds"] = round(len(audio) / 16000, 1)
    return JSONResponse(res)


@app.websocket("/ws/listen")
async def listen(ws: WebSocket, call_id: str = "", lang: str = "en"):
    from engine.listener.live import ListenSession
    from engine.voiceguard import CallVoice

    await ws.accept()
    if not allowed(ws.headers.get("x-lab-key")) or not call_id or len(call_id) > 64:
        await ws.close(code=4401)
        return
    if state["calls"] >= MAX_CALLS:
        await ws.close(code=1013)
        return
    g = state["guard"]

    async def send(msg: dict) -> bool:
        try:
            await ws.send_text(json.dumps(msg))
            return True
        except Exception:
            return False

    def transcribe(audio: np.ndarray, lang_: str | None) -> str:
        if not state["asr"]:
            return ""
        from engine.listener import server_asr

        return server_asr.transcribe(audio, lang_)

    sess = ListenSession("lab", call_id, lang if lang in ("en", "hi", "hinglish") else "en", transcribe, g.score, send,
                         voice_call=CallVoice(g.head.threshold, g.head.sure))  # fmt: skip
    state["calls"] += 1
    log.info("call %s: listening", call_id[:8])
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes"):
                await sess.on_audio(msg["bytes"])
            elif msg.get("text"):
                try:
                    data = json.loads(msg["text"])
                except json.JSONDecodeError:
                    continue
                if data.get("type") == "context":
                    await sess.on_context(list(data.get("signals") or [])[:20], data.get("caller_check"))
    except WebSocketDisconnect:
        pass
    finally:
        state["calls"] -= 1
        log.info("call %s: ended at %s, voice %s", call_id[:8], sess.verdict.level, sess.voice_call.score)
        await sess.close()


def pairing_link(host: str, port: int, key: str) -> str:
    return f"countersign-lab://{host}:{port}?key={key}"


def show_qr(text: str) -> None:
    try:
        import qrcode

        q = qrcode.QRCode(border=1)
        q.add_data(text)
        q.print_ascii(invert=True)
    except ImportError:
        print("(pip install qrcode to show this as a QR code)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-asr", action="store_true", help="the AI-voice check only")
    ap.add_argument("--cpu", action="store_true", help="don't use the GPU")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    from engine.voiceguard import VoiceGuard

    print("Loading DF-Arena 1B (first time: a minute)...", flush=True)
    state["guard"] = VoiceGuard(device="cpu" if a.cpu else None)
    if not a.no_asr:
        try:
            from engine.listener import server_asr

            server_asr.recognizer()
            state["asr"] = True
        except Exception as e:  # noqa: BLE001
            print(f"Speech-to-text not on this laptop ({e}); AI-voice check only.")
    state["key"] = lab_key()
    host = lan_address()
    link = pairing_link(host, a.port, state["key"])
    g = state["guard"]
    print(f"\nCountersign laptop check: {g.version} on {g.model.device}, speech-to-text {'on' if state['asr'] else 'off'}")
    print("On each phone: Settings > Laptop check > Scan the laptop's code\n")
    show_qr(link)
    print(f"\nOr type it in: {link}\n", flush=True)
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=a.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
