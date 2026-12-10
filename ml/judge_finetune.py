"""Fine-tune a decision-model judge (Jev-style option scoring; ml/judge_prompt.py) with LoRA, in .venv-llm on the RTX.

    .venv-llm/Scripts/python -m ml.judge_finetune --base qwen3.5-2b --dry 48     # memory and speed on the longest rows
    .venv-llm/Scripts/python -m ml.judge_finetune --base qwen3.5-4b              # → models/llm/judge-qwen3.5-4b/

The rows are ml/llm_data.py's (data/llm/train.jsonl): the call, the phone's signals, the verdict and the type, re-asked
as the two lettered questions. The loss is cross-entropy over the option letters only, at the verdict position (every
row) and the type position (scam rows), i.e. the listwise loss of LLM-as-Jev without its KL anchors: this model is
only ever used as a judge, never to write text, so it need not keep its general writing intact.

LoRA (r 16, alpha 32) covers attention, MLP and Qwen3.5's Gated DeltaNet projections, as Strands Decider does. Without
Triton (Windows) the DeltaNet layers run on transformers' plain PyTorch path: correct, slower.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path

import torch
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

from ml.judge_prompt import TYPES, VERDICTS, letter_ids, type_suffix, verdict_prompt

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "llm"
BASES = {"qwen3.5-2b": ("Qwen/Qwen3.5-2B", None), "qwen3.5-4b": ("Qwen/Qwen3.5-4B", "nf4"), "qwen3.5-9b": ("Qwen/Qwen3.5-9B", "nf4")}
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj", "in_proj_qkv", "in_proj_z", "in_proj_a", "in_proj_b", "out_proj"]
MAX_LEN = 1400
SAY = '"""\n'


def parse(row: dict) -> tuple[str, str, str, str]:
    """The call, the signals, the verdict and the type from a ml/llm_data.py row."""
    p = row["prompt"]
    signals = p.split("What the phone saw: ", 1)[1].split("\n", 1)[0]
    text = p.split(SAY, 1)[1].rsplit("\n" + SAY.strip(), 1)[0]
    ans = json.loads(row["answer"])
    return text, signals, ans["verdict"], ans["type"]


def encode(tok, row: dict) -> tuple[list[int], list[tuple[int, int, int]]] | None:
    """Token ids, and (position, gold option, number of options) for each answer letter."""
    text, signals, verdict, kind = parse(row)
    head = tok(verdict_prompt(tok, text, signals), add_special_tokens=False).input_ids
    v = list(VERDICTS).index(verdict)
    ids, answers = head, [(len(head) - 1, v, len(VERDICTS))]
    if verdict == "scam":
        vid = letter_ids(tok, len(VERDICTS))[v]
        tail = tok(type_suffix(), add_special_tokens=False).input_ids
        ids = head + [vid] + tail
        answers.append((len(ids) - 1, list(TYPES).index(kind if kind in TYPES else "unknown"), len(TYPES)))
    return (ids, answers) if len(ids) <= MAX_LEN else None


def load(base: str, resume: Path | None):
    repo, quant = BASES[base]
    tok = AutoTokenizer.from_pretrained(repo)
    kw = {"dtype": torch.bfloat16, "device_map": {"": 0}, "use_kernels": False}
    if quant == "nf4":
        kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(repo, **kw)
    for p in model.parameters():
        p.requires_grad_(False)
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    if resume and (resume / "adapter_config.json").exists():
        model = PeftModel.from_pretrained(model, resume, is_trainable=True)
    else:
        present = {n.rsplit(".", 1)[-1] for n, _ in model.named_modules()}
        targets = [t for t in TARGETS if t in present]
        model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules=targets, task_type="CAUSAL_LM"))
    model.config.use_cache = False
    return tok, model


def letter_loss(model, tok, ids: list[int], answers: list[tuple[int, int, int]], table: torch.Tensor) -> torch.Tensor:
    """Cross-entropy over the option letters at each answer position (the output table restricted to A..M)."""
    causal = model.get_base_model()
    x = torch.tensor([ids], device="cuda")
    h = causal.model(input_ids=x).last_hidden_state[0]
    loss = 0.0
    for pos, gold, n in answers:
        logits = (h[pos] @ table[:n].T).float()
        loss = loss + torch.nn.functional.cross_entropy(logits[None], torch.tensor([gold], device="cuda"))
    return loss / len(answers)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", choices=list(BASES), default="qwen3.5-4b")
    ap.add_argument("--dry", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--accum", type=int, default=16)
    ap.add_argument("--save-every", type=int, default=500)
    ap.add_argument("--rows", type=int, default=0, help="train on only this many rows (the same shuffled subset for every base)")
    a = ap.parse_args()
    out = ROOT / "models" / "llm" / (f"judge-{a.base}" + (f"-{a.rows // 1000}k" if a.rows else ""))
    tok, model = load(a.base, out if a.resume else None)
    rows = [json.loads(line) for line in (DATA / "train.jsonl").open(encoding="utf-8")]
    enc = [e for e in (encode(tok, r) for r in rows) if e]
    print(f"{len(enc)} of {len(rows)} rows fit in {MAX_LEN} tokens", flush=True)
    if a.dry:
        enc = sorted(enc, key=lambda e: len(e[0]), reverse=True)
        print(f"dry run on the {a.dry} longest rows ({len(enc[0][0])}..{len(enc[a.dry - 1][0])} tokens)", flush=True)
    else:
        random.Random(3).shuffle(enc)
        enc = enc[: a.rows or None]
    lm_head = model.get_base_model().get_output_embeddings().weight
    ids13 = letter_ids(tok, len(TYPES))
    table = lm_head[ids13].detach().to(torch.bfloat16)
    state_file = out / "train_state.json"
    done = json.loads(state_file.read_text())["rows"] if a.resume and state_file.exists() else 0
    total = a.dry or len(enc)
    updates = math.ceil(total / a.accum)
    params = [p for p in model.parameters() if p.requires_grad]
    import bitsandbytes as bnb

    opt = bnb.optim.PagedAdamW8bit(params, lr=a.lr, weight_decay=0.0)
    warm = max(1, updates // 30)

    def lr_at(u: int) -> float:
        return a.lr * (u / warm if u < warm else 0.5 * (1 + math.cos(math.pi * (u - warm) / max(1, updates - warm))))

    model.train()
    torch.cuda.reset_peak_memory_stats()
    t0, run, n_run = time.perf_counter(), 0.0, 0
    for i in range(done, total):
        ids, answers = enc[i]
        loss = letter_loss(model, tok, ids, answers, table) / a.accum
        loss.backward()
        run, n_run = run + loss.item() * a.accum, n_run + 1
        if (i + 1) % a.accum == 0 or i + 1 == total:
            u = (i + a.accum) // a.accum
            for g in opt.param_groups:
                g["lr"] = lr_at(u)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            opt.zero_grad(set_to_none=True)
        if (i + 1) % (a.accum * 5) == 0 or i + 1 == total:
            secs = (time.perf_counter() - t0) / (i + 1 - done)
            print(
                f"row {i + 1}/{total}  loss {run / n_run:.4f}  {secs:.2f} s/row  peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB  "
                f"eta {secs * (total - i - 1) / 3600:.1f} h",
                flush=True,
            )
            run, n_run = 0.0, 0
        if not a.dry and ((i + 1) % a.save_every == 0 or i + 1 == total):
            model.save_pretrained(out)
            state_file.write_text(json.dumps({"rows": i + 1, "of": total, "base": a.base, "max_len": MAX_LEN}))
            print(f"saved at row {i + 1}", flush=True)
    if a.dry:
        print(f"dry run: peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB, reserved {torch.cuda.max_memory_reserved() / 2**30:.2f} GiB")
    else:
        print(f"done: adapter in {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
