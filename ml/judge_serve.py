"""The server's judge as a local worker: Qwen3.5 4B (nf4) with the scam LoRA (ml/judge_finetune.py), scoring the
options of ml/judge_prompt.py on the laptop's GPU. It runs in .venv-llm (transformers 5, peft, bitsandbytes), apart
from the engine's .venv; the engine asks it over localhost (engine/listener/server_llm.py). run.ps1 starts it.

    .venv-llm/Scripts/python -m ml.judge_serve [--adapter models/llm/judge-qwen3.5-4b] [--port 8765]

    GET  /health                                  → {"ok": true, "adapter": ...}
    POST /judge {"text": "...", "signals": "unknown_number"}
         → {"p": {"scam": .., "unsure": .., "ok": ..}, "type": "digital_arrest", "p_type": .., "ms": ..}

One forward pass reads both answers: the verdict letter after the call, and the type letter after "[A]" (the
fine-tune's own sequence, so the type is read as if the verdict were scam; the server uses it only then). One check at
a time on the GPU; the HTTP threads wait their turn. Only 127.0.0.1 is served: the call text never leaves the laptop.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

from ml.judge_prompt import TYPES, VERDICTS, letter_ids, type_suffix, verdict_prompt

ROOT = Path(__file__).resolve().parent.parent
BASE = "Qwen/Qwen3.5-4B"
ADAPTER = ROOT / "models" / "llm" / "judge-qwen3.5-4b"
PORT = 8765


class Scorer:
    def __init__(self, base: str = BASE, adapter: Path | None = ADAPTER):
        from peft import PeftModel

        self.tok = AutoTokenizer.from_pretrained(base)
        q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16)
        model = AutoModelForCausalLM.from_pretrained(base, dtype=torch.bfloat16, device_map={"": 0}, quantization_config=q, use_kernels=False)
        self.model = (PeftModel.from_pretrained(model, str(adapter)) if adapter else model).eval()
        self.v_ids = letter_ids(self.tok, len(VERDICTS))
        self.t_ids = letter_ids(self.tok, len(TYPES))
        self.suffix = [self.v_ids[0], *self.tok(type_suffix(), add_special_tokens=False).input_ids]
        self.lock = threading.Lock()

    def __call__(self, text: str, signals: str) -> dict:
        head = self.tok(verdict_prompt(self.tok, text, signals), add_special_tokens=False).input_ids
        ids = torch.tensor([head + self.suffix], device="cuda")
        keep = torch.tensor([len(head) - 1, ids.shape[1] - 1], device="cuda")
        with self.lock, torch.inference_mode():
            t = time.perf_counter()
            logits = self.model(input_ids=ids, logits_to_keep=keep).logits[0].float()
            torch.cuda.synchronize()
            ms = 1000 * (time.perf_counter() - t)
        pv = torch.softmax(logits[0, self.v_ids], -1).tolist()
        pt = torch.softmax(logits[1, self.t_ids], -1).tolist()
        k = max(range(len(pt)), key=pt.__getitem__)
        return {
            "p": {v: round(x, 4) for v, x in zip(VERDICTS, pv, strict=True)},
            "type": list(TYPES)[k],
            "p_type": round(pt[k], 4),
            "ms": round(ms, 1),
        }


def serve(scorer: Scorer, port: int, adapter: str) -> None:
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802 (http.server's name)
            self.reply(200, {"ok": True, "adapter": adapter}) if self.path == "/health" else self.reply(404, {})

        def do_POST(self):  # noqa: N802
            if self.path != "/judge":
                return self.reply(404, {})
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                text, signals = str(req["text"]), str(req.get("signals") or "nothing")
            except (ValueError, KeyError) as e:
                return self.reply(400, {"error": str(e)})
            self.reply(200, scorer(text, signals))

        def log_message(self, *args):  # quiet: no call text in the logs
            pass

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default=str(ADAPTER), help="the LoRA, or 'none' for the untrained base")
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    adapter = None if a.adapter == "none" else Path(a.adapter)
    t = time.perf_counter()
    scorer = Scorer(adapter=adapter)
    scorer("hello", "unknown_number")  # warm-up: kernels, allocator
    print(f"judge ready in {time.perf_counter() - t:.0f} s on 127.0.0.1:{a.port} ({adapter or 'base'})", flush=True)
    serve(scorer, a.port, str(adapter))


if __name__ == "__main__":
    main()
