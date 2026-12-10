"""Which judge for the server: decision models that score options (Jev-style) against the generative Qwen3 8B, on the
same 201 test calls as ml/eval/llm_confirm.py, for accuracy and for milliseconds per check on this laptop's GPU.

    python -m ml.eval.judge_bench --export                     # main .venv: data/llm/bench.jsonl (the test calls)
    .venv-llm/Scripts/python -m ml.eval.judge_bench --judge qwen3.5-4b
    .venv-llm/Scripts/python -m ml.eval.judge_bench --judge strands-2b --adapter models/llm/<lora>   # after fine-tuning

Two ways to score options, neither writes text:
- "jev": the LLM-as-Jev recipe (arXiv 2610.02076) on an ordinary chat model. The prompt lists the options as [A] [B]
  [C], the answer starts "Best answer: [", and one forward pass gives the probability of each letter.
- "strands": AWS's Strands Decider (a LoRA and a pointer head on Qwen3.5-2B-Base) through its own engine.

Each call is judged once on its last ~1,500 characters with the signal `unknown_number`. The verdict is the most
likely of scam / unsure / ok; p_scam is the probability of "scam" (for a threshold the server can tune). The time is
one check, from text to probabilities, with the GPU synchronised; the model load is not counted.
Writes models/eval/judge_bench_<judge>.json.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "data" / "llm" / "bench.jsonl"
INSTR = ROOT / "data" / "llm" / "bench_instructions.txt"
EVAL = ROOT / "models" / "eval"

JUDGES = {
    "qwen3.5-2b": ("jev", "Qwen/Qwen3.5-2B", None),
    "qwen3.5-4b": ("jev", "Qwen/Qwen3.5-4B", "nf4"),
    "qwen3.5-9b": ("jev", "Qwen/Qwen3.5-9B", "nf4"),
    "qwen3-8b": ("jev", "unsloth/Qwen3-8B-bnb-4bit", None),  # already 4-bit
    "strands-2b": ("strands", "StrandsAgents/strands-decider-2B-hobson-v21", None),
}
VERDICTS = {
    "scam": "the words clearly show one of the scam signs above",
    "unsure": "it is too early to tell, or the signs are not clear",
    "ok": "a normal call: nothing secret, no app, no money and no secrecy was asked for",
}


def export() -> None:
    from engine.listener.llm import tail, template
    from ml.eval.llm_confirm import rows

    BENCH.parent.mkdir(parents=True, exist_ok=True)
    with BENCH.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows(None):
            f.write(
                json.dumps({"id": r["id"], "source": r["source"], "label": r["label"], "lang": r.get("lang"), "text": tail(r["text"])}, ensure_ascii=False)
                + "\n"
            )
    INSTR.write_text(template().split("What the phone saw:")[0].strip() + "\n", encoding="utf-8")


def state(text: str, signals: str = "unknown_number") -> str:
    return f'What the phone saw: {signals}\n\nWhat was said (the end of the call so far):\n"""\n{text}\n"""'


class JevJudge:
    """LLM-as-Jev: one prefill, the probability of each option letter."""

    def __init__(self, repo: str, quant: str | None, adapter: str | None):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(repo)
        kw = {"dtype": torch.bfloat16, "device_map": {"": 0}, "use_kernels": False}
        if quant == "nf4":
            kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16)
        self.model = AutoModelForCausalLM.from_pretrained(repo, **kw).eval()
        if adapter:
            from peft import PeftModel

            self.model = PeftModel.from_pretrained(self.model, adapter).eval()
        self.instructions = INSTR.read_text(encoding="utf-8").strip()
        self.letters = {k: chr(ord("A") + i) for i, k in enumerate(VERDICTS)}
        self.ids = [self.tok.encode(x, add_special_tokens=False)[0] for x in self.letters.values()]

    def prompt(self, text: str) -> str:
        from ml.judge_prompt import verdict_prompt

        return verdict_prompt(self.tok, text)

    def __call__(self, text: str) -> dict[str, float]:
        torch = self.torch
        x = self.tok(self.prompt(text), return_tensors="pt", add_special_tokens=False).input_ids.to("cuda")
        with torch.inference_mode():
            logits = self.model(input_ids=x, logits_to_keep=1).logits[0, -1]
        p = torch.softmax(logits[self.ids].float(), dim=-1).tolist()
        return dict(zip(VERDICTS, p, strict=True))


class StrandsJudge:
    def __init__(self, repo: str, quant: str | None, adapter: str | None):
        from strands_decider.infer import load_engine
        from strands_decider.schema import ChoiceQuestion

        self.engine = load_engine(adapter or repo, device="cuda")
        instructions = INSTR.read_text(encoding="utf-8").strip()
        self.q = {"verdict": ChoiceQuestion(instructions=instructions + "\n\nIs this call a scam?", criteria=VERDICTS)}

    def __call__(self, text: str) -> dict[str, float]:
        a = self.engine.ask(state(text), self.q).answers["verdict"]
        return {k: float(a.probabilities[k]) for k in VERDICTS}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--judge", choices=list(JUDGES))
    ap.add_argument("--adapter", help="a fine-tuned LoRA (or decider checkpoint) to load on top")
    a = ap.parse_args()
    if a.export:
        export()
        return
    import torch

    kind, repo, quant = JUDGES[a.judge]
    t0 = time.perf_counter()
    judge = (JevJudge if kind == "jev" else StrandsJudge)(repo, quant, a.adapter)
    load_s = time.perf_counter() - t0
    calls = [json.loads(line) for line in BENCH.open(encoding="utf-8")]
    judge(calls[0]["text"])  # warm-up: kernels, allocator
    torch.cuda.reset_peak_memory_stats()
    out, stats = [], defaultdict(lambda: defaultdict(int))
    for r in calls:
        torch.cuda.synchronize()
        t = time.perf_counter()
        p = judge(r["text"])
        torch.cuda.synchronize()
        ms = 1000 * (time.perf_counter() - t)
        v = max(p, key=p.get)
        s, y = stats[r["source"]], "scam" if r["label"] else "genuine"
        s[f"n_{y}"] += 1
        s[f"{v}_{y}"] += 1
        out.append(
            {
                "id": r["id"],
                "source": r["source"],
                "lang": r["lang"],
                "label": r["label"],
                "verdict": v,
                "p": {k: round(x, 4) for k, x in p.items()},
                "ms": round(ms, 1),
            }
        )
    ms = sorted(c["ms"] for c in out)
    scams = [c for c in out if c["label"]]
    genuine = [c for c in out if not c["label"]]
    pos = sorted(c["p"]["scam"] for c in scams)
    neg = [c["p"]["scam"] for c in genuine]
    auc = sum((x > y) + 0.5 * (x == y) for x in pos for y in neg) / (len(pos) * len(neg))
    summary = {
        "judge": a.judge,
        "adapter": a.adapter,
        "scams_said_scam": round(sum(c["verdict"] == "scam" for c in scams) / len(scams), 4),
        "genuine_said_scam": round(sum(c["verdict"] == "scam" for c in genuine) / len(genuine), 4),
        "near_domain_said_scam": round(stats["near_domain"]["scam_genuine"] / stats["near_domain"]["n_genuine"], 4),
        "auc_p_scam": round(auc, 4),
        "ms_median": ms[len(ms) // 2],
        "ms_p90": ms[int(0.9 * len(ms))],
        "ms_mean": round(statistics.mean(ms), 1),
        "peak_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "load_s": round(load_s, 1),
        "sets": {k: dict(v) for k, v in stats.items()},
    }
    EVAL.mkdir(parents=True, exist_ok=True)
    tag = a.judge + ("+" + Path(a.adapter).name if a.adapter else "")
    (EVAL / f"judge_bench_{tag}.json").write_text(json.dumps({**summary, "calls": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "sets"}))
    for src, s in sorted(stats.items()):
        print(f"  {src}: scam {s['scam_scam']}/{s['n_scam']}  false scam {s['scam_genuine']}/{s['n_genuine']}  unsure {s['unsure_scam'] + s['unsure_genuine']}")


if __name__ == "__main__":
    main()
