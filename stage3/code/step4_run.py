"""Stage 3 Step 4 runs: 150 TA-style DSA questions (written from scratch), 30 dev / 120 test.
Frozen by STEP4_CONFIG.json (written after PREREG.md Step 4) before any test item is answered.

Local (Qwen3.8-27B, Ornith-1.5-35B-A3B; frozen settings; Stage 2 seed rule on the item id, same seed in every condition):
  none   : question only
  wiki   : frozen Stage 2E Wikipedia search (model's own rewrites, gate top@0.3)
  course : same search on the course index (Step 3 course header/rewrite wording)   [run for Step 5]
  router (headline local setup, "router on, best configuration" = Stage 2F best minus self-testing, which needs public
          tests the TA items do not have): the frozen 2F router (class P(LOOKUP) >= 0.7) picks the wiki answer, otherwise
          the none answer. Derived per item from the runs above; nothing re-generated.
API (4 closed models, frozen Stage 2G settings): none, test split only.
Grading: debugging items -> tests on the model's fix (ta_sandbox.grade_fix, bwrap sandbox); no runnable fix extracted ->
the primary judge's rubric verdict. Conceptual / how-to -> primary judge (gpt-oss-20b) rubric verdict; coverage 0-1 from
both judges. TTFT (first streamed token incl. thinking), TTFA (first answer token) and total seconds per local answer.
"""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import s3_gen  # noqa: E402
import s3_search as SS  # noqa: E402
import s3_rubric as RB  # noqa: E402
import s3_score  # noqa: E402

C = S.C
BASE = S.ROOT / "step4"
TA = S.ROOT / "ta"
CONFIG = S.ROOT / "STEP4_CONFIG.json"
CONDS = ["none", "wiki", "course"]
CODE = ["step4_run.py", "step4_build.py", "ta_items_conceptual.py", "ta_items_howto.py", "ta_items_debug.py", "ta_sandbox.py",
        "s3_rubric.py", "s3_gen.py", "s3_search.py", "s3_retrieve.py", "course_index.py"]
ROUTER_T = 0.7


def items(split: str) -> list[dict]:
    f = TA / f"items_{split}.jsonl"
    if CONFIG.exists():
        cfg, _ = S.load_frozen(CONFIG)
        assert C.sha256_file(f) == cfg["items_sha256"][split], f"{f} changed after the freeze"
    return C.load_items(f)


def ta_rows(split: str | None = None) -> dict[str, dict]:
    rs = {r["ta_id"]: r for r in S.read_jsonl(TA / "ta_items_all.jsonl")}
    return {k: v for k, v in rs.items() if split is None or v["split"] == split}


def freeze() -> str:
    info = json.loads((TA / "BUILD_INFO.json").read_text())
    ver = json.loads((TA / "VERIFY_DEBUG.json").read_text())
    assert ver["n_ok"] == ver["n"] == 50, "debug items not verified"
    cfg = {"frozen_at": C.now(), "items_sha256": {"dev": info["sha256"]["items_dev.jsonl"], "test": info["sha256"]["items_test.jsonl"]},
           "ta_files_sha256": info["sha256"], "n": {"dev": info["dev"], "test": info["test"]}, "by_type": info["by_type"],
           "debug_verify": {"n": ver["n"], "n_ok": ver["n_ok"], "file_sha256": C.sha256_file(TA / "VERIFY_DEBUG.json")},
           "local_conditions": CONDS, "router": {"config_sha256": C.sha256_file(S.F2 / "ROUTER_CONFIG.json"), "rule": f"class P(LOOKUP) >= {ROUTER_T} -> wiki answer, else none answer"},
           "retrieval_config_sha256": C.sha256_file(S.E2 / "RETRIEVAL_CONFIG.json"), "course_header": SS.HEADERS["course"],
           "api_conditions": {"none": "question only"}, "api_models": S.API_MODELS,
           "grading": {"debug": "tests on the model's fix in bwrap sandbox (last code block defining the function that passes; else fail); no extractable fix -> primary judge rubric verdict",
                       "other": "primary judge rubric verdict (gpt-oss-20b; Qwen3.8-27B second)", "coverage": "mean of rubric points judged YES",
                       "rubric_prompt_sha256": C.sha256_text(RB.RUBRIC_PROMPT)},
           "seed_rule": "Stage 2 item seed rule on the item id (same seed in every condition)", "jdk": "Temurin 21.0.13.1+2"}
    return S.freeze(CONFIG, cfg, CODE)


def step_prep(split: str) -> bool:
    SS.prep(BASE / split, items(split), TA / f"items_{split}.jsonl")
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


def step_local(split: str, order) -> bool:
    S.load_frozen(CONFIG)
    for model, cond in order:
        if not s3_gen.run_jobs(BASE / split / "runs" / cond, model, jobs(split, model, cond), label=f"step4 {split} {cond}",
                               extra=extra_fn(split, model, cond)):
            return False
    return True


def answers(out: Path, ids: set) -> dict:
    return s3_score.answers(out, ids)


def step_judge(split: str, conds=CONDS) -> bool:
    ta = ta_rows(split)
    for cond in conds:
        out = BASE / split / "runs" / cond
        if out.exists():
            n = RB.run(out, answers(out, set(ta)), ta)
            S.log(f"step4 rubric-judged {split}/{cond}: {n} new judgments")
            if (S.ROOT / "PAUSE").exists():
                return False
    return True


def api_jobs(provider: str, split: str = "test"):
    if not CONFIG.exists():
        return [(BASE / split / "runs" / "none", None)]
    its = items(split)
    return [(BASE / split / "runs" / "none", [(i, i["messages"]) for i in its])]


# ----------------------------------------------------------------------------- grading (CPU)

def grade_tests(split: str) -> Path:
    """Run the tests on every debugging answer (all models, all conditions); cached in <run>/tests_graded.jsonl."""
    import ta_sandbox as SB
    ta = ta_rows(split)
    for cond in CONDS:
        out = BASE / split / "runs" / cond
        if not out.exists():
            continue
        dest = out / "tests_graded.jsonl"
        have = {(r["model"], r["item_id"]) for r in S.read_jsonl(dest)}
        for model, rs in answers(out, set(ta)).items():
            for r in rs:
                it = ta[r["item_id"]]
                if it["type"] != "debug" or (model, r["item_id"]) in have:
                    continue
                g = SB.grade_fix(it, r.get("final_text") or "") if r.get("status", "OK") == "OK" else {"graded": False, "passed": False, "reason": f"status {r.get('status')}"}
                C.append_jsonl(dest, {"model": model, "item_id": r["item_id"], "condition": cond, **g, "ts": C.now()})
    return BASE / split


def scored_rows(split: str) -> list[dict]:
    """One row per (model, condition, item): correct (final rule), grading path, judges' verdicts and coverage, timing."""
    ta = ta_rows(split)
    rows = []
    for cond in CONDS:
        out = BASE / split / "runs" / cond
        if not out.exists():
            continue
        lab = RB.labels(out)
        tests = {(r["model"], r["item_id"]): r for r in S.read_jsonl(out / "tests_graded.jsonl")}
        for model, rs in answers(out, set(ta)).items():
            for r in rs:
                iid = r["item_id"]
                it = ta[iid]
                p = lab.get((RB.PRIMARY, model, iid))
                q = lab.get((RB.SECOND, model, iid))
                row = {"model": model, "condition": cond, "item_id": iid, "type": it["type"], "status": r.get("status", "OK"),
                       "judge_primary_correct": p["correct"] if p else None, "judge_primary_parsed": bool(p and p["parsed"]),
                       "judge_second_correct": q["correct"] if q else None,
                       "coverage_primary": p["coverage"] if p else None, "coverage_second": q["coverage"] if q else None,
                       "ttft_s": r.get("ttft_s"), "ttfa_s": r.get("ttfa_s"), "seconds": r.get("seconds"),
                       "t_start_epoch": r.get("t_start_epoch"), "t_end_epoch": r.get("t_end_epoch"),
                       "search_used": r.get("search_used"), "completion_tokens": r.get("completion_tokens"),
                       "cost_usd": r.get("cost_usd")}
                if row["status"] != "OK":
                    row.update(correct=False, grading="not answered")
                elif it["type"] == "debug" and tests.get((model, iid), {}).get("graded"):
                    row.update(correct=bool(tests[(model, iid)]["passed"]), grading="tests")
                elif p is not None and p["correct"] is not None:
                    row.update(correct=bool(p["correct"]), grading="judge")
                else:
                    row.update(correct=None, grading="unscorable (primary judge unparsed)")
                rows.append(row)
    return rows


def router_rows(split: str, rows: list[dict]) -> list[dict]:
    """Derived 'router on' setup per local model: wiki answer if class P(LOOKUP) >= 0.7, else none answer."""
    by = {(r["model"], r["condition"], r["item_id"]): r for r in rows}
    out = []
    for m in S.LOCAL_MODELS:
        aux = {r["item_id"]: r for r in S.read_jsonl(BASE / split / "aux" / f"{m}.jsonl")}
        for (mm, cond, iid), r in list(by.items()):
            if mm != m or cond != "none":
                continue
            cp = aux.get(iid, {}).get("class_p")
            use = "wiki" if cp is not None and cp >= ROUTER_T else "none"
            src = by.get((m, use, iid))
            if src is None:
                continue
            out.append({**src, "condition": "router", "router_class_p": cp, "router_choice": use})
    return out


def spotcheck(split: str = "test", n: int = 20) -> Path:
    """20 random TA items (seed 2026) with one local answer each (Qwen router setup, else Ornith) -> human_check/ta_spotcheck.csv."""
    rows = scored_rows(split)
    rr = router_rows(split, rows)
    ta = ta_rows(split)
    rng = random.Random(2026)
    ids = sorted(ta)
    rng.shuffle(ids)
    pick = ids[:n]
    dest = S.ROOT / "human_check" / "ta_spotcheck.csv"
    if dest.exists():
        return dest
    by = {(r["model"], r["item_id"]): r for r in rr}
    raw = {}
    for cond in CONDS:
        out = BASE / split / "runs" / cond
        for m, rs in answers(out, set(ta)).items():
            for r in rs:
                raw[(m, cond, r["item_id"])] = r
    with dest.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "type", "model", "setup", "question", "reference_answer", "rubric", "model_final_answer", "grading",
                    "judge_verdict", "coverage_primary", "human_item_ok", "human_verdict", "notes"])
        for iid in pick:
            m = S.QWEN if (S.QWEN, iid) in by else S.ORN
            r = by.get((m, iid))
            if r is None:
                continue
            a = raw.get((m, r["router_choice"], iid), {})
            it = ta[iid]
            w.writerow([iid, it["type"], m, f"router ({r['router_choice']})", it["question"], it["reference_answer"],
                        " | ".join(it["rubric"]), a.get("final_text", ""), r["grading"],
                        "" if r["correct"] is None else ("correct" if r["correct"] else "incorrect"),
                        r["coverage_primary"], "", "", ""])
    return dest


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        print("STEP4_CONFIG.json", freeze())
