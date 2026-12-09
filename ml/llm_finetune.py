"""Fine-tune the server's judge: QLoRA on Qwen3 8B with the rows of ml/llm_data.py (run in .venv-llm, on the RTX).

    python -m ml.llm_data                       # data/llm/{train,dev}.jsonl
    .venv-llm/Scripts/python -m ml.llm_finetune --dry 50   # memory and speed check: peak VRAM, seconds per row
    .venv-llm/Scripts/python -m ml.llm_finetune            # one epoch → models/llm/qwen3-8b-scam-lora/
    .venv-llm/Scripts/python -m ml.llm_finetune --resume   # carry on from the last checkpoint

The base is Qwen3 8B in 4-bit NF4 (bf16 compute) with LoRA (r 16) on every attention and MLP projection, gradient
checkpointing, one row at a time with 16 rows per update. The loss is on the answer only, and the vocabulary layer
runs only on the answer's positions (a 151k-word layer over all ~1,000 positions would cost about a gigabyte on an
8 GB laptop GPU). The input word table sits on the CPU, and nothing is cast to fp32, so the whole run stays inside
the GPU's own memory (Windows would otherwise spill into system RAM, silently and several times slower). The chat template is Qwen's non-thinking one, the same as Ollama's with "think": false.

Then deploy/ollama/ turns the adapter into the Ollama model `countersign-judge`.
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
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "llm"
OUT = ROOT / "models" / "llm" / "qwen3-8b-scam-lora"
BASE = "unsloth/Qwen3-8B-bnb-4bit"  # Qwen/Qwen3-8B already in NF4 (6 GB to download instead of 16)
TOKENIZER = "Qwen/Qwen3-8B"
MAX_LEN = 1300
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def encode(tok, row: dict) -> tuple[list[int], int] | None:
    """Token ids of the whole exchange, and where the answer starts; None if it doesn't fit."""
    msgs = [{"role": "user", "content": row["prompt"]}]
    head = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    ids_head = tok(head, add_special_tokens=False)["input_ids"]
    ids_ans = tok(row["answer"] + "<|im_end|>\n", add_special_tokens=False)["input_ids"]
    ids = ids_head + ids_ans
    return (ids, len(ids_head)) if len(ids) <= MAX_LEN else None


def answer_loss(model, ids: list[int], start: int) -> torch.Tensor:
    x = torch.tensor([ids])
    causal = model.get_base_model()
    emb = causal.model.embed_tokens(x).to("cuda")  # the word table stays on the CPU (see load)
    h = causal.model(inputs_embeds=emb).last_hidden_state[0, start - 1 : len(ids) - 1]
    logits = causal.lm_head(h).float()
    return torch.nn.functional.cross_entropy(logits, x[0, start:].to("cuda"))


def load(resume: bool):
    tok = AutoTokenizer.from_pretrained(TOKENIZER)
    # use_kernels=False: Transformers 5 would fetch hub kernels (Liger), which need Triton, which Windows lacks
    model = AutoModelForCausalLM.from_pretrained(BASE, device_map={"": 0}, dtype=torch.bfloat16, use_kernels=False)
    # Not peft's prepare_model_for_kbit_training: it casts the two 151k-word tables to fp32 (~5 GB), which spills past
    # 8 GB into system RAM. Both stay bf16 and frozen; the input table moves to the CPU (a lookup is cheap there).
    for p in model.parameters():
        p.requires_grad_(False)
    model.model.embed_tokens.to("cpu")
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    if resume and (OUT / "adapter_config.json").exists():
        model = PeftModel.from_pretrained(model, OUT, is_trainable=True)
    else:
        model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules=TARGETS, task_type="CAUSAL_LM"))
    model.config.use_cache = False
    return tok, model


@torch.no_grad()
def dev_loss(model, rows: list[tuple[list[int], int]]) -> float:
    model.eval()
    losses = [answer_loss(model, ids, start).item() for ids, start in rows]
    model.train()
    return sum(losses) / len(losses)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", type=int, default=0, help="only this many rows: report peak VRAM and speed, save nothing")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--accum", type=int, default=16)
    ap.add_argument("--save-every", type=int, default=500, help="rows between checkpoints")
    a = ap.parse_args()

    tok, model = load(a.resume)
    train = [json.loads(line) for line in (DATA / "train.jsonl").open(encoding="utf-8")]
    dev = [json.loads(line) for line in (DATA / "dev.jsonl").open(encoding="utf-8")]
    enc = [e for e in (encode(tok, r) for r in train) if e]
    dev_enc = [e for e in (encode(tok, r) for r in random.Random(1).sample(dev, min(150, len(dev)))) if e]
    print(f"{len(enc)} of {len(train)} rows fit in {MAX_LEN} tokens; {len(dev_enc)} dev rows")
    if a.dry:  # the longest rows: the worst case for memory (and so a pessimistic speed)
        enc = sorted(enc, key=lambda e: len(e[0]), reverse=True)
        print(f"dry run on the {a.dry} longest rows ({len(enc[0][0])}..{len(enc[a.dry - 1][0])} tokens)")

    state_file = OUT / "train_state.json"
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
        ids, start = enc[i]
        loss = answer_loss(model, ids, start) / a.accum
        loss.backward()
        run, n_run = run + loss.item() * a.accum, n_run + 1
        if (i + 1) % a.accum == 0 or i + 1 == total:
            u = (i + 1 + a.accum - 1) // a.accum
            for g in opt.param_groups:
                g["lr"] = lr_at(u)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            opt.zero_grad(set_to_none=True)
        if (i + 1) % (a.accum * 5) == 0 or i + 1 == total:
            secs = (time.perf_counter() - t0) / (i + 1 - done)
            peak = torch.cuda.max_memory_allocated() / 2**30
            eta = secs * (total - i - 1) / 3600
            print(f"row {i + 1}/{total}  loss {run / n_run:.4f}  {secs:.2f} s/row  peak {peak:.2f} GiB  eta {eta:.1f} h", flush=True)
            run, n_run = 0.0, 0
        if not a.dry and ((i + 1) % a.save_every == 0 or i + 1 == total):
            model.save_pretrained(OUT)
            state_file.write_text(json.dumps({"rows": i + 1, "of": total, "base": BASE, "max_len": MAX_LEN}))
            print(f"saved at row {i + 1}; dev loss {dev_loss(model, dev_enc[:60]):.4f}", flush=True)
    if a.dry:
        print(f"dry run: peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB, reserved {torch.cuda.max_memory_reserved() / 2**30:.2f} GiB")
    else:
        print(f"done: dev loss {dev_loss(model, dev_enc):.4f} on {len(dev_enc)} rows; adapter in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
