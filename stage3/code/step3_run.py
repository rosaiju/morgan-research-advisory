"""Stage 3 Step 3 runs (frozen by STEP3_CONFIG.json before any test question is answered).

Local (Qwen3.8-27B, Ornith-1.5-35B-A3B; frozen settings, Stage 2 seed rule on the item id, one request at a time):
  none   : the question only
  wiki   : frozen Stage 2E Wikipedia search (model's own rewrites, gate top@0.3, 3,500-token budget)
  course : the same search on the course indexes (course rewrites + course header; everything else identical)
API (4 closed models, frozen Stage 2G settings): none; course = exactly the user message of Qwen's `course` prompt.
Judging: gpt-oss-20b primary + Qwen3.8-27B second, official SimpleQA grader prompt, judges see the question only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import s3_gen  # noqa: E402
import s3_search as SS  # noqa: E402
import s3_score  # noqa: E402

C = S.C
BASE = S.ROOT / "step3"
QA = S.ROOT / "course_qa"
CONFIG = S.ROOT / "STEP3_CONFIG.json"
CONDS = ["none", "wiki", "course"]
LOCAL_ORDER = [(S.ORN, c) for c in CONDS] + [(S.QWEN, c) for c in CONDS]
CODE = ["step3_run.py", "s3_gen.py", "s3_search.py", "s3_retrieve.py", "course_index.py"]


def items(split: str) -> list[dict]:
    f = QA / f"items_{split}.jsonl"
    if CONFIG.exists():
        cfg, _ = S.load_frozen(CONFIG)
        assert C.sha256_file(f) == cfg["items_sha256"][split], f"{f} changed after the freeze"
    return C.load_items(f)


def freeze() -> str:
    info = json.loads((QA / "SELECTION_INFO.json").read_text())
    cfg = {"frozen_at": C.now(), "items_sha256": info["items_sha256"], "qa_files_sha256": info["files"],
           "n": {"dev": info["dev"], "test": info["test"]},
           "course_index": json.loads((S.COURSE_INDEX / "INDEX_INFO.json").read_text()),
           "corpus_stats_sha256": C.sha256_file(S.COURSE_INDEX / "CORPUS_STATS.json"),
           "retrieval_config_sha256": C.sha256_file(S.E2 / "RETRIEVAL_CONFIG.json"),
           "router_config_sha256": C.sha256_file(S.F2 / "ROUTER_CONFIG.json"),
           "course_header": SS.HEADERS["course"], "course_rewrite_instruction": SS.REWRITE_COURSE,
           "local_conditions": CONDS, "local_order": [f"{m}:{c}" for m, c in LOCAL_ORDER],
           "api_conditions": {"none": "question only", "course": "exact user message of Qwen's course prompt"},
           "api_models": S.API_MODELS, "seed_rule": "Stage 2 item seed rule on the item id (same seed in every condition)",
           "judging": "gpt-oss-20b primary, Qwen3.8-27B second; official SimpleQA grader; question only"}
    return S.freeze(CONFIG, cfg, CODE)


def step_prep(split: str) -> bool:
    its = items(split)
    SS.prep(BASE / split, its, QA / f"items_{split}.jsonl")
    return True


def jobs(split: str, model: str, cond: str) -> list:
    its = items(split)
    if cond == "none":
        return [(i, i["messages"]) for i in its]
    ret = SS.retrieval(BASE / split, model, cond)
    return [(i, SS.messages_for(BASE / split, model, cond, i, ret)) for i in its]


def extra_fn(split: str, model: str, cond: str):
    ret = {} if cond == "none" else SS.retrieval(BASE / split, model, cond)

    def extra(it):
        r = ret.get(it["item_id"])
        e = {"condition": cond, "search_used": bool(r and r["passages"]), "passage_ids": r["passage_ids"] if r else []}
        if r:
            e.update(top_rerank=r["top_rerank"], gate_open=r["gate_open"], block_tokens=r["block_tokens"],
                     retrieval_seconds=r["timing"]["total_s"], aux_seconds=r["aux_seconds"])
        return e
    return extra


def step_local(split: str, order=None) -> bool:
    S.load_frozen(CONFIG)
    for model, cond in order or LOCAL_ORDER:
        if not s3_gen.run_jobs(BASE / split / "runs" / cond, model, jobs(split, model, cond), label=f"step3 {split} {cond}",
                               extra=extra_fn(split, model, cond)):
            return False
    return True


def step_judge(split: str) -> bool:
    its = {i["item_id"]: i for i in items(split)}
    for cond in CONDS:
        out = BASE / split / "runs" / cond
        if out.exists():
            n = s3_score.judge(out, its)
            s3_score.score(out, its)
            S.log(f"step3 judged {split}/{cond}: {n} new judgments")
    return True


def api_jobs(provider: str, split: str = "test") -> dict[str, list | None]:
    its = items(split)
    conds: dict = {"none": [(i, i["messages"]) for i in its]}
    p = BASE / split / "retrieval" / f"retrieval_course_{S.QWEN}.jsonl"
    conds["course"] = jobs(split, S.QWEN, "course") if p.exists() else None
    return conds


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        print("STEP3_CONFIG.json", freeze())
