"""Stage 3 Step 1: draw the 40-answer human-check pack from AI-judged free-form answers on the 250-question panel.

Pool (read-only sources, nothing in them is changed):
  - /data/stage2b-panel/runs/scored.jsonl: the panel run (6 local models + Claude Opus 5.5 + Gemini 4 Argon);
  - /data/stage2g/runs/c_panel/scored.jsonl: GPT-6.1 Sol and DeepSeek V4 Pro on the same 250 questions.
Only rows judged by an AI judge (SimpleQA Verified, HLE text) whose status is SCORABLE with a primary-judge verdict.
The verdict shown is the PRIMARY judge's verdict used in every report (gpt-oss-20b; Qwen3.8-27B for gpt-oss-20b's
own answers).

Stratified draw, seed 2026: 4 strata (benchmark x verdict), 10 per stratum (= 20 judged correct, 20 incorrect;
20 SimpleQA, 20 HLE). Inside each stratum, answers are taken round-robin over models in a seeded order, so every
model appears and local and closed models are both covered.

    python3 -I stage3/code/step1_sample.py
"""
from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from pathlib import Path

OUT = Path("/data/stage3/human_check")
ITEMS = Path("/data/stage2b/data/frozen/stage2b_items.jsonl")
SOURCES = [  # (scored.jsonl, raw-answer dir per model)
    (Path("/data/stage2b-panel/runs/scored.jsonl"), Path("/data/stage2b-panel/runs")),
    (Path("/data/stage2g/runs/c_panel/scored.jsonl"), Path("/data/stage2g/runs/c_panel")),
]
REUSED_RAW = Path("/data/stage2b/runs")  # Qwen / Gemma panel answers come from Stage 2B
CLOSED = {"claude-opus-5-5", "gemini-4-argon", "gpt-6.1-sol", "deepseek-v4-pro"}
SEED = 2026
PER_STRATUM = 10


def jl(p: Path) -> list[dict]:
    out = []
    for line in p.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def raw_answer(model: str, item_id: str, run_dir: Path, cache: dict) -> str | None:
    for d in (run_dir / model, REUSED_RAW / model):
        f = d / "raw.jsonl"
        if f not in cache:
            cache[f] = {}
            if f.exists():
                for r in jl(f):
                    cache[f].setdefault(r.get("item_id"), r)  # first record counts (append-only files)
        r = cache[f].get(item_id)
        if r is not None:
            return r.get("final_text")
    return None


def reference_text(ref) -> str:
    if isinstance(ref, dict):
        return str(ref.get("answer", ref))
    return str(ref)


def question_text(it: dict) -> str:
    return "\n\n".join(m["content"] for m in it["messages"] if m["role"] == "user")


def main() -> None:
    items = {i["item_id"]: i for i in jl(ITEMS)}
    pool, cache = [], {}
    for scored, run_dir in SOURCES:
        for r in jl(scored):
            if r.get("scoring") not in ("judge_simpleqa", "judge_hle") or r.get("status") != "SCORABLE":
                continue
            pj = r.get("primary_judge")
            v = (r.get("judges") or {}).get(pj)
            if not v or not v.get("parsed"):
                continue
            ans = raw_answer(r["model"], r["item_id"], run_dir, cache)
            if not ans:
                continue
            pool.append({"model": r["model"], "item_id": r["item_id"], "benchmark": r["benchmark"],
                         "verdict": "correct" if r["correct"] else "incorrect", "judge": pj, "label": v["label"],
                         "answer": ans, "source": str(scored)})
    rng = random.Random(SEED)
    strata = defaultdict(list)
    for p in sorted(pool, key=lambda x: (x["benchmark"], x["model"], x["item_id"])):
        strata[(p["benchmark"], p["verdict"])].append(p)
    chosen = []
    for key in sorted(strata):
        by_model = defaultdict(list)
        for p in strata[key]:
            by_model[p["model"]].append(p)
        for m in by_model:
            rng.shuffle(by_model[m])
        order = sorted(by_model)
        rng.shuffle(order)
        used_items, k, picked = set(), 0, []
        while len(picked) < PER_STRATUM and any(by_model[m] for m in order):
            m = order[k % len(order)]
            k += 1
            while by_model[m]:
                p = by_model[m].pop()
                if p["item_id"] not in used_items:  # one answer per question inside a stratum
                    used_items.add(p["item_id"])
                    picked.append(p)
                    break
        chosen += picked
    rng.shuffle(chosen)  # the checker should not see the strata in order
    OUT.mkdir(parents=True, exist_ok=True)
    cols = ["id", "benchmark", "model", "question", "reference_answer", "model_final_answer", "judge_verdict",
            "human_verdict", "notes"]
    with (OUT / "sample_40.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for n, p in enumerate(chosen, 1):
            it = items[p["item_id"]]
            w.writerow({"id": f"HC{n:02d}", "benchmark": p["benchmark"], "model": p["model"],
                        "question": question_text(it), "reference_answer": reference_text(it["reference"]),
                        "model_final_answer": p["answer"].strip(), "judge_verdict": p["verdict"],
                        "human_verdict": "", "notes": ""})
    key = [{"id": f"HC{n:02d}", "item_id": p["item_id"], "model": p["model"], "judge_model": p["judge"],
            "judge_label": p["label"], "source": p["source"]} for n, p in enumerate(chosen, 1)]
    (OUT / "sample_40_provenance.json").write_text(json.dumps(
        {"seed": SEED, "pool_size": len(pool), "strata_pool_sizes": {f"{b}|{v}": len(x) for (b, v), x in sorted(strata.items())},
         "rows": key}, indent=1))
    summ = defaultdict(int)
    for p in chosen:
        summ[(p["benchmark"], p["verdict"], "closed" if p["model"] in CLOSED else "local")] += 1
    print("pool", len(pool), "chosen", len(chosen))
    for k, v in sorted(summ.items()):
        print(k, v)
    print("models:", sorted({p["model"] for p in chosen}))


if __name__ == "__main__":
    main()
